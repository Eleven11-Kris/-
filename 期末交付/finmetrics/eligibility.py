"""模型适用性约束：先判断数据能做什么，再让用户选模型。

问题背景：下拉菜单里永远列着 OLS / Pooled / FE / RE，
但数据结构并不总是支持它们。一份政策文本库（21021 行、14 列、只有 1 个数值变量）
在旧版本里仍然可以选「面板固定效应」，个体和时间都指向常量列「网站」——
这不是用户体验问题，是会让整个分析失去意义的结构性错误。

本模块的职责：
  1 判断数据结构（面板 / 横截面 / 时间序列 / 文本 / 无法判定）
  2 给出候选的因变量、解释变量、个体标识、时间标识（并说明为什么）
  3 逐个模型给出「能不能用 + 为什么」
  4 生成数据理解建议（缺什么、要先做什么）

原则：**推断出来的经济含义一律标记为"待确认"，不当成事实。**
"""

from __future__ import annotations

from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

Structure = Literal["panel", "cross_section", "time_series", "text", "unknown"]

MODEL_LABEL = {
    "ols": "OLS 多元回归",
    "panel_pooled": "面板混合回归（Pooled）",
    "panel_fe": "面板固定效应（FE）",
    "panel_re": "面板随机效应（RE）",
}


class Candidate(BaseModel):
    name: str
    n_unique: int
    missing_rate: float
    reason: str
    strength: Literal["strong", "weak"] = "strong"


class ModelOption(BaseModel):
    model: str
    label: str
    allowed: bool
    # 四档状态：能跑 ≠ 推荐。avoid 表示当前数据下不应使用。
    status: Literal["recommended", "runnable", "assumption", "avoid"] = "runnable"
    reason: str
    notes: list[str] = Field(default_factory=list)


# 同一结构下不同模型的定位。value = (status, 一句话理由)
_STATUS: dict[tuple[str, str], tuple[str, str]] = {
    ("panel", "panel_fe"): ("recommended", "利用企业内部随时间的变化，自动吸收不随时间变的个体特征"),
    ("panel", "panel_re"): ("assumption", "更有效，但要求个体效应与解释变量不相关，需先做 Mundlak/Hausman"),
    ("panel", "panel_pooled"): ("assumption", "忽略个体异质性，只适合做对照，不宜作为基准"),
    ("panel", "ols"): ("assumption", "不利用面板结构，标准误不可靠"),
    ("cross_section", "ols"): ("recommended", "横截面只能做水平回归，需在文中说明控制了哪些可观测差异"),
    ("time_series", "ols"): ("assumption", "时间序列先查自相关，标准误要用 HAC"),
}


class VarInfo(BaseModel):
    name: str
    dtype: str
    kind: Literal["numeric", "categorical", "text", "datetime", "id", "url", "constant", "other"]
    n_unique: int
    missing_rate: float
    sample: str = ""
    role_hint: str = ""
    needs_confirmation: bool = True


class Eligibility(BaseModel):
    structure: Structure
    structure_reason: str
    n_rows: int
    n_cols: int
    numeric_count: int
    y_candidates: list[Candidate] = Field(default_factory=list)
    x_candidates: list[Candidate] = Field(default_factory=list)
    entity_candidates: list[Candidate] = Field(default_factory=list)
    time_candidates: list[Candidate] = Field(default_factory=list)
    models: list[ModelOption] = Field(default_factory=list)
    variables: list[VarInfo] = Field(default_factory=list)
    advice: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- 列类型判定

_URL = ("http://", "https://", "www.")


def _is_url(s: pd.Series) -> bool:
    v = s.dropna().astype(str)
    if v.empty:
        return False
    return v.str.startswith(_URL).mean() > 0.6


def _date_parse_rate(s: pd.Series) -> float:
    v = s.dropna().astype(str)
    if v.empty:
        return 0.0
    sample = v.head(500)
    parsed = pd.to_datetime(sample, errors="coerce", format="mixed")
    return float(parsed.notna().mean())


def _looks_like_year(s: pd.Series) -> bool:
    if not pd.api.types.is_numeric_dtype(s):
        return False
    v = pd.to_numeric(s, errors="coerce").dropna()
    if v.empty:
        return False
    return bool(v.between(1900, 2100).mean() > 0.9 and v.nunique() >= 3)


def classify(df: pd.DataFrame, name: str) -> VarInfo:
    s = df[name]
    n = len(df)
    nu = int(s.nunique(dropna=True))
    miss = round(float(s.isna().mean()), 4)
    sample = str(s.dropna().iloc[0])[:40] if s.notna().any() else ""

    if nu <= 1:
        return VarInfo(name=name, dtype=str(s.dtype), kind="constant", n_unique=nu, missing_rate=miss, sample=sample, role_hint="整列取值相同，没有任何信息量")
    if _is_url(s):
        return VarInfo(name=name, dtype=str(s.dtype), kind="url", n_unique=nu, missing_rate=miss, sample=sample, role_hint="链接字段，不能作为变量")
    if pd.api.types.is_datetime64_any_dtype(s):
        return VarInfo(name=name, dtype=str(s.dtype), kind="datetime", n_unique=nu, missing_rate=miss, sample=sample, role_hint="时间变量")
    if not pd.api.types.is_numeric_dtype(s):
        rate = _date_parse_rate(s)
        if rate > 0.8 and nu > 3:
            return VarInfo(name=name, dtype=str(s.dtype), kind="datetime", n_unique=nu, missing_rate=miss, sample=sample, role_hint="看起来是日期（字符串格式），可解析为时间变量")
        lens = s.dropna().astype(str).str.len()
        if lens.mean() > 60:
            return VarInfo(name=name, dtype=str(s.dtype), kind="text", n_unique=nu, missing_rate=miss, sample=sample, role_hint="长文本，需先构造特征（长度、主题、情感）才能进入模型")
        if nu >= 0.95 * n:
            return VarInfo(name=name, dtype=str(s.dtype), kind="id", n_unique=nu, missing_rate=miss, sample=sample, role_hint="每行唯一，像唯一标识，不能当解释变量")
        return VarInfo(name=name, dtype=str(s.dtype), kind="categorical", n_unique=nu, missing_rate=miss, sample=sample, role_hint="分类变量，需编码为虚拟变量")
    if _looks_like_year(s):
        return VarInfo(name=name, dtype=str(s.dtype), kind="datetime", n_unique=nu, missing_rate=miss, sample=sample, role_hint="年份，可作为时间标识")
    # 连续浮点变量每行都不同是正常的（收益率、规模），不能据此判为标识
    if pd.api.types.is_integer_dtype(s) and nu == n:
        return VarInfo(name=name, dtype=str(s.dtype), kind="id", n_unique=nu, missing_rate=miss, sample=sample, role_hint="整数且每行唯一，像唯一标识")
    return VarInfo(name=name, dtype=str(s.dtype), kind="numeric", n_unique=nu, missing_rate=miss, sample=sample, role_hint="数值变量")


# ---------------------------------------------------------------- 候选识别

def _entity_candidates(df: pd.DataFrame, infos: list[VarInfo]) -> list[Candidate]:
    """个体标识只可能是分类变量或标识列。

    连续数值变量永远不当个体（否则「字数」这种变量会被选成个体），
    日期、文本、URL、常量列同样排除；基数超过 35% 的视为唯一标识，也不能当个体。
    """
    n = len(df)
    out: list[Candidate] = []
    for v in infos:
        if v.kind not in {"categorical", "id"}:
            continue
        if not (2 <= v.n_unique <= n * 0.35):
            continue
        strength = "strong" if v.n_unique >= 5 else "weak"
        out.append(
            Candidate(
                name=v.name,
                n_unique=v.n_unique,
                missing_rate=v.missing_rate,
                reason=f"{v.n_unique} 个不同取值"
                + ("，取值过少，分组会很粗" if strength == "weak" else "")
                + ("，缺失较多" if v.missing_rate > 0.3 else ""),
                strength=strength,
            )
        )
    return sorted(out, key=lambda c: (c.strength != "strong", -c.n_unique))[:6]


def _time_candidates(df: pd.DataFrame, infos: list[VarInfo]) -> list[Candidate]:
    out: list[Candidate] = []
    for v in infos:
        if v.kind != "datetime":
            continue
        out.append(
            Candidate(
                name=v.name,
                n_unique=v.n_unique,
                missing_rate=v.missing_rate,
                reason=v.role_hint or "时间变量",
                strength="strong" if v.missing_rate < 0.2 else "weak",
            )
        )
    return out[:4]


def _duplicate_rate(df: pd.DataFrame, e: str, t: str) -> float:
    """(个体, 时间) 组合的重复比例。0 表示每个单位每个时点只有一条记录。"""
    if e not in df.columns or t not in df.columns:
        return 0.0
    n = len(df)
    if not n:
        return 0.0
    return float(df.duplicated(subset=[e, t]).sum() / n)


# ---------------------------------------------------------------- 主逻辑

def analyse(df: pd.DataFrame, profile=None) -> Eligibility:
    n, ncol = len(df), df.shape[1]
    infos = [classify(df, c) for c in df.columns]
    numeric = [v for v in infos if v.kind == "numeric"]
    texts = [v for v in infos if v.kind == "text"]
    cats = [v for v in infos if v.kind == "categorical"]
    dts = [v for v in infos if v.kind == "datetime"]

    y_cands = [
        Candidate(name=v.name, n_unique=v.n_unique, missing_rate=v.missing_rate, reason=f"数值变量，{v.n_unique} 个不同取值")
        for v in numeric
    ][:8]
    x_cands = [c for c in y_cands][:8]
    ent = _entity_candidates(df, infos)
    tim = _time_candidates(df, infos)

    # ---- 结构判定
    panel = False
    panel_reason = ""
    if ent and tim:
        e, t = ent[0].name, tim[0].name
        dup = _duplicate_rate(df, e, t)
        if dup <= 0.05:
            panel = True
            panel_reason = f"「{e}」×「{t}」的个体—时间组合基本唯一（重复率 {dup:.1%}），可视为面板"
        else:
            panel_reason = (
                f"「{e}」与「{t}」的组合有 {dup:.1%} 重复，"
                "同一单位同一时点有多条记录，不构成标准面板"
            )
    text_share = len(texts) / max(ncol, 1)
    if panel:
        structure: Structure = "panel"
        reason = panel_reason
    elif len(texts) >= 2 or text_share >= 0.3:
        structure = "text"
        reason = f"{len(texts)}/{ncol} 列是长文本（平均长度超过 60 字），这是一份文本语料而不是计量数据表"
    elif tim and not ent:
        structure = "time_series"
        reason = f"有明确时间字段「{tim[0].name}」但没有可用的个体标识"
    elif len(numeric) >= 2:
        structure = "cross_section"
        reason = "有多个数值变量，但没有识别出个体—时间结构"
    else:
        structure = "unknown"
        reason = "既没有足够的数值变量，也没有识别出时间或个体结构"

    # ---- 模型适用性
    has_regression = len(numeric) >= 2
    models: list[ModelOption] = []
    notes_common = []
    if not has_regression:
        notes_common.append(f"当前只有 {len(numeric)} 个数值变量，回归至少需要 1 个因变量 + 1 个解释变量")

    def _opt(model: str, allowed: bool, blocked_reason: str, notes: list[str] | None = None) -> ModelOption:
        if not allowed:
            status, reason = "avoid", blocked_reason
        else:
            status, reason = _STATUS.get((structure, model), ("runnable", "可以运行"))
        return ModelOption(
            model=model, label=MODEL_LABEL[model], allowed=allowed,
            status=status, reason=reason, notes=notes or [],
        )

    models.append(_opt("ols", has_regression, "缺少可用的数值变量", notes_common))
    for m in ("panel_pooled", "panel_fe", "panel_re"):
        ok = panel and has_regression
        models.append(
            _opt(
                m,
                ok,
                panel_reason or "未识别出个体—时间结构，无法构造面板",
                ["面板估计会按个体去均值；不随时间变化的变量会被吸收"] if m == "panel_fe" and panel else None,
            )
        )

    # ---- 建议
    advice: list[str] = []
    blockers: list[str] = []
    if not has_regression:
        blockers.append(f"数值变量不足：只有 {len(numeric)} 个，无法构成回归")
        advice.append("先把文本字段构造成数值特征（例如正文长度、主题分布、情感倾向），或对分类字段做虚拟变量编码。")
    if structure == "text":
        advice.append("这是一份文本语料。可做描述性统计（发布量随时间的分布、发文机关分布）或文本分析，而不是直接跑回归。")
    if texts:
        advice.append("长文本字段：" + "、".join(v.name for v in texts[:4]) + "——需要先构造特征才能进入模型。")
    if cats:
        advice.append("分类字段：" + "、".join(v.name for v in cats[:4]) + "——需编码为虚拟变量，并选定基准组。")
    if dts and not panel:
        advice.append(f"时间字段「{dts[0].name}」可以构造年度/月度序列，用于趋势分析或时间序列模型。")
    if ent and not panel:
        advice.append(f"「{ent[0].name}」有 {ent[0].n_unique} 个取值，可作为分组变量做异质性比较，但同一时点有多条记录，不是面板。")
    const_cols = [v.name for v in infos if v.kind == "constant"]
    if const_cols:
        advice.append("常量列（整列同值，无信息量）：" + "、".join(const_cols) + "，建议直接从变量列表里排除。")
    heavy_missing = [v.name for v in infos if v.missing_rate > 0.3]
    if heavy_missing:
        advice.append("缺失率超过 30% 的字段：" + "、".join(heavy_missing[:5]) + "，使用前需确认缺失是否随机。")

    return Eligibility(
        structure=structure,
        structure_reason=reason,
        n_rows=n,
        n_cols=ncol,
        numeric_count=len(numeric),
        y_candidates=y_cands,
        x_candidates=x_cands,
        entity_candidates=ent,
        time_candidates=tim,
        models=models,
        variables=infos,
        advice=advice,
        blockers=blockers,
    )


def allowed_models(el: Eligibility) -> set[str]:
    return {m.model for m in el.models if m.allowed}
