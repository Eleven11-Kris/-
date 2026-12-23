"""结果呈现：系数表、诊断摘要。

所有数字都直接来自 EstimateResult，不经过语言模型。
"""

from __future__ import annotations

from .schema import EstimateResult


def stars(p: float) -> str:
    if p < 0.01:
        return "***"
    if p < 0.05:
        return "**"
    if p < 0.1:
        return "*"
    return ""


def coef_table_markdown(res: EstimateResult) -> str:
    lines = ["| 变量 | 系数 | 标准误 | t 值 | p 值 | 95% 置信区间 |", "|---|---:|---:|---:|---:|---|"]
    for c in res.params:
        lines.append(
            f"| {c.name} | {c.coef:.4f}{c.stars} | {c.se:.4f} | {c.tstat:.3f} | "
            f"{c.pvalue:.4f} | [{c.ci_low:.4f}, {c.ci_high:.4f}] |"
        )
    lines.append("")
    lines.append(f"观测数 N = {res.nobs}")
    if res.r2 is not None:
        lines.append(f"R² = {res.r2:.4f}" + (f"，调整 R² = {res.r2_adj:.4f}" if res.r2_adj is not None else ""))
    if res.r2_within is not None:
        lines.append(f"组内 R² = {res.r2_within:.4f}")
    lines.append("显著性：*** p<0.01, ** p<0.05, * p<0.1")
    return "\n".join(lines)


def summary_lines(res: EstimateResult) -> list[str]:
    out = [f"{res.estimator_label}：{res.formula}"]
    out.append(f"样本量 {res.nobs}" + (f"，个体 {res.n_entities}" if res.n_entities else "") + (f"，时期 {res.n_periods}" if res.n_periods else ""))
    if res.r2 is not None:
        out.append(f"R²={res.r2:.4f}")
    for d in res.diagnostics:
        if d.verdict in {"warn", "bad"}:
            out.append(f"[{d.label}] {d.message}")
    for w in res.warnings:
        out.append(f"[提示] {w}")
    return out
