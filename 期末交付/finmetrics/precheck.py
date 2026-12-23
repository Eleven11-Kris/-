"""模型运行前预检查器。

目的不是"多弹几个提示"，而是把**结构性错误**挡在估计之前，
把**有代价的选择**在估计之前讲清楚。

三档严重度：
  error  不能估计（会算错，或必然失败）
  warn   能估计但结论有陷阱，必须先解释清楚
  info   值得知道的事实（样本损失、变量变异来源）

所有判断都基于数据本身的计算，不看变量名猜。
"""

from __future__ import annotations

from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from finmetrics.dataio import looks_numeric_text
from finmetrics.schema import ModelSpec

Severity = Literal["error", "warn", "info"]


class PrecheckItem(BaseModel):
    key: str
    label: str
    severity: Severity
    plain: str = ""      # 一句话结论：学生先看这句
    message: str = ""    # 为什么：技术解释
    fix: str = ""        # 备选处理方式（可以有几条）
    action: str = ""     # 唯一的主操作：只做这一件
    autofix: dict | None = None   # 能自动执行的修正：{"type": "drop_x", "vars": [...]}
    evidence: dict = Field(default_factory=dict)


def _within_between(df: pd.DataFrame, col: str, entity: str) -> tuple[float, float]:
    """组内标准差与组间标准差。前者为 0 说明变量被个体固定效应完全吸收。"""
    s = pd.to_numeric(df[col], errors="coerce")
    grp = df.assign(_v=s).groupby(entity, dropna=True)["_v"]
    within = float(grp.std(ddof=0).mean()) if grp.ngroups else float("nan")
    between = float(s.groupby(df[entity]).mean().std(ddof=0)) if grp.ngroups else float("nan")
    return within, between





def run(df: pd.DataFrame, spec: ModelSpec, *, profile=None) -> list[PrecheckItem]:
    items: list[PrecheckItem] = []
    is_panel = spec.model in {"panel_fe", "panel_re", "panel_pooled"}
    cols = [spec.y, *spec.x]

    # ---- 1 变量角色冲突
    dup = [c for c in spec.x if c in spec.x[: spec.x.index(c)]]
    if spec.y in spec.x:
        items.append(
            PrecheckItem(
                key="role_conflict",
                label="变量角色冲突",
                plain="被解释变量和解释变量不能是同一个。",
                severity="error",
                message=f"「{spec.y}」同时被当作被解释变量和解释变量，回归没有意义。",
                fix="从解释变量里去掉它。",
            )
        )
    if dup:
        items.append(
            PrecheckItem(
                key="duplicate_x",
                label="解释变量重复",
                plain="同一个变量被选了两遍。",
                severity="error",
                message=f"这些变量被重复选入：{sorted(set(dup))}。",
                fix="去掉重复项。",
            )
        )

    # ---- 2 列是否存在 / 是否数值
    absent = [c for c in cols if c not in df.columns]
    if absent:
        items.append(
            PrecheckItem(
                key="missing_column",
                label="列不存在",
                plain="选中的变量在这份数据里不存在。",
                severity="error",
                message=f"数据里没有这些列：{absent}。",
                fix="重新选择变量。",
            )
        )
        return items  # 后面都依赖列存在，直接返回

    nonnum = [c for c in cols if not pd.api.types.is_numeric_dtype(df[c])]
    dirty = [c for c in nonnum if looks_numeric_text(df[c])]
    categorical = [c for c in nonnum if c not in dirty]
    if dirty:
        items.append(
            PrecheckItem(
                key="dirty_numeric",
                label="数值列混入了符号",
                plain="这几列本来是数值，但百分号、千分位或「—」让它变成了文字。",
                severity="error",
                message=(
                    f"这些列看起来是数值，但含 %、千分位逗号或「—」等占位符：{dirty}。"
                    "直接进模型会被当成文字列。"
                ),
                fix="先清洗成数值：去掉 %、千分位逗号和占位符；数据页「构造指标 → 清洗为数值」可以一次完成。",
                action="先清洗这几列",
            )
        )
    if categorical:
        y_cat = [c for c in categorical if c == spec.y]
        x_cat = [c for c in categorical if c != spec.y]
        parts = []
        if y_cat:
            parts.append(f"被解释变量 {y_cat} 是分类变量；线性回归需要数值因变量")
        if x_cat:
            parts.append(f"解释变量 {x_cat} 是分类变量")
        fix_parts = []
        if y_cat:
            fix_parts.append("分类结果改用分组比较；二分类可用 Logit/Probit（本工具暂不支持）")
        if x_cat:
            fix_parts.append("先做哑变量（数据页「构造指标 → 分类转哑变量」），或改用分组回归")
        items.append(
            PrecheckItem(
                key="not_numeric",
                label="非数值变量",
                plain="这几列是文字，不能直接进回归。",
                severity="error",
                message="；".join(parts) + "。",
                fix="；".join(fix_parts) + "。",
            )
        )

    # ---- 2.5 因变量类型 / 面板结构
    if spec.y in df.columns and pd.api.types.is_numeric_dtype(df[spec.y]):
        vals = set(pd.to_numeric(df[spec.y], errors="coerce").dropna().unique())
        if len(vals) == 2 and vals <= {0.0, 1.0}:
            items.append(
                PrecheckItem(
                    key="binary_y",
                    label="二值因变量",
                    plain="被解释变量只有 0/1，线性回归是线性概率模型（LPM）。",
                    severity="warn",
                    message=(
                        "LPM 可以估计，但预测值可能超出 [0,1]，异方差也必然存在；"
                        "系数应读作「概率的百分点变化」，不是连续变量的边际效应。本工具暂不支持 Logit/Probit。"
                    ),
                    fix="用稳健或聚类标准误；在文中说明这是线性概率模型，不要把系数当连续效应。",
                )
            )

    if spec.model == "ols" and profile is not None and getattr(profile, "panel", None):
        p = profile.panel
        items.append(
            PrecheckItem(
                key="panel_ignored",
                label="面板结构未使用",
                plain="这份数据有面板结构，但当前模型把它们当成互相独立的横截面。",
                severity="warn",
                message=(
                    f"数据是 {p.n_entities} 个个体 × {p.n_periods} 期的面板；"
                    "OLS 把同一家公司的多年观测当成独立样本，个体效应会落进误差项，"
                    "系数和标准误都可能失真。"
                ),
                fix="改用固定效应（FE）；若坚持 OLS，需要说明个体异质性为什么不重要，并用聚类标准误。",
            )
        )

    # ---- 3 固定效应吸收
    if spec.model == "panel_fe" and spec.entity and spec.entity in df.columns:
        absorbed = []
        for c in spec.x:
            if c not in df.columns or not pd.api.types.is_numeric_dtype(df[c]):
                continue
            within, between = _within_between(df, c, spec.entity)
            if np.isfinite(within) and within == 0 and np.isfinite(between) and between > 0:
                absorbed.append({"var": c, "within_sd": 0.0, "between_sd": round(between, 6)})
        if absorbed:
            names = "、".join(a["var"] for a in absorbed)
            items.append(
                PrecheckItem(
                    key="absorbed",
                    label="固定效应吸收",
                plain="这个变量在同一家企业内部不随时间变化，固定效应会把它整体吸收。",
                    severity="warn",
                    message=(
                        f"{names} 在同一个 {spec.entity} 内部完全不随时间变化，"
                        "个体固定效应会把它整体吸收，无法单独估计出系数。"
                    ),
                    fix="要么改用随机效应 / 混合 OLS 并说明代价，要么把它换成时变度量（如取对数后的增长率）。",
                    action=f"取消勾选 {names}",
                    autofix={"type": "drop_x", "vars": [a["var"] for a in absorbed]},
                    evidence={"absorbed": absorbed},
                )
            )

    # ---- 4 面板索引列 / 时间变量冲突
    # 面板估计会先 set_index([entity, time])：索引列不再出现在自变量表里，
    # 把它放进 x 必然在估计阶段抛 KeyError，所以这里必须阻断，不能只给趋势提示。
    if is_panel and spec.time and spec.time in spec.x:
        items.append(
            PrecheckItem(
                key="time_conflict",
                label="时间变量进了模型",
                plain="年份是面板索引列，估计时会被移出数据表，不能当解释变量。",
                severity="error",
                message=(
                    f"「{spec.time}」同时是面板的时间索引列。估计前数据会按「{spec.entity or '个体'} + {spec.time}」"
                    "设成索引，索引列不在自变量表里，继续跑会直接报错。"
                ),
                fix="把年份从解释变量里去掉；要控制共同时间冲击，请打开时间固定效应，而不是把年份放进 x。",
                action=f"把「{spec.time}」从解释变量里去掉",
                autofix={"type": "drop_x", "vars": [spec.time]},
            )
        )
    elif spec.time and spec.time in spec.x:
        items.append(
            PrecheckItem(
                key="time_trend",
                label="时间是线性趋势",
                plain="把年份当解释变量，等于假设结果每年按固定幅度变化。",
                severity="warn",
                message=(
                    f"把「{spec.time}」放进解释变量，含义是「每过一年平均变化多少」，"
                    "它吸收的是所有随时间单调变化的因素，不只是你关心的那个。"
                ),
                fix="如果只想控制共同时间冲击，应使用时间固定效应而不是线性趋势。",
            )
        )
    if is_panel and spec.entity and spec.entity in spec.x:
        items.append(
            PrecheckItem(
                key="entity_conflict",
                label="个体标识进了模型",
                plain="企业代码是面板索引列，不是解释变量。",
                severity="error",
                message=(
                    f"「{spec.entity}」是面板的个体索引列，估计时会从自变量表里移除，"
                    "继续跑会直接报错。个体差异请交给固定效应处理。"
                ),
                fix="把个体标识从解释变量里去掉。",
                action=f"把「{spec.entity}」从解释变量里去掉",
                autofix={"type": "drop_x", "vars": [spec.entity]},
            )
        )

    # ---- 5 标准误选择
    if is_panel and spec.se == "nonrobust":
        items.append(
            PrecheckItem(
                key="se_choice",
                label="标准误选择",
                plain="面板数据用常规标准误，显著性会被高估。",
                severity="warn",
                message=(
                    "面板数据用常规标准误，隐含假设「同一个体的误差互不相关」，"
                    "这在企业面板里通常不成立，标准误会偏小、t 值偏大。"
                ),
                fix="建议改用聚类标准误，并按误差相关的最小层级聚类（通常是企业）。",
                action="改用聚类标准误",
                autofix={"type": "set_se", "se": "cluster", "cluster": spec.entity},
            )
        )
    if spec.se == "cluster":
        if not spec.cluster:
            items.append(
                PrecheckItem(
                    key="cluster_missing",
                    label="聚类变量缺失",
                plain="选了聚类标准误，但没说按什么聚类。",
                    severity="error",
                    message="选择了聚类标准误但没有指定聚类变量。",
                    fix="指定聚类层级（通常是个体标识）。",
                )
            )
        elif spec.cluster in df.columns:
            k = int(df[spec.cluster].nunique())
            if k < 30:
                items.append(
                    PrecheckItem(
                        key="few_clusters",
                        label="聚类数偏少",
                plain="聚类数太少，聚类标准误本身也不可靠。",
                        severity="warn",
                        message=f"按「{spec.cluster}」聚类只有 {k} 个簇，聚类标准误在小簇数下会偏小。",
                        fix="考虑 wild cluster bootstrap，或改用更高层级聚类并在文中说明。",
                        evidence={"clusters": k},
                    )
                )

    # ---- 6 样本损失
    if spec.drop_na:
        used = [spec.y] + list(spec.x)
        n0 = len(df)
        n1 = len(df[used].dropna()) if all(c in df.columns for c in used) else 0
        loss = n0 - n1
        if n0 and loss > 0:
            share = loss / n0
            items.append(
                PrecheckItem(
                    key="sample_loss",
                    label="样本损失",
                plain="有观测因为缺值被整行剔除。",
                    severity="warn" if share > 0.2 else "info",
                    message=f"整行剔除后，{n0} 条观测中有 {loss} 条（{share:.1%}）进不了模型。",
                    fix="先看缺失集中在哪些变量、是否与因变量相关——非随机缺失会让估计有偏，而不只是损失效率。",
                    evidence={"rows": n0, "usable": n1, "dropped": loss, "share": round(share, 4)},
                )
            )
        if n1 and n1 < 30:
            items.append(
                PrecheckItem(
                    key="small_sample",
                    label="有效样本过小",
                plain="有效样本太少，系数和显著性都不稳定。",
                    severity="warn",
                    message=f"有效样本只有 {n1} 条，系数与标准误都很不稳定。",
                    fix="优先补数据，而不是换模型。",
                )
            )

    # ---- 7 变量变异
    for c in spec.x:
        if c not in df.columns or not pd.api.types.is_numeric_dtype(df[c]):
            continue
        s = pd.to_numeric(df[c], errors="coerce")
        nu = int(s.nunique())
        if nu <= 3:
            items.append(
                PrecheckItem(
                    key="low_variation",
                    label="取值过少",
                plain="这个变量只有几个取值，当连续变量用要小心。",
                    severity="info",
                    message=f"「{c}」只有 {nu} 个不同取值，当成连续变量回归等于假设它线性可分。",
                    fix="如果是类别变量，考虑改成虚拟变量；如果是二值变量，系数解释为组间差异。",
                )
            )
    return items


def summary(items: list[PrecheckItem]) -> dict:
    by = {"error": 0, "warn": 0, "info": 0}
    for it in items:
        by[it.severity] += 1
    return {
        "total": len(items),
        **by,
        "blocked": by["error"] > 0,
        "headline": (
            f"{by['error']} 项必须修正后才能估计"
            if by["error"]
            else f"{by['warn']} 项需要注意，{by['info']} 项供参考"
            if by["warn"]
            else "未发现结构性问题"
        ),
    }


# 失败诊断：把底层异常翻译成「发生了什么 → 为什么 → 怎么修」。
# 只覆盖真正会见到的几类，不做通用 NLP；匹配不到就退回原始报错。
_FAILURES = (
    (
        ("absorb", "absorbed", "被吸收", "AbsorbingEffectError"),
        "有变量在个体内部完全不随时间变化，被固定效应整体吸收",
        "固定效应只利用组内变异；组内没有变化的变量，系数在数学上无法识别",
        ("把该变量从解释变量里移除", "改用 Pooled OLS，但要说明忽略了个体异质性", "换成一个随时间变化的代理变量"),
    ),
    (
        ("singular", "Singular", "collinear", "LinAlgError", "not positive definite"),
        "解释变量之间存在完全共线，矩阵不可逆",
        "某个变量能被其他变量线性表出，系数没有唯一解",
        ("检查是否有重复列或同一变量的不同单位版本", "去掉其中一个", "把高度相关的变量合并成一个指标"),
    ),
    (
        ("missing", "NaN", "inf", "样本", "empty"),
        "进入模型的有效样本不足或含缺失/无穷值",
        "估计需要完整的 (y, x) 观测；缺失或极端值会让估计失败或不可靠",
        ("检查缺失率最高的变量", "确认缺失是否随机", "必要时先剔除极端值并记录筛选规则"),
    ),
    (
        ("KeyError", "not found", "不存在", "columns"),
        "设定里引用的某个列在数据中不存在",
        "变量名与数据列名不一致（常见于改名或重新上传）",
        ("刷新数据集列表，确认当前数据是刚才那份", "重新选择变量", "检查列名是否含空格或全角字符"),
    ),
)


def diagnose(error_text: str) -> dict:
    """把一次失败的报错，整理成学生能照着做的修复路径。"""
    text = error_text or ""
    for needles, what, why, fixes in _FAILURES:
        if any(n.lower() in text.lower() for n in needles):
            return {"what": what, "why": why, "fixes": list(fixes), "raw": text[-400:]}
    return {
        "what": "估计没有完成",
        "why": "报错不在已知类型里，需要看原始信息定位",
        "fixes": ["先确认数据结构与变量角色", "缩小到一个解释变量再试", "把下面的原始报错发给我"],
        "raw": text[-400:],
    }
