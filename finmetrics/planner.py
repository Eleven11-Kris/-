"""模型推荐。

不是关键词匹配，而是按数据结构、变量类型、识别条件来判断，
并且把"为什么不推荐"和"需要你确认什么"一起给出来。
"""

from __future__ import annotations

import pandas as pd

from .schema import AnalysisPlan, DatasetProfile, PanelGuess

_TOOL_META = {
    "panel_fe": ("面板固定效应（FE）", "吸收不随时间变化的个体特征，允许个体效应与解释变量相关"),
    "panel_pooled": ("面板混合回归（Pooled OLS）", "基准对照，不控制个体异质性"),
    "panel_re": ("面板随机效应（RE）", "把个体效应当随机成分，前提是个体效应与解释变量不相关"),
    "ols": ("OLS 多元回归", "横截面数据的条件均值模型"),
}


def recommend(
    df: pd.DataFrame,
    y: str,
    x: list[str],
    panel: PanelGuess | None = None,
    profile: DatasetProfile | None = None,
) -> AnalysisPlan:
    plan = AnalysisPlan()
    n = len(df)
    y_is_binary = _is_binary(df[y]) if y in df.columns else False
    has_time_only = bool(panel is None and _looks_time_series(df, profile))

    if panel is not None:
        fe_opts = {"model": "panel_fe", "entity": panel.entity_col, "time": panel.time_col,
                   "entity_effects": True, "time_effects": False, "se": "cluster", "cluster": panel.entity_col}
        plan.recommended.append(
            {
                "spec": fe_opts,
                "label": _TOOL_META["panel_fe"][0],
                "why": f"检测到面板结构（{panel.n_entities} 个个体 × {panel.n_periods} 个时期）。"
                "金融面板里公司特征几乎必然与解释变量相关，FE 是默认起点。",
                "check_first": "先用 Hausman 比较 FE 与 RE；如果个体效应不显著，Pooled 也可以。",
            }
        )
        plan.alternatives.append(
            {
                "spec": {"model": "panel_re", "entity": panel.entity_col, "time": panel.time_col, "se": "cluster", "cluster": panel.entity_col},
                "label": _TOOL_META["panel_re"][0],
                "why": "如果你的核心变量不随时间变化（行业、注册地、股权性质），FE 会把它吸收掉，此时才需要 RE。",
                "check_first": "RE 要求个体效应与解释变量不相关，务必看 Hausman 结果。",
            }
        )
        plan.alternatives.append(
            {
                "spec": {"model": "panel_pooled", "entity": panel.entity_col, "time": panel.time_col, "se": "cluster", "cluster": panel.entity_col},
                "label": _TOOL_META["panel_pooled"][0],
                "why": "作为对照基准，用来展示忽略个体异质性会带来多大偏误。",
                "check_first": "不要作为最终结论。",
            }
        )
        if not panel.time_is_regular:
            plan.cautions.append("时间间隔不均匀，说明数据可能是事件驱动或频率混杂的，做时序模型前要先对齐频率。")
        if not panel.balanced:
            plan.cautions.append(
                f"面板不平衡（覆盖率 {panel.obs_ratio:.1%}），要确认缺失是随机缺失还是退出导致的样本选择。"
            )
        if panel.n_periods < 5:
            plan.cautions.append(
                f"时期数只有 {panel.n_periods}，动态面板或组内自相关的处理会很不可靠；标准误建议聚类到个体。"
            )
        plan.questions_for_user.append("你的核心解释变量是否随时间变化？如果不变，FE 会把它吸收掉。")
        plan.questions_for_user.append("有没有随时间变化、又同时影响 y 和 x 的因素（政策、行情）？这才是 FE 解决不了的。")
    else:
        se = "robust" if _likely_heteroskedastic(df, y, x) else "nonrobust"
        plan.recommended.append(
            {
                "spec": {"model": "ols", "y": y, "x": x, "se": se},
                "label": _TOOL_META["ols"][0],
                "why": "没有检测到面板结构，按横截面处理。"
                + ("残差方差异质性迹象明显，建议直接用稳健标准误。" if se == "robust" else ""),
                "check_first": "先确认解释变量与误差项不相关，否则系数不能解释为因果效应。",
            }
        )
        if has_time_only:
            plan.alternatives.append(
                {
                    "spec": {"model": "ols", "y": y, "x": x, "se": "cluster", "cluster": "date"},
                    "label": "OLS + 时间聚类标准误",
                    "why": "数据有时间维度，残差很可能自相关，普通标准误会严重低估。",
                    "check_first": "聚类数太少（<30）时聚类标准误本身也不可靠。",
                }
            )
        plan.cautions.append("横截面回归只能说明条件相关，不能自动推出因果。")
        plan.questions_for_user.append("这些解释变量里，有没有可能被 y 反向影响的？")
        plan.questions_for_user.append("样本是怎么选出来的？有没有只保留了某些公司/年份？")

    if y_is_binary:
        plan.cautions.append("因变量是 0/1 变量，线性概率模型的预测值会越界，应考虑 Logit/Probit（当前版本尚未内置）。")
    if n < 100:
        plan.cautions.append(f"样本量只有 {n}，系数估计会很不稳定，谨慎解读显著性。")

    missing_cols = [c for c in [y] + x if c in df.columns and df[c].isna().any()]
    if missing_cols:
        plan.cautions.append(f"{missing_cols} 存在缺失值，整行剔除前先确认缺失机制。")

    plan.reasons.append("推荐顺序遵循：先控制最可能的遗漏变量，再检查识别假设，最后才比较拟合优度。")
    return plan


def _is_binary(s: pd.Series) -> bool:
    vals = s.dropna().unique()
    return len(vals) == 2 and set(pd.unique(vals)).issubset({0, 1, 0.0, 1.0, True, False})


def _likely_heteroskedastic(df: pd.DataFrame, y: str, x: list[str]) -> bool:
    try:
        cols = [y] + [c for c in x if c in df.columns]
        sub = df[cols].dropna()
        if len(sub) < 20:
            return False
        groups = pd.qcut(sub[x[0]].rank(method="first"), 4, labels=False, duplicates="drop")
        var_by_group = sub.groupby(groups)[y].var()
        if var_by_group.isna().any() or var_by_group.mean() == 0:
            return False
        return bool(var_by_group.max() / var_by_group.mean() > 3)
    except Exception:
        return False


def _looks_time_series(df: pd.DataFrame, profile: DatasetProfile | None) -> bool:
    if profile is None:
        return False
    for col in profile.columns:
        if col.is_datetime:
            return True
    return False
