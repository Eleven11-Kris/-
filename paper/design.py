"""研究设计契约。

论文流水线的第一步不是"写"，而是把研究设计说清楚：
问什么、凭什么能回答、结果在多大程度上可信。

识别层级（identification）是全流程的硬约束：
  描述性  —— 只陈述样本内的事实分布
  相关性  —— 可以谈"相关/伴随"，不能谈"导致/效应"
  因果    —— 只有在识别策略真的成立时才允许，且必须写明策略
写作层会根据这个字段自动降级措辞，integrity 层会检查有没有越界。
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

Identification = Literal["描述性", "相关性", "因果"]

ID_LEVELS: list[str] = ["描述性", "相关性", "因果"]

# 识别层级 → 允许出现的措辞强度
ID_RULES = {
    "描述性": {
        "allowed": ["分布", "占比", "均值", "中位数", "样本内", "统计特征"],
        "banned": ["导致", "效应", "影响", "驱动", "因果", "作用", "决定"],
        "note": "只做统计描述，不做任何方向性推断",
    },
    "相关性": {
        "allowed": ["相关", "伴随", "与……同向变动", "条件相关", "关联"],
        "banned": ["导致", "因果效应", "外生", "识别出", "驱动"],
        "note": "可以报告条件相关关系，但不能声称因果；需在局限中说明遗漏变量风险",
    },
    "因果": {
        "allowed": ["效应", "影响", "导致", "识别", "外生冲击"],
        "banned": [],
        "note": "必须写明识别来源（外生冲击/工具变量/断点/双重差分），并做对应检验",
    },
}

CAUSAL_VERBS = [
    "导致", "使得", "驱动", "决定了", "造成了", "引起",
    "因果效应", "外生", "识别出", "作用是", "提高了", "降低了",
]


class VariableSpec(BaseModel):
    name: str
    label: str = ""
    role: Literal["y", "x", "control", "mechanism", "heterogeneity"] = "x"
    measure: str = ""          # 该变量的构造方式，写进"变量定义"
    source: str = ""           # 数据来源
    expect_sign: Optional[str] = None   # "+" / "-" / "?"


class ResearchDesign(BaseModel):
    # 题目与问题
    title: str = ""
    question: str = ""
    gap: str = ""              # 已有研究没解决什么
    hypothesis: str = ""       # 一句话假设
    hypothesis_sign: str = "?"  # 预期方向
    identification: Identification = "相关性"
    identification_note: str = ""

    # 数据与变量
    dataset_id: str = ""
    sample_desc: str = ""
    data_source: str = ""
    entity: Optional[str] = None
    time: Optional[str] = None
    cluster: Optional[str] = None
    variables: list[VariableSpec] = Field(default_factory=list)

    # 机制与异质性
    mechanism: str = ""
    heterogeneity: list[str] = Field(default_factory=list)

    # 系统自动补的字段：{字段名: 为什么补}。学生必须确认或改掉，不能默认接受。
    suggested: dict[str, str] = Field(default_factory=dict)
    control_reason: str = ""   # 为什么把这些变量作为控制变量（学生自己写）

    # 写作配置
    language: Literal["zh", "en"] = "zh"
    target_style: str = "jf"   # 参照的期刊风格（仅用其骨架，不假装有风格模板）
    keywords: list[str] = Field(default_factory=list)

    # ---- 便捷视图
    def role(self, role: str) -> list[VariableSpec]:
        return [v for v in self.variables if v.role == role]

    @property
    def y(self) -> str:
        ys = self.role("y")
        return ys[0].name if ys else ""

    @property
    def xs(self) -> list[str]:
        return [v.name for v in self.role("x")]

    @property
    def controls(self) -> list[str]:
        return [v.name for v in self.role("control")]

    def auto_controls(self) -> list[str]:
        """系统自动补、且学生保留在控制变量里的那些变量。

        学生如果把它们删了，就不该再要求解释——约束跟着实际设定走，不跟着历史标记走。
        """
        return [v for v in self.suggested if v in self.controls]

    def label_of(self, name: str) -> str:
        for v in self.variables:
            if v.name == name:
                return v.label or v.name
        return name

    def missing(self) -> list[dict]:
        """哪些字段还是空的 —— 空的字段会直接变成论文里的窟窿。"""
        checks = [
            ("title", "题目", self.title),
            ("question", "研究问题", self.question),
            ("gap", "研究缺口（已有研究没做什么）", self.gap),
            ("hypothesis", "核心假设", self.hypothesis),
            ("identification_note", "识别策略说明", self.identification_note),
            ("sample_desc", "样本说明", self.sample_desc),
            ("data_source", "数据来源", self.data_source),
            ("mechanism", "机制解释", self.mechanism),
        ]
        out = [{"field": f, "label": lb, "why": "写进论文时会变成空句"} for f, lb, v in checks if not str(v or "").strip()]
        if not self.y:
            out.append({"field": "y", "label": "被解释变量", "why": "没有因变量就没有回归"})
        if not self.xs:
            out.append({"field": "x", "label": "核心解释变量", "why": "没有核心变量就没有假设"})
        for v in self.variables:
            if not v.measure.strip():
                out.append({"field": f"measure:{v.name}", "label": f"{v.name} 的度量方式", "why": "变量定义表会缺一格"})
        if self.auto_controls() and not self.control_reason.strip():
            out.append(
                {
                    "field": "control_reason",
                    "label": "控制变量的选择理由",
                    "why": "有变量是系统自动补的，必须由你说清楚为什么控制它们",
                }
            )
        return out

    def readiness(self) -> dict:
        miss = self.missing()
        total = 8 + 2 + len(self.variables)
        score = max(0.0, 1 - len(miss) / max(total, 1))
        blockers = [m for m in miss if m["field"] in {"y", "x", "question", "hypothesis"}]
        # 主张因果却没有识别策略 —— 这是最不该放行的一类缺口
        if self.identification == "因果" and not self.identification_note.strip():
            blockers.append(
                {
                    "field": "identification_note",
                    "label": "识别策略与关键假设",
                    "why": "选了「因果」就必须写清靠什么识别（IV / DID / 断点等）以及依赖哪些假设",
                }
            )
        if self.auto_controls() and not self.control_reason.strip():
            blockers.append(
                {
                    "field": "control_reason",
                    "label": "控制变量的选择理由",
                    "why": "系统自动补的控制变量需要你确认，否则等于系统替你做了研究设计",
                }
            )
        return {
            "score": round(score, 3),
            "missing": miss,
            "can_draft": len(miss) <= 3,
            "blockers": blockers,
        }


def prefill(df, profile, y: str, x: list[str], controls: list[str] | None = None) -> ResearchDesign:
    """从数据画像推一个可编辑的草稿设计 —— 只做机械填充，不替用户想问题。"""
    from finmetrics.dataio import profile_dataframe  # noqa: F401  (类型提示用)

    panel = getattr(profile, "panel", None)
    given = list(controls or [])
    controls = given
    auto: list[str] = []
    used = set([y, *x, *controls])
    # 个体标识与时间标识不能当控制变量：一个是固定效应的分组维度，
    # 另一个把模型变成「线性趋势」，含义完全不同。
    skip = {panel.entity_col, panel.time_col} if panel else set()
    # 自动补控制变量：数值列里排除已用列和明显是 ID 的列
    if not controls:
        for c in getattr(profile, "columns", []):
            if c.name in used or c.name in skip or not c.is_numeric:
                continue
            if c.nunique <= 2 or c.nunique >= 0.9 * max(profile.n_rows, 1):
                continue
            controls.append(c.name)
            auto.append(c.name)
            used.add(c.name)
            if len(controls) >= 3:
                break

    variables = [VariableSpec(name=y, role="y", label=y)]
    variables += [VariableSpec(name=v, role="x", label=v) for v in x]
    variables += [VariableSpec(name=v, role="control", label=v) for v in controls]

    # 自动补的控制变量必须标出来，并附上理由：否则学生会以为设计是系统想好的
    suggested = {v: "数值变量且随时间变化，可作为规模/结构控制" for v in auto}

    return ResearchDesign(
        title="",
        question="",
        gap="",
        hypothesis="",
        identification="相关性",
        identification_note="",
        dataset_id=getattr(profile, "dataset_id", ""),
        sample_desc="",
        data_source=getattr(profile, "filename", ""),
        entity=panel.entity_col if panel else None,
        time=panel.time_col if panel else None,
        cluster=panel.entity_col if panel else None,
        variables=variables,
        suggested=suggested,
        keywords=[y, *x],
    )


def design_to_spec(design: ResearchDesign, model: str = "panel_fe", se: str = "cluster"):
    """把设计翻译成一次可执行的模型设定。"""
    from finmetrics.schema import ModelSpec

    return ModelSpec(
        model=model,  # type: ignore[arg-type]
        y=design.y,
        x=[*design.xs, *design.controls],
        entity=design.entity,
        time=design.time,
        entity_effects=model == "panel_fe",
        time_effects=False,
        se=se,  # type: ignore[arg-type]
        cluster=design.cluster if se == "cluster" else None,
        label=None,
    )
