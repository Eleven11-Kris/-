"""评分上限校验：把每题的 rubric 标准答案喂给评分器，应全部 100 分。

这不是模型基线，只用来证明「标准答案 + 评分器」自身一致。
"""

from __future__ import annotations

import json
from pathlib import Path

from benchmark.scorer import score_answer

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS = ROOT / "benchmark" / "questions.jsonl"
OUT = ROOT / "eval" / "runs" / "oracle.jsonl"


def main() -> None:
    rows = []
    for line in QUESTIONS.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        q = json.loads(line)
        values = {}
        text = []
        for criterion in q["rubric"]["criteria"]:
            if criterion["type"] in {"numeric", "choice"}:
                values[criterion["id"]] = criterion["value"]
            else:
                options = list(criterion.get("any") or [])
                for group in criterion.get("all") or []:
                    options.extend(group if isinstance(group, list) else [group])
                text.extend(options)
        answer = {
            "answer": " ".join(text),
            "values": values,
            "method": " ".join(text),
            "diagnostics": text,
            "interpretation": " ".join(text),
        }
        scored = score_answer(q, answer)
        rows.append(
            {
                "question_id": q["id"],
                "method": "oracle",
                "category": q["category"],
                "answer": answer,
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                "cost_usd": 0,
                "score": scored["score"],
                "score_detail": scored,
                "error": None,
            }
        )

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    scores = [r["score"] for r in rows]
    print(f"oracle: {len(rows)} 题，平均 {sum(scores)/len(scores):.2f}，写入 {OUT}")


if __name__ == "__main__":
    main()
