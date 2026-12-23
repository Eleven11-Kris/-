"""统一数据契约。

所有计量工具都必须接受 ModelSpec、返回 EstimateResult。
这是"计算与解释分离"的基础：模型解释层只能看到结构化结果，
不能自己编造数字。
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

ModelKind = Literal["ols", "panel_pooled", "panel_fe", "panel_re"]
SEKind = Literal["nonrobust", "robust", "cluster"]


class ColumnProfile(BaseModel):
    name: str
    dtype: str
    non_null: int
    missing: int
    missing_rate: float
    nunique: int
    is_numeric: bool
    is_datetime: bool
    sample_values: list[str] = Field(default_factory=list)
    mean: Optional[float] = None
    std: Optional[float] = None
    min: Optional[float] = None
    max: Optional[float] = None


class PanelGuess(BaseModel):
    entity_col: str
    time_col: str
    n_entities: int
    n_periods: int
    balanced: bool
    obs_ratio: float
    time_is_regular: bool
    notes: list[str] = Field(default_factory=list)


class DatasetProfile(BaseModel):
    dataset_id: str
    filename: str
    n_rows: int
    n_cols: int
    columns: list[ColumnProfile]
    duplicate_rows: int
    panel: Optional[PanelGuess] = None
    warnings: list[str] = Field(default_factory=list)
    suggested_y: Optional[str] = None
    suggested_x: list[str] = Field(default_factory=list)


class ModelSpec(BaseModel):
    model: ModelKind = "ols"
    y: str
    x: list[str]
    entity: Optional[str] = None
    time: Optional[str] = None
    entity_effects: bool = True
    time_effects: bool = False
    se: SEKind = "nonrobust"
    cluster: Optional[str] = None
    drop_na: bool = True
    label: Optional[str] = None


class Coef(BaseModel):
    name: str
    coef: float
    se: float
    tstat: float
    pvalue: float
    ci_low: float
    ci_high: float
    stars: str = ""


class DiagnosticItem(BaseModel):
    key: str
    label: str
    value: Optional[float] = None
    statistic: Optional[float] = None
    pvalue: Optional[float] = None
    verdict: str = "info"
    message: str = ""
    fix: str = ""     # 我建议你怎么做（没有可执行动作时留空）


class EstimateResult(BaseModel):
    model: str
    estimator_label: str
    formula: str
    nobs: int
    n_entities: Optional[int] = None
    n_periods: Optional[int] = None
    df_resid: Optional[float] = None
    params: list[Coef]
    r2: Optional[float] = None
    r2_adj: Optional[float] = None
    r2_within: Optional[float] = None
    r2_between: Optional[float] = None
    r2_overall: Optional[float] = None
    f_stat: Optional[float] = None
    f_pvalue: Optional[float] = None
    diagnostics: list[DiagnosticItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    sample_filter: dict = Field(default_factory=dict)
    meta: dict = Field(default_factory=dict)
    table_markdown: str = ""


class AnalysisPlan(BaseModel):
    """模型推荐结果：不只给结论，还要给理由与前提。"""

    recommended: list[dict] = Field(default_factory=list)
    alternatives: list[dict] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    cautions: list[str] = Field(default_factory=list)
    questions_for_user: list[str] = Field(default_factory=list)


class RunRecord(BaseModel):
    run_id: str
    dataset_id: str
    spec: ModelSpec
    status: str
    result: Optional[EstimateResult] = None
    error: Optional[str] = None
    artifacts: dict = Field(default_factory=dict)
    started_at: str = ""
    finished_at: str = ""
    duration_ms: int = 0
