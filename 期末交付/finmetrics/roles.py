"""变量角色推荐：每一列都要能回答「它能干什么、凭什么」。

「这是个数值变量」对研究没有用。学生需要的是「它为什么适合做因变量、
核心解释变量、控制变量或合并键」，以及支撑这个判断的证据：
缺失率、变异、组内占比、唯一性、异常值比例。

原则：**所有推断都是候选，不替学生定稿。** 每条都带 `needs_confirmation=True`。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from finmetrics.eligibility import classify

ROLE_LABEL = {
    "y": "被解释变量候选",
    "x": "核心解释变量候选",
    "control": "控制变量候选",
    "entity": "个体标识",
    "time": "时间标识",
    "merge_key": "合并键",
    "dummy": "虚拟变量候选",
    "exclude": "排除",
}


def _evidence(df: pd.DataFrame, col: str, entity: str | None) -> dict:
    s = df[col]
    out = {"missing_rate": round(float(s.isna().mean()), 4), "n_unique": int(s.nunique(dropna=True))}
    if not pd.api.types.is_numeric_dtype(s):
        return out

    v = pd.to_numeric(s, errors="coerce").dropna()
    if len(v) < 3:
        return out
    out["sd"] = round(float(v.std()), 6)
    q1, q99 = v.quantile(0.01), v.quantile(0.99)
    out["outlier_share"] = round(float(((v < q1) | (v > q99)).mean()), 4)
    if entity and entity in df.columns and entity != col:
        g = df.assign(_v=pd.to_numeric(df[col], errors="coerce")).dropna(subset=["_v"]).groupby(entity)["_v"]
        if g.ngroups:
            within = float(g.std(ddof=0).mean())
            between = float(g.mean().std(ddof=0))
            total = np.sqrt(within**2 + between**2)
            out["within_share"] = round(float(within**2 / total**2), 4) if total else None
    return out


def _roles(kind: str, ev: dict) -> list[dict]:
    """按列类型 + 证据给候选角色，每个角色一句话说清为什么。"""
    miss = ev.get("missing_rate", 0)
    nu = ev.get("n_unique", 0)
    out: list[dict] = []

    def add(role: str, why: str, conf: str = "medium") -> None:
        out.append({"role": role, "label": ROLE_LABEL[role], "why": why, "confidence": conf})

    if kind == "constant":
        add("exclude", "整列取值相同，没有任何信息量", "high")
    elif kind == "url":
        add("exclude", "链接字段，不能作为变量", "high")
    elif kind == "text":
        add("exclude", "长文本，需先构造特征（长度、主题、情感）才能进模型", "high")
    elif kind == "id":
        add("merge_key", f"{nu} 个取值且近乎每行唯一，适合做连接键", "high")
        if 2 <= nu <= 0.35 * max(ev.get("_n_rows", 0), 1):
            add("entity", "取值数适合做个体标识", "medium")
    elif kind == "datetime":
        add("time", "时间字段，可做时间标识或时间固定效应", "high")
        add("merge_key", "可与另一张表按时间对齐", "medium")
    elif kind == "categorical":
        add("entity", "分类字段，取值有限，可作分组维度", "medium")
        add("dummy", f"{nu} 个类别，需编码为虚拟变量并选定基准组", "medium")
    elif kind == "numeric":
        if nu <= 2:
            add("dummy", f"只有 {nu} 个取值，系数解释为组间差异", "high")
        else:
            if nu > 5:
                add("y", f"{nu} 个不同取值、有连续变异，可作为被解释变量", "medium")
            add("x", "数值变量，有变异，可作为核心解释变量", "medium")
            add("control", "数值变量，可与其他解释变量一起控制", "low")
        if ev.get("within_share") == 0:
            out.append(
                {
                    "role": "exclude",
                    "label": "固定效应下不可识别",
                    "why": "组内标准差为 0，个体固定效应会把它整体吸收",
                    "confidence": "high",
                }
            )
    if miss > 0.3:
        out.append({"role": "exclude", "label": "缺失过多", "why": f"缺失率 {miss:.0%}，使用前需确认缺失机制", "confidence": "medium"})
    return out


def model_candidates(df: pd.DataFrame, profile=None) -> dict:
    """计量页要的变量方案：谁能当 Y、谁是普通解释变量、谁是时间变量、谁会被 FE 吸收。

    这是**唯一**一处做这个判断的地方。前端不再自己从列名和 dtype 猜，
    否则「year 出现在因变量候选里」这类问题会在每个页面各修一遍。
    """
    full = recommend(df, profile)
    kinds = {v["name"]: v["kind"] for v in full["variables"]}
    absorbed = [v["name"] for v in full["variables"] if v["evidence"].get("within_share") == 0]
    entity, time_col = full["suggested"]["entity"], full["suggested"]["time"]

    ys = [n for n in full["y_candidates"] if kinds[n] != "datetime"]
    suggested_y = getattr(profile, "suggested_y", None)
    if suggested_y not in ys:
        suggested_y = ys[0] if ys else ""

    return {
        "y": ys,
        "x_numeric": [n for n in full["x_candidates"] if kinds[n] == "numeric"],
        # 时间字段单独一组：它进右边是「线性趋势」，跟时间固定效应不是一回事
        "x_time": [v["name"] for v in full["variables"] if v["kind"] == "datetime"],
        "absorbed": absorbed,
        "entity": entity,
        "time": time_col,
        "recommended": {
            "model": "panel_fe" if entity else "ols",
            "y": suggested_y,
            "x": [n for n in (full["suggested"]["x"] or []) if n not in absorbed][:1],
            # 面板数据默认就该聚类到个体：常规标准误在面板里几乎总是偏小
            "se": "cluster" if entity else "robust",
            "cluster": entity,
        },
    }


def recommend(df: pd.DataFrame, profile=None) -> dict:
    """逐列给出候选角色与证据，并汇总成一份可直接确认的方案。"""
    panel = getattr(profile, "panel", None)
    entity = getattr(panel, "entity_col", None) if panel else None
    time_col = getattr(panel, "time_col", None) if panel else None

    variables = []
    for col in df.columns:
        info = classify(df, col)
        ev = _evidence(df, col, entity)
        ev["_n_rows"] = len(df)
        variables.append(
            {
                "name": col,
                "kind": info.kind,
                "dtype": info.dtype,
                "evidence": {k: v for k, v in ev.items() if not k.startswith("_")},
                "roles": _roles(info.kind, ev),
                "needs_confirmation": True,
            }
        )

    def pick(role: str, limit: int = 6) -> list[str]:
        return [v["name"] for v in variables if any(r["role"] == role for r in v["roles"])][:limit]

    y = getattr(profile, "suggested_y", None) or (pick("y") or [""])[0]
    # 个体键与时间键不能当解释变量：一个会被固定效应吸收，一个会把模型变成线性趋势
    skip = {y, entity, time_col}
    return {
        "variables": variables,
        "y_candidates": pick("y"),
        "x_candidates": pick("x"),
        "control_candidates": pick("control"),
        "entity_candidates": pick("entity"),
        "time_candidates": pick("time"),
        "merge_keys": pick("merge_key"),
        "excluded": [v["name"] for v in variables if [r["role"] for r in v["roles"]] == ["exclude"]],
        "suggested": {
            "y": y,
            "x": [c for c in (getattr(profile, "suggested_x", None) or pick("x")) if c not in skip][:1],
            "entity": entity,
            "time": time_col,
        },
    }
