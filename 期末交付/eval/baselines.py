"""两组对照基线。

A. direct：DeepSeek 直接读题 + 数据摘要，一次作答，不用工具。
B. code：GLM 写 Python 代码，在进程级沙箱里执行，最多迭代 3 轮。

两者与自研 harness 使用同一套题目、同一份数据、同一个评分器。
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

import pandas as pd

from finmetrics import sandbox
from harness.llm import LLMClient, Usage


def extract_json(text: str) -> dict | None:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.startswith("json"):
            raw = raw[4:]
    try:
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except Exception:
        pass
    start, end = raw.find("{"), raw.rfind("}")
    if start >= 0 and end > start:
        try:
            obj = json.loads(raw[start : end + 1])
            return obj if isinstance(obj, dict) else None
        except Exception:
            return None
    return None


def extract_code_block(text: str) -> str | None:
    """从 ```python ... ``` 围栏里提取代码。

    弱模型（如 glm-4-flash）经常无视 JSON 协议、直接输出代码块；
    真实的代码解释器应该容忍这种输出，把代码块拿去执行，而不是判 0 分。
    """
    import re

    raw = text or ""
    for fence in ("```python", "```"):
        start = raw.find(fence)
        if start >= 0:
            body = raw[start + len(fence):]
            end = body.find("```")
            if end > 0:
                code = body[:end].strip()
                if code:
                    return code
    return None


def _answer_from(obj: dict | None) -> dict | None:
    if not obj:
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


def _data_summary(paths: list[Path], rows: int = 5) -> str:
    parts = []
    for path in paths:
        df = pd.read_csv(path)
        head = df.head(rows).to_string(index=False)
        parts.append(
            f"数据文件：{path.name}\n规模：{df.shape[0]} 行 × {df.shape[1]} 列\n"
            f"列：{list(df.columns)}\n前 {rows} 行：\n{head}"
        )
    return "\n\n".join(parts)


def direct_answer(question: dict, client: LLMClient, data_dir: Path) -> dict:
    import time

    started = time.perf_counter()
    usage = Usage()
    trace: list[dict] = []
    try:
        files = question.get("data_files") or [question["data"]]
        summary = _data_summary([data_dir / name for name in files])
        prompt = f"""你只能根据题面与数据摘要作答，不能运行代码、不能调用工具。

{summary}

题目：{question['question']}

answer_keys（values 的键必须一致）：
{json.dumps(question.get('answer_keys') or {}, ensure_ascii=False, indent=2)}

只输出一个 JSON 对象，字段为 answer、values、method、diagnostics、interpretation。
answer、method、diagnostics、interpretation 必须用中文书写。
数值必须给出你认为最合理的估计；不确定也要给，不要留空。"""
        response = client.chat(
            [
                {"role": "system", "content": "你是金融计量学助教，擅长根据数据摘要判断模型并给出答案。"},
                {"role": "user", "content": prompt},
            ]
        )
        usage.add(response.usage)
        obj = extract_json(response.content)
        answer = _answer_from(obj)
        trace.append({"content": response.content[:2000], "parsed": bool(answer)})
        return {
            "answer": answer,
            "usage": usage.as_dict(),
            "duration_s": round(time.perf_counter() - started, 3),
            "trace": trace,
            "error": None if answer else "未能解析出最终 JSON",
        }
    except Exception as exc:
        return {
            "answer": None,
            "usage": usage.as_dict(),
            "duration_s": round(time.perf_counter() - started, 3),
            "trace": trace,
            "error": f"{type(exc).__name__}: {exc}",
        }


CODE_SYSTEM = """你是金融计量分析助手。你可以写 Python 代码在沙箱里执行。
可用库：pandas、numpy、scipy、statsmodels、linearmodels。
数据文件固定为当前目录下的 data.csv。
禁止联网、禁止读取其他文件。

重要执行规则：
1. 你的 code 会被**直接当作 Python 脚本执行**（等价于 python script.py）。
   因此 code 里只能写 Python 语句，绝对不要写 `python`、`pip`、`bash` 这类 shell 命令，
   不要写 ``` 代码块标记，不要用 input()。
2. 如果执行失败（STDERR 非空或 ok=false），必须根据报错**重写代码再试一次**，
   绝不允许把报错信息直接当成最终答案。
3. 代码必须把关键结果 print 出来。

每一步只输出一个 JSON（不要输出任何其他文字）：
- 继续分析：{"action":"run","code":"python 代码"}
- 最终作答：{"action":"final","answer":"...","values":{...},"method":"...","diagnostics":[...],"interpretation":"..."}

final 里的 answer / method / diagnostics / interpretation 必须用中文书写。

示例（正确写法）：
{"action":"run","code":"import pandas as pd\\ndf = pd.read_csv('data.csv')\\nprint(df.shape)"}"""


def code_interpreter_answer(
    question: dict,
    client: LLMClient,
    data_dir: Path,
    *,
    max_steps: int = 3,
    timeout: int = 120,
) -> dict:
    import time

    started = time.perf_counter()
    usage = Usage()
    trace: list[dict] = []
    files = question.get("data_files") or [question["data"]]
    concept_only = not (question.get("answer_keys") or {})
    with tempfile.TemporaryDirectory(prefix="fin_code_baseline_") as tmp:
        workdir = Path(tmp)
        for name in files:
            shutil.copy(data_dir / name, workdir / name)
        shutil.copy(data_dir / question["data"], workdir / "data.csv")

        if concept_only:
            user_prompt = f"""当前目录文件：{', '.join(['data.csv', *files])}

题目：{question['question']}

本题是纯概念/判断题（没有 answer_keys）。不需要写代码、不需要读数据。
请直接输出最终 JSON：
{{"action":"final","answer":"...","values":{{}},"method":"...","diagnostics":[],"interpretation":"..."}}
answer 与 interpretation 用中文把要点写全。"""
        else:
            user_prompt = f"""当前目录文件：{', '.join(['data.csv', *files])}

题目：{question['question']}

answer_keys（values 的键必须一致）：
{json.dumps(question.get('answer_keys') or {}, ensure_ascii=False, indent=2)}

先写代码查看数据并完成计算；拿到输出后再提交最终 JSON。"""
        messages = [
            {"role": "system", "content": CODE_SYSTEM},
            {"role": "user", "content": user_prompt},
        ]
        try:
            for _ in range(max_steps):
                response = client.chat(messages)
                usage.add(response.usage)
                obj = extract_json(response.content)
                if obj and obj.get("action") == "final":
                    answer = _answer_from(obj)
                    trace.append({"final": response.content[:2000]})
                    return {
                        "answer": answer,
                        "usage": usage.as_dict(),
                        "duration_s": round(time.perf_counter() - started, 3),
                        "trace": trace,
                        "error": None if answer else "final 缺少 values/answer",
                    }
                # 概念题不需要代码：任何非 final 输出都催一次直接作答
                if concept_only:
                    messages.append({"role": "assistant", "content": response.content or ""})
                    messages.append(
                        {
                            "role": "user",
                            "content": "本题不需要写代码。请立即输出 final JSON，answer 与 interpretation 用中文把要点写全。",
                        }
                    )
                    continue
                # 回退：模型不输出 JSON、直接给了 ```python 代码块 → 提取并执行
                code = None
                if not (obj and obj.get("action") == "run" and obj.get("code")):
                    code = extract_code_block(response.content)
                if code:
                    obj = {"action": "run", "code": code}
                    trace.append({"code_block_fallback": True})
                if not obj or obj.get("action") != "run" or not obj.get("code"):
                    messages.append({"role": "assistant", "content": response.content or ""})
                    messages.append(
                        {
                            "role": "user",
                            "content": '只输出 JSON：{"action":"run","code":"..."} 或 {"action":"final",...}。',
                        }
                    )
                    continue

                result = sandbox.run_script(str(obj["code"]), workdir, timeout=timeout)
                trace.append(
                    {
                        "code": str(obj["code"])[:3000],
                        "ok": result.ok,
                        "stdout": result.stdout[-4000:],
                        "stderr": result.stderr[-2000:],
                    }
                )
                messages.append({"role": "assistant", "content": response.content})
                messages.append(
                    {
                        "role": "user",
                        "content": "执行结果：\nSTDOUT:\n"
                        + result.stdout[-6000:]
                        + "\nSTDERR:\n"
                        + result.stderr[-2000:]
                        + "\n请继续下一步，或提交 final JSON。",
                    }
                )
            # 最后再给一次收口机会
            response = client.chat(messages)
            usage.add(response.usage)
            answer = _answer_from(extract_json(response.content))
            if answer is None and not concept_only:
                # 收口回复仍是代码：执行它，再要求一次最终答案
                closing_obj = extract_json(response.content) or {}
                closing_code = extract_code_block(response.content) or closing_obj.get("code")
                if closing_code:
                    result = sandbox.run_script(str(closing_code), workdir, timeout=timeout)
                    trace.append(
                        {
                            "code": str(closing_code)[:3000],
                            "ok": result.ok,
                            "stdout": result.stdout[-4000:],
                            "stderr": result.stderr[-2000:],
                        }
                    )
                    messages.append({"role": "assistant", "content": response.content})
                    messages.append(
                        {
                            "role": "user",
                            "content": "执行结果：\nSTDOUT:\n"
                            + result.stdout[-6000:]
                            + "\nSTDERR:\n"
                            + result.stderr[-2000:]
                            + "\n现在只输出 final JSON，不要输出代码。",
                        }
                    )
                    response = client.chat(messages)
                    usage.add(response.usage)
                    answer = _answer_from(extract_json(response.content))
            if answer is None and (response.content or "").strip():
                # 兜底：把最后一段文字当成答案（概念题要点在文字里可被评分器检索到）
                answer = {
                    "answer": response.content,
                    "values": {},
                    "method": "",
                    "diagnostics": [],
                    "interpretation": response.content,
                }
                trace.append({"salvaged": True})
            trace.append({"final_forced": response.content[:2000]})
            return {
                "answer": answer,
                "usage": usage.as_dict(),
                "duration_s": round(time.perf_counter() - started, 3),
                "trace": trace,
                "error": None if answer else "超过最大步数仍未提交答案",
            }
        except Exception as exc:
            return {
                "answer": None,
                "usage": usage.as_dict(),
                "duration_s": round(time.perf_counter() - started, 3),
                "trace": trace,
                "error": f"{type(exc).__name__}: {exc}",
            }
