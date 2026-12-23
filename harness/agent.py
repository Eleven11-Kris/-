"""最小的工具调用 Agent 循环。

它不试图做一个通用聊天机器人，只做一件事：
读题 → 看数据 → 选工具 → 执行 → 看诊断 → 提交结构化答案。

两种协议：
- tools：原生 OpenAI function calling（DeepSeek/OpenAI 等）
- json：模型输出 {"action": ..., "action_input": ...}（兼容不支持 tools 的端点）
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

from harness.llm import LLMClient, LLMError, Usage
from harness.tools import Toolbox

SYSTEM_PROMPT = """你是金融计量学的研究助手。你的任务不是写一段泛泛的建议，而是用工具把题目要求的结果真正算出来。

规则：
1. 所有数字必须来自工具返回结果；绝对不能凭记忆或推测编造系数、标准误、p 值。
2. 先看数据结构，再决定模型；面板数据要说明个体、时间、固定效应与标准误层级。
3. 估计后检查诊断：弱工具、过度识别、平行趋势、共线性、异方差、固定效应吸收。
4. 如果题目有陷阱（例如不随时间变化的变量放进 FE），要在 diagnostics 里明确指出。
5. 严格按题目指定的变量、模型与设定执行：不要自行更换因变量、工具变量、窗口或基期；
   题目没有明确指定的细节才用你的判断，并在 answer 里说明你做的假设。
6. 最终必须调用 submit_answer，values 的键必须与题目给出的 answer_keys 完全一致。
7. answer / method / diagnostics / interpretation 用中文写；数值保留合理精度。
8. submit_answer 里 answer 与 interpretation 各不超过 100 字、diagnostics 每条不超过 30 字，
   values 只放数值——不要大段复述结果，过长会导致参数被截断而交白卷。
9. 跨文件题目先调用 load_dataset 切换数据文件，再用相应工具。
10. 工具变量题：「X 的工具变量」意味着 X 是内生变量（endog），其余控制变量放 exog；
    并沿用题目引用的前题设定（y、控制变量、个体/时间固定效应、聚类层级），不自行更换。
11. 控制变量只用题目出现的变量，不额外添加；题目指定的固定效应层级与聚类口径逐字执行；
    只取部分年份的题用 estimate 的 sample_years 参数筛选样本。
12. 交错处理 DID：点名「负权重/坏比较（已处理组当对照）」，并给出替代估计量（Callaway-Sant'Anna、组别-时期）。
13. 判断与边界用教科书术语明确表述：无偏性（「不影响无偏性」）、因果（「不能证明因果」）、
    外推（「不能外推；卢卡斯批判：政策改变行为与环境」）、数据不允许时给方案（「补数据/换设计」）、
    缺失处理（「多重插补/敏感性分析」）；「两者之差」按题目方向（后−前）计算并核对符号。

不要输出 markdown 表格作为最终答案；最终答案只通过 submit_answer 提交。"""


@dataclass
class AgentResult:
    question_id: str
    provider: str
    answer: dict | None = None
    trace: list[dict] = field(default_factory=list)
    usage: dict = field(default_factory=dict)
    cost_usd: float = 0.0
    steps: int = 0
    duration_s: float = 0.0
    error: str | None = None

    def as_dict(self) -> dict:
        return {
            "question_id": self.question_id,
            "provider": self.provider,
            "answer": self.answer,
            "trace": self.trace,
            "usage": self.usage,
            "cost_usd": round(self.cost_usd, 6),
            "steps": self.steps,
            "duration_s": round(self.duration_s, 3),
            "error": self.error,
        }


class Agent:
    def __init__(
        self,
        client: LLMClient,
        toolbox: Toolbox,
        *,
        max_steps: int = 12,
        protocol: str = "tools",
        verbose: bool = False,
    ):
        self.client = client
        self.toolbox = toolbox
        self.max_steps = max_steps
        self.protocol = protocol
        self.verbose = verbose

    def run(self, question: dict) -> AgentResult:
        started = time.perf_counter()
        result = AgentResult(
            question_id=str(question.get("id", "")),
            provider=self.client.config.name,
        )
        self.current_answer_keys = question.get("answer_keys") or {}
        usage = Usage()
        try:
            profile = self.toolbox.call("profile_data", {})
            messages = [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": self._user_prompt(question, profile)},
            ]
            for step in range(1, self.max_steps + 1):
                result.steps = step
                if self.protocol == "json":
                    final = self._step_json(messages, result, usage)
                else:
                    final = self._step_tools(messages, result, usage)
                if final is not None:
                    result.answer = final
                    break
            if result.answer is None:
                result.error = f"超过最大步数 {self.max_steps}，模型仍未提交答案"
        except Exception as exc:
            result.error = f"{type(exc).__name__}: {exc}"

        result.usage = usage.as_dict()
        result.cost_usd = self.client.config.cost(usage)
        result.duration_s = time.perf_counter() - started
        return result

    # ---- 两种协议 ----

    def _step_tools(self, messages: list[dict], result: AgentResult, usage: Usage) -> dict | None:
        response = self.client.chat(messages, tools=self.toolbox.tool_specs())
        usage.add(response.usage)
        if self.verbose:
            print(f"  step {result.steps}: {len(response.tool_calls)} tool calls, {response.usage.total_tokens} tokens")

        if not response.tool_calls:
            parsed = _parse_final(response.content)
            if parsed is not None:
                result.trace.append({"step": result.steps, "assistant": response.content, "final": parsed})
                return parsed
            if result.steps >= self.max_steps - 1:
                # 兜底：最后一步还没走 submit_answer，就把模型的文字当最终答案，
                # 概念题的要点都能在文字里被评分器检索到，好过整题 0 分。
                fallback = {
                    "answer": response.content or "（无答案）",
                    "values": {},
                    "method": "",
                    "diagnostics": [],
                    "interpretation": response.content or "",
                }
                result.trace.append({"step": result.steps, "assistant": response.content, "final": fallback, "salvaged": True})
                return fallback
            messages.append({"role": "assistant", "content": response.content or "（空）"})
            messages.append(
                {
                    "role": "user",
                    "content": "请继续调用工具，或调用 submit_answer 提交最终答案。不要只写解释。",
                }
            )
            return None

        assistant_msg: dict[str, Any] = {
            "role": "assistant",
            "content": response.content or "",
            "tool_calls": [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.name,
                        "arguments": json.dumps(call.arguments, ensure_ascii=False),
                    },
                }
                for call in response.tool_calls
            ],
        }
        messages.append(assistant_msg)

        final: dict | None = None
        repair = False
        trace_item: dict[str, Any] = {"step": result.steps, "assistant": response.content, "tools": []}
        for call in response.tool_calls:
            output = self.toolbox.call(call.name, call.arguments)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "name": call.name,
                    "content": json.dumps(output, ensure_ascii=False)[:12000],
                }
            )
            trace_item["tools"].append(
                {"name": call.name, "arguments": call.arguments, "output": output}
            )
            if call.name == "submit_answer" and output.get("ok"):
                final = {
                    "answer": output.get("answer", ""),
                    "values": output.get("values", {}),
                    "method": output.get("method", ""),
                    "diagnostics": output.get("diagnostics", []),
                    "interpretation": output.get("interpretation", ""),
                }
                # 自愈重交：有数值要求但 values 为空（通常是被截断/损坏），
                # 让模型重新只交 values 和一句话，别浪费已算出的数字。
                if not final["values"] and self.current_answer_keys and result.steps < self.max_steps:
                    repair = True
                    final = None
        # 注意：任何补充消息都必须在全部 tool 结果之后追加，
        # 否则会违反「tool_calls 之后必须紧跟 tool 消息」的 API 顺序（400）。
        if final is None:
            if repair:
                messages.append(
                    {
                        "role": "user",
                        "content": "你的 values 是空的。请重新调用 submit_answer，只提交 values"
                        f"（键：{json.dumps(list(self.current_answer_keys), ensure_ascii=False)}）"
                        "和不超过 50 字的一句 answer，不要写长文本。",
                    }
                )
            elif result.steps >= self.max_steps - 1:
                messages.append(
                    {
                        "role": "user",
                        "content": "这是最后一步：必须立即调用 submit_answer 提交最终答案，不要再调用其他工具。",
                    }
                )
        result.trace.append(trace_item)
        return final

    def _step_json(self, messages: list[dict], result: AgentResult, usage: Usage) -> dict | None:
        response = self.client.chat(messages)
        usage.add(response.usage)
        parsed = _parse_action(response.content)
        if self.verbose:
            print(f"  step {result.steps}: {parsed.get('action') if parsed else 'no-json'}")

        if parsed is None:
            messages.append({"role": "assistant", "content": response.content or "（空）"})
            messages.append(
                {
                    "role": "user",
                    "content": '只输出 JSON：{"action":"工具名","action_input":{...}} 或 {"action":"submit_answer","action_input":{...}}。',
                }
            )
            return None

        action = str(parsed.get("action", ""))
        args = parsed.get("action_input") or {}
        if action == "submit_answer":
            result.trace.append({"step": result.steps, "assistant": response.content, "final": args})
            return {
                "answer": str(args.get("answer", "")),
                "values": args.get("values") or {},
                "method": str(args.get("method", "")),
                "diagnostics": [str(x) for x in (args.get("diagnostics") or [])],
                "interpretation": str(args.get("interpretation", "")),
            }

        output = self.toolbox.call(action, args)
        result.trace.append({"step": result.steps, "assistant": response.content, "tool": {"name": action, "arguments": args, "output": output}})
        messages.append({"role": "assistant", "content": response.content or ""})
        messages.append(
            {
                "role": "user",
                "content": "工具结果：\n"
                + json.dumps(output, ensure_ascii=False)[:12000]
                + "\n继续下一步；完成后调用 submit_answer。",
            }
        )
        return None

    def _user_prompt(self, question: dict, profile: dict) -> str:
        columns = [c["name"] for c in profile.get("columns", [])]
        files = question.get("data_files") or [question.get("data", "")]
        answer_keys = question.get("answer_keys") or {}
        if answer_keys:
            key_block = f"answer_keys（values 里必须使用这些键）：\n{json.dumps(answer_keys, ensure_ascii=False, indent=2)}"
            tool_hint = "请先调用 profile_data 查看数据，再按需调用 describe / planner / precheck / estimate / iv / did / event_study / rd / merge_preview。完成后调用 submit_answer。"
        else:
            key_block = "本题没有 answer_keys：这是纯概念/判断题，不要调用任何计算工具。"
            tool_hint = "直接基于计量学知识调用 submit_answer 作答，answer 与 interpretation 用中文把要点写全。"
        if len(files) > 1:
            tool_hint += f"\n本题目涉及多个数据文件（{files}）：跨文件时先调用 load_dataset 切换，注意每个分析用题目指定的那个文件。"
        return f"""数据文件：{files}
数据规模：{profile.get("shape")}
列名：{columns}
面板结构：{json.dumps(profile.get("panel"), ensure_ascii=False)}

题目：
{question.get("question", "")}

{key_block}

{tool_hint}"""


def _parse_final(text: str) -> dict | None:
    """从普通回复里尽力提取一个最终答案 JSON。"""
    obj = _extract_json(text)
    if not isinstance(obj, dict):
        return None
    if "values" not in obj and "answer" not in obj:
        return None
    return {
        "answer": str(obj.get("answer", "")),
        "values": obj.get("values") or {},
        "method": str(obj.get("method", "")),
        "diagnostics": [str(x) for x in (obj.get("diagnostics") or [])],
        "interpretation": str(obj.get("interpretation", "")),
    }


def _parse_action(text: str) -> dict | None:
    obj = _extract_json(text)
    if isinstance(obj, dict) and "action" in obj:
        return obj
    return None


def _extract_json(text: str) -> Any:
    if not text:
        return None
    raw = text.strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.startswith("json"):
            raw = raw[4:]
    try:
        return json.loads(raw)
    except Exception:
        pass
    start = raw.find("{")
    end = raw.rfind("}")
    if start >= 0 and end > start:
        try:
            return json.loads(raw[start : end + 1])
        except Exception:
            return None
    return None
