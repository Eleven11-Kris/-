"""批量跑 benchmark 的命令行入口。

示例：
    python -m harness.cli --provider deepseek --all --out eval/runs/ours_deepseek.jsonl
    python -m harness.cli --provider glm --all --protocol json
    python -m harness.cli --provider deepseek --question q01
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from harness.agent import Agent
from harness.llm import LLMClient, load_provider
from harness.tools import Toolbox

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_QUESTIONS = ROOT / "benchmark" / "questions.jsonl"
DEFAULT_DATA = ROOT / "benchmark" / "data"


def load_questions(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="金融计量 harness benchmark runner")
    parser.add_argument("--provider", default="deepseek", help="deepseek / glm / openai / fin")
    parser.add_argument("--model", default=None)
    parser.add_argument("--questions", default=str(DEFAULT_QUESTIONS))
    parser.add_argument("--data-dir", default=str(DEFAULT_DATA))
    parser.add_argument("--question", default=None, help="只跑指定 id")
    parser.add_argument("--all", action="store_true", help="跑全部题目")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--out", default=None)
    parser.add_argument("--max-steps", type=int, default=10)
    parser.add_argument("--protocol", choices=["tools", "json"], default="tools")
    parser.add_argument("--no-score", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="只校验题目与数据，不调用模型")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    questions = load_questions(Path(args.questions))
    if args.question:
        questions = [q for q in questions if q.get("id") == args.question]
    elif not args.all:
        parser.error("请使用 --all 或 --question <id>")
    if args.limit:
        questions = questions[: args.limit]
    if not questions:
        print("没有匹配的题目", file=sys.stderr)
        return 2

    data_dir = Path(args.data_dir)
    if args.dry_run:
        for q in questions:
            path = data_dir / str(q.get("data", ""))
            if not path.exists():
                print(f"[missing] {q['id']} {path}", file=sys.stderr)
                return 1
        print(f"校验通过：{len(questions)} 道题，数据目录 {data_dir}")
        return 0

    try:
        config = load_provider(args.provider, args.model)
    except Exception as exc:
        print(f"无法加载模型配置：{exc}", file=sys.stderr)
        return 2
    client = LLMClient(config)

    out_path = Path(args.out or (ROOT / "eval" / "runs" / f"ours_{args.provider}.jsonl"))
    out_path.parent.mkdir(parents=True, exist_ok=True)

    from benchmark.scorer import score_answer

    scores: list[float] = []
    with out_path.open("w", encoding="utf-8") as fh:
        for index, question in enumerate(questions, 1):
            if not args.quiet:
                print(f"[{index}/{len(questions)}] {question['id']} {question.get('category', '')}")
            toolbox = Toolbox(data_dir / str(question["data"]), data_dir=data_dir)
            agent = Agent(
                client,
                toolbox,
                max_steps=args.max_steps,
                protocol=args.protocol,
                verbose=not args.quiet,
            )
            result = agent.run(question)
            row = result.as_dict()
            if not args.no_score:
                scored = score_answer(question, result.answer or {})
                row["score"] = scored["score"]
                row["score_detail"] = scored
                scores.append(scored["score"])
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            fh.flush()
            if not args.quiet:
                score_text = f" score={row.get('score')}" if "score" in row else ""
                err = f" error={result.error}" if result.error else ""
                print(f"  -> tokens={result.usage.get('total_tokens')} steps={result.steps}{score_text}{err}")

    if scores:
        print(f"完成 {len(scores)} 题，平均分 {sum(scores)/len(scores):.2f}，输出 {out_path}")
    else:
        print(f"完成 {len(questions)} 题，输出 {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
