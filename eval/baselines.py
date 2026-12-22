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
            "trace": trace,
            "error": None if answer else "未能解析出最终 JSON",
        }
    except Exception as exc:
        return {
            "answer": None,
            "usage": usage.as_dict(),
            "trace": trace,
            "error": f"{type(exc).__name__}: {exc}",
        }


CODE_SYSTEM = """你是金融计量分析助手。你可以写 Python 代码在沙箱里执行。
可用库：pandas、numpy、scipy、statsmodels、linearmodels。
数据文件固定为当前目录下的 data.csv。
禁止联网、禁止读取其他文件。

每一步只输出一个 JSON：
- 继续分析：{"action":"run","code":"python 代码"}
- 最终作答：{"action":"final","answer":"...","values":{...},"method":"...","diagnostics":[...],"interpretation":"..."}

代码必须把关键结果 print 出来；不要用 input()；不要画图。"""


def code_interpreter_answer(
    question: dict,
    client: LLMClient,
    data_dir: Path,
    *,
    max_steps: int = 3,
    timeout: int = 120,
) -> dict:
    usage = Usage()
    trace: list[dict] = []
    files = question.get("data_files") or [question["data"]]
    with tempfile.TemporaryDirectory(prefix="fin_code_baseline_") as tmp:
        workdir = Path(tmp)
        for name in files:
            shutil.copy(data_dir / name, workdir / name)
        shutil.copy(data_dir / question["data"], workdir / "data.csv")
        messages = [
            {"role": "system", "content": CODE_SYSTEM},
            {
                "role": "user",
                "content": f"""当前目录文件：{', '.join(['data.csv', *files])}

题目：{question['question']}

answer_keys（values 的键必须一致）：
{json.dumps(question.get('answer_keys') or {}, ensure_ascii=False, indent=2)}

先写代码查看数据并完成计算；拿到输出后再提交最终 JSON。""",
            },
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
                        "trace": trace,
                        "error": None if answer else "final 缺少 values/answer",
                    }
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
            trace.append({"final_forced": response.content[:2000]})
            return {
                "answer": answer,
                "usage": usage.as_dict(),
                "trace": trace,
                "error": None if answer else "超过最大步数仍未提交答案",
            }
        except Exception as exc:
            return {
                "answer": None,
                "usage": usage.as_dict(),
                "trace": trace,
                "error": f"{type(exc).__name__}: {exc}",
            }
