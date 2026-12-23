"""长程/短程任务差异分析（期末加分项 2 的复现脚本）。

把 100 题按题目自带的 horizon 字段分成 short / medium / long 三档，
用与 report.py 相同的运行结果与评分，对比四套系统在各档的得分、
harness 实际工具调用步数与耗时。结论写入 stdout 与 eval/long_short.md。
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SYS = [
    ("ours_deepseek", "自研 harness（工具调用 ReAct，DeepSeek）"),
    ("direct_deepseek", "基线 A：单轮直答（无工具，DeepSeek）"),
    ("code_deepseek", "基线 B：代码解释器 ReAct（DeepSeek）"),
    ("code_glm", "基线 C：代码解释器 ReAct（GLM-4-Air）"),
]


def load_questions() -> dict[str, dict]:
    qs = {}
    for line in (ROOT / "benchmark" / "questions.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            q = json.loads(line)
            qs[q["id"]] = q
    return qs


def load_runs() -> dict[str, dict[str, dict]]:
    runs = {}
    for name, _ in SYS:
        rows = [
            json.loads(line)
            for line in (ROOT / "eval" / "runs" / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        runs[name] = {r["question_id"]: r for r in rows}
    return runs


def main() -> None:
    qs = load_questions()
    runs = load_runs()
    order = ["short", "medium", "long"]
    table = []
    for h in order:
        ids = sorted(qid for qid, q in qs.items() if q.get("horizon") == h)
        cells: dict[str, float] = {}
        for name, _ in SYS:
            scores = [runs[name][i]["score"] for i in ids]
            cells[name] = sum(scores) / len(scores)
        steps = [runs["ours_deepseek"][i]["steps"] for i in ids]
        durs = [runs["ours_deepseek"][i]["duration_s"] for i in ids]
        table.append(
            {
                "horizon": h,
                "n": len(ids),
                "ids": ids,
                **cells,
                "gap_direct": cells["ours_deepseek"] - cells["direct_deepseek"],
                "gap_code_ds": cells["ours_deepseek"] - cells["code_deepseek"],
                "mean_steps": sum(steps) / len(steps),
                "mean_duration": sum(durs) / len(durs),
            }
        )
        print(
            f"{h:>7} n={len(ids):>3}  harness={cells['ours_deepseek']:6.2f}  "
            f"直答={cells['direct_deepseek']:6.2f}  DS代码={cells['code_deepseek']:6.2f}  "
            f"GLM代码={cells['code_glm']:6.2f}  "
            f"Δ直答={cells['ours_deepseek'] - cells['direct_deepseek']:+6.2f}  "
            f"ΔDS代码={cells['ours_deepseek'] - cells['code_deepseek']:+6.2f}  "
            f"步数={sum(steps) / len(steps):4.1f}  耗时={sum(durs) / len(durs):4.1f}s"
        )

    # 典型案例：每题在四套系统上的得分
    cases = ["q01", "q76", "q91", "q100"]
    print("\n案例（题号: horizon）")
    for cid in cases:
        q = qs[cid]
        line = f"{cid} [{q.get('horizon')}]: " + "  ".join(
            f"{name.split('_')[0]}-{runs[name][cid]['score']:.1f}"
            for name, _ in SYS
        )
        line += f"  harness步数={runs['ours_deepseek'][cid]['steps']}"
        print(line)

    out = ROOT / "eval" / "long_short.md"
    lines = [
        "# 长程与短程任务差异（分组数据）",
        "",
        "由 `python -m eval.long_short` 生成；评分器与 report.md 相同。",
        "",
        "| 档位 | 题数 | harness | 直答 | DS 代码 | GLM 代码 | harness−直答 | harness−DS 代码 | harness 步数 | harness 耗时 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for t in table:
        lines.append(
            f"| {t['horizon']} | {t['n']} | {t['ours_deepseek']:.2f} | {t['direct_deepseek']:.2f} | "
            f"{t['code_deepseek']:.2f} | {t['code_glm']:.2f} | {t['gap_direct']:+.2f} | "
            f"{t['gap_code_ds']:+.2f} | {t['mean_steps']:.1f} | {t['mean_duration']:.1f}s |"
        )
    lines += [
        "",
        "## 各档题号",
        "",
    ]
    for t in table:
        lines.append(f"- **{t['horizon']}（{t['n']} 题）**：{'、'.join(t['ids'])}")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n写入 {out}")


if __name__ == "__main__":
    main()
