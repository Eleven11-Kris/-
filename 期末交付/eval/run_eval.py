"""统一跑三套系统：自研 harness、DeepSeek 直答、GLM 代码解释器。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from benchmark.scorer import score_answer, summarize
from eval.baselines import code_interpreter_answer, direct_answer
from harness.agent import Agent
from harness.llm import LLMClient, Usage, load_provider
from harness.tools import Toolbox

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS = ROOT / "benchmark" / "questions.jsonl"
DATA = ROOT / "benchmark" / "data"
RUNS = ROOT / "eval" / "runs"


def load_questions(limit: int | None = None, question_id: str | None = None) -> list[dict]:
    rows = [
        json.loads(line)
        for line in QUESTIONS.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if question_id:
        rows = [q for q in rows if q["id"] == question_id]
    if limit:
        rows = rows[:limit]
    return rows


def run_ours(questions: list[dict], provider: str, model: str | None, max_steps: int, protocol: str) -> list[dict]:
    client = LLMClient(load_provider(provider, model))
    rows = []
    for q in questions:
        toolbox = Toolbox(DATA / q["data"], data_dir=DATA)
        result = Agent(client, toolbox, max_steps=max_steps, protocol=protocol).run(q)
        row = result.as_dict()
        row.update({"method": f"ours_{provider}", "category": q["category"]})
        row["score_detail"] = score_answer(q, result.answer or {})
        row["score"] = row["score_detail"]["score"]
        rows.append(row)
        print(f"  {q['id']} score={row['score']} tokens={row['usage'].get('total_tokens')} err={result.error}")
    return rows


def run_direct(questions: list[dict], provider: str, model: str | None) -> list[dict]:
    client = LLMClient(load_provider(provider, model))
    rows = []
    for q in questions:
        result = direct_answer(q, client, DATA)
        row = {
            "question_id": q["id"],
            "method": f"direct_{provider}",
            "category": q["category"],
            "answer": result["answer"],
            "usage": result["usage"],
            "duration_s": result.get("duration_s", 0.0),
            "cost_usd": round(client.config.cost(Usage(**result["usage"])), 6),
            "trace": result["trace"],
            "error": result["error"],
        }
        row["score_detail"] = score_answer(q, result["answer"] or {})
        row["score"] = row["score_detail"]["score"]
        rows.append(row)
        print(f"  {q['id']} score={row['score']} tokens={row['usage'].get('total_tokens')} err={result['error']}")
    return rows


def run_code(questions: list[dict], provider: str, model: str | None, max_steps: int) -> list[dict]:
    client = LLMClient(load_provider(provider, model))
    rows = []
    for q in questions:
        result = code_interpreter_answer(q, client, DATA, max_steps=max_steps)
        row = {
            "question_id": q["id"],
            "method": f"code_{provider}",
            "category": q["category"],
            "answer": result["answer"],
            "usage": result["usage"],
            "duration_s": result.get("duration_s", 0.0),
            "cost_usd": round(client.config.cost(Usage(**result["usage"])), 6),
            "trace": result["trace"],
            "error": result["error"],
        }
        row["score_detail"] = score_answer(q, result["answer"] or {})
        row["score"] = row["score_detail"]["score"]
        rows.append(row)
        print(f"  {q['id']} score={row['score']} tokens={row['usage'].get('total_tokens')} err={result['error']}")
    return rows


def save(rows: list[dict], name: str) -> Path:
    RUNS.mkdir(parents=True, exist_ok=True)
    path = RUNS / f"{name}.jsonl"
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"\n{name}: 平均分 {summarize(rows)['mean_score']}，写入 {path}")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--method", choices=["ours", "direct", "code", "all"], default="all")
    parser.add_argument("--provider", default="deepseek", help="ours/direct 的 provider")
    parser.add_argument("--code-provider", default="glm", help="code baseline 的 provider")
    parser.add_argument("--model", default=None)
    parser.add_argument("--code-model", default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--question", default=None)
    parser.add_argument("--max-steps", type=int, default=10)
    parser.add_argument("--protocol", choices=["tools", "json"], default="tools")
    args = parser.parse_args(argv)

    questions = load_questions(args.limit, args.question)
    if not questions:
        print("没有题目")
        return 2

    if args.method in {"ours", "all"}:
        print(f"\n=== ours ({args.provider}) ===")
        save(run_ours(questions, args.provider, args.model, args.max_steps, args.protocol), f"ours_{args.provider}")

    if args.method in {"direct", "all"}:
        print(f"\n=== direct ({args.provider}) ===")
        save(run_direct(questions, args.provider, args.model), f"direct_{args.provider}")

    if args.method in {"code", "all"}:
        print(f"\n=== code interpreter ({args.code_provider}) ===")
        save(
            run_code(questions, args.code_provider, args.code_model, max(5, args.max_steps - 3)),
            f"code_{args.code_provider}",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
