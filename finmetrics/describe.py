"""描述统计：单变量概况、分组比较、分布形状。

老师测评里「双样本 / 多样本 / 对照形式的描述性统计」要的不是再算一遍均值，
而是「这两组到底像不像」——所以每张分组表都配一个检验：
两组用 Welch t，三组以上用单因素方差分析。

图不引前端库：直方图和箱线图都是几十行 SVG，为两张图加一个图表依赖不值。
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats as st

MAX_VARS = 12
MAX_GROUPS = 4


def _numeric(df: pd.DataFrame, name: str) -> pd.Series:
    return pd.to_numeric(df[name], errors="coerce")


def profile(df: pd.DataFrame, variables: list[str]) -> list[dict]:
    """单变量概况。分位数和偏度是给「异常值」用的，不只为了好看。"""
    rows: list[dict] = []
    for v in variables[:MAX_VARS]:
        if v not in df.columns:
            continue
        s = _numeric(df, v).dropna()
        if s.empty:
            continue
        q1, q3 = float(s.quantile(0.25)), float(s.quantile(0.75))
        iqr = q3 - q1
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        rows.append(
            {
                "name": v,
                "n": int(s.size),
                "missing": int(len(df) - s.size),
                "mean": round(float(s.mean()), 4),
                "sd": round(float(s.std(ddof=1)), 4) if s.size > 1 else None,
                "min": round(float(s.min()), 4),
                "p25": round(q1, 4),
                "p50": round(float(s.median()), 4),
                "p75": round(q3, 4),
                "p95": round(float(s.quantile(0.95)), 6),
                "p99": round(float(s.quantile(0.99)), 6),
                "max": round(float(s.max()), 4),
                "skew": round(float(s.skew()), 3) if s.size > 2 else None,
                "outliers": int(((s < lo) | (s > hi)).sum()),
                "range_text": f"{float(s.min()):.3g} ~ {float(s.max()):.3g}",
            }
        )
    return rows


def _levels(s: pd.Series, mode: str) -> list[tuple[str, pd.Series]]:
    """把分组变量切成 2~4 组。数值按分位切，分类按取值取样本量最大的几组。"""
    if pd.api.types.is_numeric_dtype(s) and s.nunique() > 2:
        if mode == "tertile":
            q = s.quantile([1 / 3, 2 / 3]).tolist()
            return [
                (f"低（≤{q[0]:.2f}）", s <= q[0]),
                ("中", (s > q[0]) & (s <= q[1])),
                (f"高（>{q[1]:.2f}）", s > q[1]),
            ]
        med = float(s.median())
        return [(f"低（≤{med:.2f}）", s <= med), (f"高（>{med:.2f}）", s > med)]
    counts = s.value_counts()
    counts = counts[counts >= max(3, int(0.02 * len(s)))].head(MAX_GROUPS)
    return [(str(v), s == v) for v in counts.index]


def compare(df: pd.DataFrame, variables: list[str], group: str, mode: str = "median") -> dict:
    """分组比较：每组均值 + 组间检验。

    两组用 Welch t（不假设等方差），三组以上用单因素方差分析。
    结论只写「组间差异是否显著」，不写「哪组更好」。
    """
    if group not in df.columns:
        return {"group": group, "levels": [], "rows": [], "test": ""}
    s = df[group]
    levels = _levels(s, mode)
    if len(levels) < 2:
        return {"group": group, "levels": [], "rows": [], "test": "分组变量取值不足两类"}

    rows: list[dict] = []
    for v in variables[:MAX_VARS]:
        if v not in df.columns or v == group:
            continue
        cells, samples = [], []
        for label, mask in levels:
            x = _numeric(df.loc[mask.fillna(False)], v).dropna()
            samples.append(x)
            cells.append({"label": label, "n": int(x.size), "mean": round(float(x.mean()), 4) if x.size else None})
        if any(len(x) < 3 for x in samples):
            continue
        try:
            if len(samples) == 2:
                p = float(st.ttest_ind(samples[0], samples[1], equal_var=False).pvalue)
                kind = "Welch t 检验"
            else:
                p = float(st.f_oneway(*samples).pvalue)
                kind = "单因素方差分析"
        except Exception:
            continue
        rows.append(
            {
                "name": v,
                "cells": cells,
                "diff": round(cells[0]["mean"] - cells[-1]["mean"], 4),
                "p": round(p, 4),
                "stars": "***" if p < 0.01 else "**" if p < 0.05 else "*" if p < 0.1 else "",
            }
        )
    return {
        "group": group,
        "levels": [lbl for lbl, _ in levels],
        "rows": rows,
        "test": "Welch t 检验" if len(levels) == 2 else "单因素方差分析",
    }


def hist(df: pd.DataFrame, name: str, bins: int = 20) -> dict:
    """直方图数据。前端只负责画，不再自己算分箱。"""
    if name not in df.columns:
        return {"name": name, "bins": [], "counts": []}
    s = _numeric(df, name).dropna()
    if s.empty:
        return {"name": name, "bins": [], "counts": []}
    counts, edges = np.histogram(s.to_numpy(), bins=bins)
    return {
        "name": name,
        "edges": [round(float(e), 4) for e in edges],
        "counts": [int(c) for c in counts],
        "mean": round(float(s.mean()), 4),
        "median": round(float(s.median()), 4),
    }


def box(df: pd.DataFrame, variables: list[str]) -> list[dict]:
    """箱线图数据：五数概括 + 须线范围 + 异常值个数。

    须线按 1.5 IQR 画，超出部分单独计数——这就是「异常值定位」的口径。
    """
    out: list[dict] = []
    for v in variables[:MAX_VARS]:
        if v not in df.columns:
            continue
        s = _numeric(df, v).dropna()
        if s.size < 3:
            continue
        q1, med, q3 = (float(s.quantile(q)) for q in (0.25, 0.5, 0.75))
        iqr = q3 - q1
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        inside = s[(s >= lo) & (s <= hi)]
        out.append(
            {
                "name": v,
                "min": round(float(inside.min()), 4) if not inside.empty else round(float(s.min()), 4),
                "q1": round(q1, 4),
                "med": round(med, 4),
                "q3": round(q3, 4),
                "max": round(float(inside.max()), 4) if not inside.empty else round(float(s.max()), 4),
                "raw_min": round(float(s.min()), 4),
                "raw_max": round(float(s.max()), 4),
                "outliers": int(((s < lo) | (s > hi)).sum()),
                "n": int(s.size),
            }
        )
    return out


def run(df: pd.DataFrame, variables: list[str], group: str | None = None, mode: str = "median") -> dict:
    variables = [v for v in variables if v in df.columns]
    hists = {v: hist(df, v) for v in variables[:MAX_VARS]}
    body = {
        "overall": profile(df, variables),
        "box": box(df, variables),
        # 每个变量的直方图都算好：前端点箱线图切换时不用再往返一次
        "hists": hists,
        "hist": hists.get(variables[0], {}) if variables else {},
        "compare": None,
    }
    if group:
        body["compare"] = compare(df, variables, group, mode)
    return body
