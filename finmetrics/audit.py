"""数据体检：从"文件能不能读"推进到"变量能不能用"。

三块内容：
  1 变量画像   缺失、分布、极端值、偏度峰度
  2 变异分解   组内（Within）与组间（Between）标准差及其占比
  3 面板完整性 个体期数分布、缺失的个体—时间格、重复记录、时间断点

变异分解是面板教学里最容易被跳过、又最关键的一步：
固定效应只用组内变异，如果某个变量 90% 的变异都来自组间，
那么它在固定效应模型里几乎没有信息量，系数自然不稳定。
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def _f(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if not np.isfinite(v) else round(v, 6)


def variable_report(df: pd.DataFrame, cols: list[str], entity: str | None = None) -> list[dict]:
    out: list[dict] = []
    for c in cols:
        if c not in df.columns:
            continue
        s = pd.to_numeric(df[c], errors="coerce") if pd.api.types.is_numeric_dtype(df[c]) else None
        n = int(df[c].notna().sum())
        miss = int(df[c].isna().sum())
        row = {
            "name": c,
            "dtype": str(df[c].dtype),
            "n": n,
            "missing": miss,
            "missing_rate": round(miss / len(df), 4) if len(df) else None,
            "nunique": int(df[c].nunique(dropna=True)),
            "numeric": s is not None,
        }
        if s is None or s.notna().sum() < 3:
            out.append(row)
            continue

        v = s.dropna()
        q1, q99 = v.quantile(0.01), v.quantile(0.99)
        row.update(
            {
                "mean": _f(v.mean()),
                "sd": _f(v.std(ddof=1)),
                "min": _f(v.min()),
                "p1": _f(q1),
                "p25": _f(v.quantile(0.25)),
                "p50": _f(v.median()),
                "p75": _f(v.quantile(0.75)),
                "p99": _f(q99),
                "max": _f(v.max()),
                "skew": _f(v.skew()),
                "kurt": _f(v.kurt()),
                "outliers": int(((v < q1) | (v > q99)).sum()),
            }
        )

        if entity and entity in df.columns:
            tmp = df.assign(_v=s).dropna(subset=["_v"])
            g = tmp.groupby(entity)["_v"]
            within_sd = float(g.std(ddof=0).mean()) if g.ngroups else float("nan")
            between_sd = float(g.mean().std(ddof=0)) if g.ngroups else float("nan")
            total = np.sqrt(within_sd**2 + between_sd**2) if np.isfinite(within_sd) and np.isfinite(between_sd) else float("nan")
            row.update(
                {
                    "within_sd": _f(within_sd),
                    "between_sd": _f(between_sd),
                    "within_share": _f(within_sd**2 / total**2) if total and total > 0 else None,
                    "constant_within": bool(np.isfinite(within_sd) and within_sd == 0),
                }
            )
        out.append(row)
    return out


def panel_report(df: pd.DataFrame, entity: str, time: str) -> dict:
    if entity not in df.columns or time not in df.columns:
        return {"ok": False, "reason": "缺少个体或时间列"}

    d = df[[entity, time]].copy()
    d[time] = pd.to_numeric(d[time], errors="coerce")
    n_entities = int(d[entity].nunique())
    n_periods = int(d[time].nunique())
    expected = n_entities * n_periods
    actual = int(len(d))
    dup = int(d.duplicated(subset=[entity, time]).sum())

    per_entity = d.groupby(entity)[time].nunique()
    counts = {
        "min": int(per_entity.min()) if len(per_entity) else 0,
        "median": float(per_entity.median()) if len(per_entity) else 0,
        "max": int(per_entity.max()) if len(per_entity) else 0,
    }

    # 时间断点：相邻期差 > 1 的个数
    gaps = 0
    gap_entities = 0
    for _, s in d.groupby(entity)[time]:
        t = s.dropna().sort_values().unique()
        if len(t) > 1 and np.any(np.diff(t) > 1):
            gaps += int(np.sum(np.diff(t) > 1))
            gap_entities += 1

    years = sorted(d[time].dropna().unique().tolist())
    span = (int(years[-1] - years[0] + 1)) if years else 0

    return {
        "ok": True,
        "entity": entity,
        "time": time,
        "n_entities": n_entities,
        "n_periods": n_periods,
        "n_obs": actual,
        "expected_cells": expected,
        "balanced": actual == expected and dup == 0,
        "missing_cells": max(0, expected - actual),
        "fill_rate": round(actual / expected, 4) if expected else None,
        "duplicated_pairs": dup,
        "obs_per_entity": counts,
        "time_span": span,
        "time_gaps": gaps,
        "entities_with_gaps": gap_entities,
        "years": years[:12],
    }


def run(df: pd.DataFrame, profile=None) -> dict:
    """整体体检报告。profile 提供面板识别结果（可选）。"""
    panel = getattr(profile, "panel", None)
    entity = getattr(panel, "entity_col", None) if panel else None
    time = getattr(panel, "time_col", None) if panel else None

    numeric = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    vars_ = variable_report(df, numeric, entity=entity)

    issues: list[dict] = []
    for v in vars_:
        if v.get("missing_rate") and v["missing_rate"] > 0:
            issues.append(
                {
                    "level": "warn" if v["missing_rate"] > 0.2 else "info",
                    "var": v["name"],
                    "text": f"缺失 {v['missing']} 条（{v['missing_rate']:.1%}）",
                }
            )
        if v.get("constant_within"):
            issues.append(
                {
                    "level": "warn",
                    "var": v["name"],
                    "text": "组内标准差为 0：个体固定效应会完全吸收它",
                }
            )
        elif v.get("within_share") is not None and v["within_share"] < 0.1:
            issues.append(
                {
                    "level": "info",
                    "var": v["name"],
                    "text": f"只有 {v['within_share']:.1%} 的变异来自组内，固定效应下信息量很薄",
                }
            )
        if v.get("outliers") and v.get("n") and v["outliers"] / max(v["n"], 1) > 0.05:
            issues.append(
                {
                    "level": "info",
                    "var": v["name"],
                    "text": f"{v['outliers']} 条观测落在 1%/99% 分位之外",
                }
            )

    return {
        "n_rows": int(len(df)),
        "n_cols": int(df.shape[1]),
        "variables": vars_,
        "panel": panel_report(df, entity, time) if entity and time else None,
        "issues": issues,
    }
