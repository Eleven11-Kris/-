"""把 eval/runs/*.jsonl 汇总成 Markdown 报告。"""

from __future__ import annotations

import json
from pathlib import Path

from benchmark.scorer import summarize

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "eval" / "runs"
OUT = ROOT / "eval" / "report.md"


def load_runs() -> dict[str, list[dict]]:
    runs = {}
    for path in sorted(RUNS.glob("*.jsonl")):
        rows = [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        if rows:
            runs[path.stem] = rows
    return runs


def main() -> None:
    runs = load_runs()
    if not runs:
        print("没有 eval/runs/*.jsonl，先运行 eval.run_eval")
        return

    lines = ["# 期末 benchmark 结果", ""]
    lines.append("同一套 50 题、同一份数据、同一个连续评分器。")
    lines.append("")
    lines.append("| 方法 | 平均分 | 中位数 | 最低 | 最高 | 总 token | 平均 token | 估算成本(USD) | 错误数 |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    summaries = {}
    for name, rows in runs.items():
        s = summarize(rows)
        summaries[name] = s
        lines.append(
            f"| {name} | {s['mean_score']} | {s['median_score']} | {s['min_score']} | "
            f"{s['max_score']} | {s['total_tokens']} | {s['mean_tokens']} | "
            f"{s.get('total_cost_usd', 0)} | {s['errors']} |"
        )

    categories = sorted({c for s in summaries.values() for c in s["by_category"]})
    if categories:
        lines += ["", "## 分类得分", "", "| 类别 | " + " | ".join(runs) + " |"]
        lines.append("|---|" + "---:|" * len(runs))
        for category in categories:
            cells = [str(summaries[name]["by_category"].get(category, "-")) for name in runs]
            lines.append(f"| {category} | " + " | ".join(cells) + " |")

    lines += ["", "## 典型失败案例", ""]
    for name, rows in runs.items():
        bad = sorted([r for r in rows if r.get("score", 100) < 60], key=lambda r: r.get("score", 0))[:5]
        if bad:
            lines.append(f"### {name}")
            for row in bad:
                error = row.get("error") or "答案不完整/数值偏离"
                lines.append(
                    f"- `{row['question_id']}`（{row.get('category', '')}）得分 {row.get('score')}：{error}"
                )
            lines.append("")

    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"写入 {OUT}")


if __name__ == "__main__":
    main()
