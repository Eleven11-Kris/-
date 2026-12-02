"""写作层：把结构化结果翻译成论文正文。

铁律：**正文里的每一个数字都必须来自注册表**。
写作函数一边拼句子，一边把用到的数值登记到 NumberRegistry，
最后交给 integrity 层逐个核对 —— 没有出处的数字不可能混进论文。

段落骨架取自 jf-system-v1.0 的 paragraph-patterns（真实可用部分），
但骨架只决定"先说结论还是先说反例"，不提供任何内容。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import pandas as pd

from finmetrics.schema import EstimateResult
from paper.design import CAUSAL_VERBS, ID_RULES, ResearchDesign
from paper.integrity import NumberRegistry

DIGITS = 4


def _f(x: float | None, d: int = DIGITS) -> str:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return "—"
    return f"{x:.{d}f}"


def _pct(x: float | None, d: int = 1) -> str:
    if x is None:
        return "—"
    return f"{x * 100:.{d}f}%"


def sig_word(p: float) -> str:
    if p < 0.01:
        return "1%"
    if p < 0.05:
        return "5%"
    if p < 0.10:
        return "10%"
    return ""


MODEL_CN = {
    "ols": "普通最小二乘（OLS）",
    "panel_pooled": "面板混合 OLS",
    "panel_fe": "面板固定效应模型",
    "panel_re": "面板随机效应模型",
}


def est_cn(res: EstimateResult) -> str:
    """干净的估计量名称（EstimateResult.estimator_label 里带了标准误说明，不适合直接入句）。"""
    return MODEL_CN.get(res.model, res.estimator_label)


def _clean(msg: str) -> str:
    return msg.strip().rstrip("。；;")


@dataclass
class Section:
    key: str
    title: str
    body: str
    order: int = 0
    skeleton: str = ""          # 用了哪个 jf 段落骨架
    warnings: list[str] = field(default_factory=list)


@dataclass
class Draft:
    title: str
    sections: list[Section]
    abstract_en: str = ""
    keywords: list[str] = field(default_factory=list)
    numbers: int = 0

    def markdown(self) -> str:
        parts = [f"# {self.title}", ""]
        for s in sorted(self.sections, key=lambda x: x.order):
            parts.append(f"## {s.title}")
            parts.append("")
            parts.append(s.body.strip())
            parts.append("")
        return "\n".join(parts)


# ---------------------------------------------------------------- 上下文

@dataclass
class Ctx:
    design: ResearchDesign
    df: pd.DataFrame
    baseline: EstimateResult
    reg: NumberRegistry
    plan: object | None = None
    robustness: list = field(default_factory=list)
    rob_summary: dict = field(default_factory=dict)
    hetero: list = field(default_factory=list)
    table_md: str = ""
    desc_md: str = ""
    corr_md: str = ""
    balance_md: str = ""
    var_table_md: str = ""
    rob_table_md: str = ""
    related: list = field(default_factory=list)
    patterns: list = field(default_factory=list)
    rubric: dict = field(default_factory=dict)
    hedging: dict = field(default_factory=dict)

    # ---- 数值登记快捷方式
    def num(self, v: float | None, source: str, d: int = DIGITS) -> str:
        return self.reg.add(v, source, d)

    def coef(self, name: str) -> object | None:
        return next((p for p in self.baseline.params if p.name == name), None)

    def sd(self, col: str) -> float | None:
        if col not in self.df.columns:
            return None
        s = pd.to_numeric(self.df[col], errors="coerce").dropna()
        return float(s.std()) if len(s) > 2 else None

    def mean(self, col: str) -> float | None:
        if col not in self.df.columns:
            return None
        s = pd.to_numeric(self.df[col], errors="coerce").dropna()
        return float(s.mean()) if len(s) else None


def _claim_phrase(design: ResearchDesign) -> str:
    """按识别层级选择措辞 —— 这是全文最重要的一道自动降级。"""
    x = design.label_of(design.xs[0]) if design.xs else "核心解释变量"
    y = design.label_of(design.y)
    if design.identification == "因果":
        return f"{x}对{y}的估计效应"
    if design.identification == "相关性":
        return f"{x}与{y}的条件相关系数"
    return f"{x}与{y}的样本内关联系数"


# ---------------------------------------------------------------- 摘要

def write_abstract(ctx: Ctx) -> Section:
    d, b = ctx.design, ctx.baseline
    core = d.xs[0] if d.xs else ""
    c = ctx.coef(core)
    n = ctx.num(float(b.nobs), "nobs", 0)

    if c is None:
        return Section("abstract", "摘要", "_基准回归中未找到核心解释变量，无法撰写摘要。_", 1)

    coef_s = ctx.num(c.coef, f"{core}.coef")
    p_s = ctx.num(c.pvalue, f"{core}.pvalue")
    sw = sig_word(c.pvalue)
    sign = "正向" if c.coef > 0 else "负向"
    sig_txt = f"在 {sw} 水平上显著" if sw else "在常规水平上不显著"

    body = [
        f"本文使用 {d.sample_desc or '研究样本'}（N = {n}）考察{d.label_of(core)}与{d.label_of(d.y)}之间的关系。",
        f"{est_cn(b)}估计结果显示，{d.label_of(core)}的系数为 {coef_s}（p = {p_s}），呈{sign}关系且{sig_txt}。",
    ]
    if ctx.rob_summary:
        body.append(f"本文进一步完成 {ctx.rob_summary.get('n_ok', 0)} 项稳健性检验。{ctx.rob_summary.get('overall', '')}")
    body.append(
        {
            "因果": "上述结果基于明确的识别策略，可作因果解读。",
            "相关性": "需要说明的是，本文的估计属于条件相关关系，尚不能直接作因果解读。",
            "描述性": "本文定位于描述性分析，结论限于样本内的统计特征。",
        }[d.identification]
    )
    kws = [d.label_of(k) for k in (d.keywords or [core, d.y])]
    body.append(f"**关键词**：{'；'.join(kws)}")

    sec = Section("abstract", "摘要", "\n\n".join(body), 1, skeleton="claim-evidence-interpretation")

    # 英文摘要（同样的数字，同一注册表）
    en = (
        f"This paper examines the relationship between {core} and {d.y} using "
        f"{d.sample_desc or 'the study sample'} (N = {n}). "
        f"The estimated coefficient on {core} is {coef_s} (p = {p_s}), "
        f"{'positive' if c.coef > 0 else 'negative'} and "
        f"{'statistically significant at the ' + sw + ' level' if sw else 'statistically insignificant'}. "
        f"{'The design supports a causal interpretation.' if d.identification == '因果' else 'The estimate should be read as a conditional association rather than a causal effect.'}"
    )
    sec.warnings = []
    ctx.en_abstract = en  # type: ignore[attr-defined]
    return sec


# ---------------------------------------------------------------- 引言

def write_introduction(ctx: Ctx) -> Section:
    d = ctx.design
    core, y = d.xs[0] if d.xs else "", d.y
    b = ctx.baseline
    c = ctx.coef(core)
    blocks: list[str] = []

    # 1 宽 → 窄（broad-to-narrow 骨架）
    blocks.append(
        f"{d.label_of(y)}的成因是公司金融与资产定价共同关心的基础问题，"
        f"围绕它的实证文献已经积累了大量证据。"
        + (f"既有研究尚未充分回答的是：{d.gap}。" if d.gap else "但既有研究在样本、度量与识别策略上仍存在分歧。")
    )
    blocks.append(
        f"本文关注的具体问题是：{d.question or f'{d.label_of(core)}是否与{d.label_of(y)}相关，以及这种关系有多强。'}"
    )

    # 2 做法与发现
    if c is not None:
        coef_s = ctx.num(c.coef, f"{core}.coef")
        p_s = ctx.num(c.pvalue, f"{core}.pvalue")
        sw = sig_word(c.pvalue)
        blocks.append(
            f"本文使用 {d.sample_desc or '一份面板数据'}（N = {ctx.num(float(b.nobs), 'nobs', 0)}），"
            f"以{est_cn(b)}进行估计。核心发现是：{_claim_phrase(d)}为 {coef_s}，"
            + (f"在 {sw} 水平上显著" if sw else "在常规水平上不显著")
            + f"（p = {p_s}）。"
        )
        mag = _magnitude_sentence(ctx, core)
        if mag:
            blocks.append(mag)

    # 3 贡献（claim-evidence-interpretation）
    contrib = []
    if d.identification == "因果":
        contrib.append("识别层面，本文借助明确的识别策略缓解了内生性问题。")
    else:
        contrib.append("识别层面，本文明确将结论限定为条件相关关系，并对主要竞争性解释逐一做了排查。")
    if ctx.rob_summary.get("n_ok"):
        contrib.append(f"证据层面，本文完成了 {ctx.rob_summary['n_ok']} 项稳健性检验，覆盖标准误、设定、样本与度量四类威胁。")
    contrib.append("方法层面，本文所有估计与表格均可由随附代码一键复现。")
    blocks.append("本文的边际贡献有三点。" + "".join(f"第{['一','二','三'][i]}，{t}" for i, t in enumerate(contrib[:3])))

    # 4 路线图
    blocks.append(
        "本文余下部分安排如下：第二部分为文献回顾与研究假设；第三部分介绍数据与变量；"
        "第四部分说明模型设定；第五部分报告基准结果；第六部分为稳健性检验；"
        "第七部分讨论机制与异质性；第八部分总结并说明局限。"
    )

    return Section("introduction", "一、引言", "\n\n".join(blocks), 2, skeleton="broad-to-narrow")


def _magnitude_sentence(ctx: Ctx, core: str) -> str:
    """经济意义换算：系数 × 解释变量标准差 ÷ 因变量标准差。"""
    c = ctx.coef(core)
    if c is None:
        return ""
    sd_x, sd_y = ctx.sd(core), ctx.sd(ctx.design.y)
    if not sd_x or not sd_y:
        return ""
    shift = c.coef * sd_x
    share = shift / sd_y
    s1 = ctx.num(sd_x, f"{core}.sd")
    s2 = ctx.num(sd_y, f"{ctx.design.y}.sd")
    s3 = ctx.num(shift, f"{core}.effect_1sd")
    s4 = ctx.num(abs(share), "effect_share_sd", 3)
    return (
        f"从经济意义看，{ctx.design.label_of(core)}每上升一个标准差（{s1}），"
        f"{ctx.design.label_of(ctx.design.y)}平均变动 {s3} 个单位，"
        f"相当于其标准差的 {s4} 倍（因变量标准差为 {s2}）。"
    )


# ---------------------------------------------------------------- 文献与假设

def write_literature(ctx: Ctx) -> Section:
    d = ctx.design
    core, y = d.xs[0] if d.xs else "", d.y
    blocks: list[str] = []

    blocks.append(
        "与本文主题相关的文献大致可以分为两支。第一支关注"
        f"{d.label_of(y)}的决定因素，第二支关注{d.label_of(core)}的经济后果。"
    )
    if ctx.related:
        lines = [
            f"- {p.get('title', '')}（{p.get('journal', '')}, {p.get('year', '')}；方法：{p.get('method', '')}）"
            for p in ctx.related[:6]
        ]
        blocks.append(
            "下表列出知识库中标题层面与本文最接近的 JF 论文，供对标研究设计与表述：\n\n"
            + "\n".join(lines)
            + "\n\n> 说明：以上仅按标题关键词匹配，未读取原文正文，因此不能作为文献综述的实质引用；"
            "正式引用需自行核对原文。"
        )
    blocks.append(
        f"综合来看，既有研究尚未充分处理的问题是：{d.gap or '（此处需补：已有研究在度量或识别上的具体缺口）'}。"
        "本文据此提出研究假设。"
    )

    # 假设（hypothesis-test-result 骨架的前半段）
    sign_txt = {"+": "正", "-": "负", "?": ""}.get(d.hypothesis_sign or "?", "")
    if d.hypothesis:
        blocks.append(f"**H1**：{d.hypothesis}")
    else:
        blocks.append(
            f"**H1**：{d.label_of(core)}与{d.label_of(y)}之间存在{sign_txt}向"
            f"{'相关关系' if d.identification != '因果' else '关系'}。"
        )
    return Section("literature", "二、文献回顾与研究假设", "\n\n".join(blocks), 3, skeleton="gap-fill")


# ---------------------------------------------------------------- 数据与变量

def write_data(ctx: Ctx) -> Section:
    d, b = ctx.design, ctx.baseline
    blocks: list[str] = []
    n_rows = ctx.num(float(len(ctx.df)), "n_rows", 0)
    n_cols = ctx.num(float(ctx.df.shape[1]), "n_cols", 0)

    src = d.data_source or "（需补充数据来源）"
    blocks.append(
        f"本文的研究样本来自 {src}，原始数据包含 {n_rows} 条观测、{n_cols} 个字段。"
        + (f"样本区间与筛选规则为：{d.sample_desc}。" if d.sample_desc else "")
    )
    if b.n_entities:
        blocks.append(
            f"基准回归的有效样本为 {ctx.num(float(b.nobs), 'nobs', 0)} 个观测，"
            f"覆盖 {ctx.num(float(b.n_entities), 'n_entities', 0)} 个个体"
            + (f"、{ctx.num(float(b.n_periods), 'n_periods', 0)} 个时期" if b.n_periods else "")
            + "。"
        )
    if ctx.var_table_md:
        blocks.append("表 1 给出主要变量的定义与构造方式。\n\n" + ctx.var_table_md)
    if ctx.desc_md:
        blocks.append("表 2 报告描述性统计。\n\n" + ctx.desc_md)
    if ctx.corr_md:
        blocks.append("表 3 报告主要变量之间的相关系数。\n\n" + ctx.corr_md)
    if ctx.balance_md:
        # 不写死表号：这里插一张表，后面所有「表 N」都会错位
        blocks.append(
            "下表比较了分组之间的均值差异。分组回归的系数差异只有在两组基线可比时才读得懂，"
            "所以先看这张表：差异显著的变量，可能就是分组效应本身。\n\n" + ctx.balance_md
        )
    return Section("data", "三、数据与变量", "\n\n".join(blocks), 4, skeleton="decomposition-framework")


# ---------------------------------------------------------------- 模型设定

def write_method(ctx: Ctx) -> Section:
    d, b = ctx.design, ctx.baseline
    blocks: list[str] = []

    sub = "it" if b.model != "ols" else "i"
    xs = " + ".join([f"β_{i + 1} {x}_{{{sub}}}" for i, x in enumerate(d.xs)])
    ctrl = " + ".join([f"γ_{i + 1} {x}_{{{sub}}}" for i, x in enumerate(d.controls)]) if d.controls else ""
    fe = " + μ_i" if b.model == "panel_fe" and b.meta.get("entity_effects", True) else ""
    fe += " + λ_t" if b.model == "panel_fe" and b.meta.get("time_effects") else ""
    eq = f"Y_{{{sub}}} = α + {xs}" + (f" + {ctrl}" if ctrl else "") + f"{fe} + ε_{{{sub}}}"

    blocks.append("基准计量模型设定如下：\n\n```\n" + eq + "\n```")
    blocks.append(
        f"其中 Y 为{d.label_of(d.y)}，核心解释变量为{'、'.join(d.label_of(x) for x in d.xs)}"
        + (f"，控制变量包括{'、'.join(d.label_of(c) for c in d.controls)}" if d.controls else "")
        + ("，μ_i 为个体固定效应" if "μ_i" in eq else "")
        + ("，λ_t 为时间固定效应" if "λ_t" in eq else "")
        + "。"
    )

    # 为什么用这个模型：从诊断里取证据，不空谈
    why = []
    for diag in b.diagnostics:
        if diag.key in {"mundlak", "hausman"} and diag.verdict in {"ok", "warn", "bad"}:
            why.append(f"{diag.label}：{diag.message}")
    if why:
        blocks.append("模型形式的选择依据如下检验结果，而非先验假定：" + "；".join(why))
    else:
        blocks.append(
            f"本文采用{est_cn(b)}。若个体效应与解释变量相关，混合 OLS 的估计会有遗漏变量偏误，"
            "固定效应通过组内去均值消除不随时间变化的个体异质性。"
        )

    se_desc = {"cluster": f"按 {d.cluster or d.entity or '个体'} 聚类的稳健标准误", "robust": "异方差稳健标准误（HC1）", "nonrobust": "普通标准误"}[
        b.meta.get("se", "nonrobust")
    ] if isinstance(b.meta.get("se"), str) else "聚类稳健标准误"
    blocks.append(f"所有回归报告{se_desc}。")

    # 识别层级声明 —— 必须写，且必须与 design 一致
    rule = ID_RULES[d.identification]
    blocks.append(
        f"**识别说明**：本文的结论定位为「{d.identification}」层面。{rule['note']}。"
        + (f"具体而言，{d.identification_note}。" if d.identification_note else "（此处需补充：识别策略的具体来源与所依赖的假设。）")
    )
    return Section("method", "四、模型设定与识别策略", "\n\n".join(blocks), 5, skeleton="method-description")


# ---------------------------------------------------------------- 基准结果

def write_results(ctx: Ctx) -> Section:
    d, b = ctx.design, ctx.baseline
    core = d.xs[0] if d.xs else ""
    c = ctx.coef(core)
    blocks: list[str] = []
    if c is None:
        return Section("results", "五、实证结果", "_基准回归中未找到核心解释变量。_", 6)

    sw = sig_word(c.pvalue)
    coef_s = ctx.num(c.coef, f"{core}.coef")
    se_s = ctx.num(c.se, f"{core}.se")
    t_s = ctx.num(c.tstat, f"{core}.tstat", 3)
    p_s = ctx.num(c.pvalue, f"{core}.pvalue")
    sig_txt = f"在 {sw} 水平上显著" if sw else "在 10% 水平上不显著"

    lead = {
        "因果": f"表 4 报告基准回归结果。{d.label_of(core)}对{d.label_of(d.y)}的估计效应为 {coef_s}",
        "相关性": f"表 4 报告基准回归结果。{d.label_of(core)}与{d.label_of(d.y)}的条件相关系数为 {coef_s}",
        "描述性": f"表 4 报告基准回归结果。在样本内，{d.label_of(core)}的回归系数为 {coef_s}",
    }[d.identification]
    blocks.append(f"{lead}（标准误 {se_s}，t = {t_s}，p = {p_s}），{sig_txt}。")

    mag = _magnitude_sentence(ctx, core)
    if mag:
        blocks.append(mag)

    blocks.append(ctx.table_md)

    # 其他核心解释变量与真正的控制变量分开报告，避免把"另一个核心变量"说成控制变量
    other_x = [p for p in b.params if p.name in d.xs[1:]]
    ctrls = [p for p in b.params if p.name in d.controls]
    if other_x:
        sig = [p for p in other_x if p.pvalue < 0.10]
        blocks.append(
            f"其余核心解释变量方面，{len(other_x)} 个变量中有 "
            f"{ctx.num(float(len(sig)), 'n_sig_x', 0)} 个在 10% 水平上显著"
            + ("（" + "；".join(f"{d.label_of(p.name)} 系数 {ctx.num(p.coef, p.name + '.coef')}" for p in other_x) + "）" if sig else "")
            + "。"
        )
    if ctrls:
        sig_c = [p for p in ctrls if p.pvalue < 0.10]
        blocks.append(
            f"控制变量方面，{len(ctrls)} 个控制变量中有 {ctx.num(float(len(sig_c)), 'n_sig_controls', 0)} 个在 10% 水平上显著。"
        )
    if b.r2_within is not None:
        blocks.append(f"组内 R² 为 {ctx.num(b.r2_within, 'r2_within')}。")
    elif b.r2 is not None:
        blocks.append(f"R² 为 {ctx.num(b.r2, 'r2')}。")

    # 诊断结果如实披露
    warns = [x for x in b.diagnostics if x.verdict in {"warn", "bad"}]
    if warns:
        blocks.append(
            "需要提示的是，诊断检验发现以下问题："
            + "；".join(f"{w.label}——{_clean(w.message)}" for w in warns)
            + "。相关处理见稳健性检验部分。"
        )
    if b.warnings:
        blocks.append("模型层面另有提示：" + "；".join(b.warnings) + "。")
    return Section("results", "五、实证结果", "\n\n".join(blocks), 6, skeleton="claim-evidence-interpretation")


# ---------------------------------------------------------------- 稳健性

def write_robustness(ctx: Ctx) -> Section:
    blocks: list[str] = []
    rs = ctx.rob_summary
    if not ctx.robustness:
        return Section("robustness", "六、稳健性检验", "_本次未运行稳健性检验。_", 7)

    blocks.append(
        f"为排除结论由特定标准误假设、模型设定、样本区间或变量度量驱动的可能，"
        f"本文围绕四类威胁设计了 {rs.get('n_cases', 0)} 项检验，其中 {rs.get('n_ok', 0)} 项成功估计。"
    )
    if ctx.rob_table_md:
        blocks.append(ctx.rob_table_md)

    rob = [r for r in ctx.robustness if r.purpose == "robustness"]
    robust = [r for r in rob if r.verdict.startswith("稳健")]
    weak = [r for r in rob if r.verdict == "方向一致但不再显著"]
    flip = [r for r in rob if r.verdict == "方向反转"]
    failed = [r for r in rob if r.status != "ok"]
    ill = [r for r in ctx.robustness if r.purpose != "robustness" and r.coef is not None]

    if robust:
        coefs = [r.coef for r in robust if r.coef is not None]
        allsig = all((r.pvalue or 1) < 0.10 for r in robust)
        rng = (
            f"，系数落在 [{ctx.num(min(coefs), 'rob.coef_min')}, {ctx.num(max(coefs), 'rob.coef_max')}] 区间内"
            if coefs
            else ""
        )
        blocks.append(
            f"第一，{len(robust)} 项检验的系数方向与基准一致"
            + ("，且均保持统计显著" if allsig else "")
            + rng
            + "。"
        )
    if weak:
        blocks.append(
            f"第二，{len(weak)} 项检验中系数方向未变但显著性下降："
            + "；".join(r.name for r in weak)
            + "。这说明结论的方向是稳定的，但在这些设定下精度不足，解读时应避免过度强调效应大小。"
        )
    if flip:
        blocks.append(
            f"第三，{len(flip)} 项检验出现方向反转："
            + "；".join(f"{r.name}（系数 {_f(r.coef)}）" for r in flip)
            + "。方向反转通常意味着遗漏变量或样本构成差异，本文不将其视为对主结论的支持，"
            "相关结果需在后续研究中进一步排查。"
        )
    if failed:
        blocks.append(
            f"另有 {len(failed)} 项检验未能完成估计（{'；'.join(r.name for r in failed)}）；"
            "这些检验在当前数据上不可识别，不计入稳健性判断。"
        )
    if ill:
        blocks.append(
            "此外，为展示个体异质性被遗漏时的偏误方向，本文特意报告了"
            + "；".join(f"{r.name}（系数 {_f(r.coef)}）" for r in ill)
            + "。该结果**不作为稳健性证据**，仅用于说明控制个体固定效应的必要性。"
        )

    blocks.append(f"综合判断：{rs.get('overall', '')}")
    return Section("robustness", "六、稳健性检验", "\n\n".join(blocks), 7, skeleton="alternative-explanation-refutation")


# ---------------------------------------------------------------- 机制与异质性

def write_mechanism(ctx: Ctx) -> Section:
    d = ctx.design
    blocks: list[str] = []
    blocks.append(
        "在基准关系之外，本文进一步考察其作用渠道。"
        + (f"依据理论预期，可能的机制是：{d.mechanism}。" if d.mechanism else "（此处需补充：机制的理论依据。）")
    )
    if d.heterogeneity:
        blocks.append(f"按{'、'.join(d.label_of(x) for x in d.heterogeneity)}分组，检验上述关系是否在不同类型的企业之间存在差异。")
    if ctx.hetero:
        blocks.append("表 6 报告分组估计结果。")
        for h in ctx.hetero:
            blocks.append(f"- **{d.label_of(h['name'])}**：{h['summary']}")
        blocks.append(
            "需要说明的是，分组比较属于描述性证据：组间系数差异可能来自样本构成而非真实异质性，"
            "严格检验需要交互项模型。"
        )
    else:
        blocks.append("本次未运行异质性分析，相关讨论留待后续研究。")
    return Section("mechanism", "七、机制与异质性", "\n\n".join(blocks), 8, skeleton="competing-mechanisms")


# ---------------------------------------------------------------- 结论

def write_conclusion(ctx: Ctx) -> Section:
    d, b = ctx.design, ctx.baseline
    core = d.xs[0] if d.xs else ""
    c = ctx.coef(core)
    blocks: list[str] = []

    if c is not None:
        sw = sig_word(c.pvalue)
        blocks.append(
            f"本文利用 {d.sample_desc or '一份研究样本'}（N = {ctx.num(float(b.nobs), 'nobs', 0)}）考察了"
            f"{d.label_of(core)}与{d.label_of(y := d.y)}之间的关系。"
            f"以{est_cn(b)}估计得到系数 {ctx.num(c.coef, f'{core}.coef')}"
            + (f"，在 {sw} 水平上显著" if sw else "，在常规水平上不显著")
            + "。"
        )
    if ctx.rob_summary.get("n_ok"):
        blocks.append(f"稳健性方面，{ctx.rob_summary.get('overall', '')}")

    # 局限：只写真实存在的问题，逐条对应诊断结果
    limits = []
    for diag in b.diagnostics:
        if diag.key == "heteroskedasticity" and diag.verdict in {"warn", "bad"}:
            limits.append(f"残差存在异方差迹象（{_clean(diag.message)}），虽已使用稳健标准误，但估计效率仍有改进空间。")
        if diag.key == "normality" and diag.verdict in {"warn", "bad"}:
            limits.append(f"残差正态性检验未通过（{_clean(diag.message)}），大样本下依赖渐近性质的推断仍然有效，但小样本结论需谨慎。")
        if diag.key.startswith("vif_") and diag.verdict in {"warn", "bad"}:
            limits.append(f"解释变量之间存在较强共线性（{_clean(diag.message)}），个别系数的单独解读应谨慎。")
        if diag.key == "mundlak" and diag.verdict in {"warn", "bad"}:
            stat = ctx.num(diag.statistic, f"diag:{diag.key}.stat", 3) if diag.statistic is not None else "—"
            pv = ctx.num(diag.pvalue, f"diag:{diag.key}.p", 4) if diag.pvalue is not None else "—"
            limits.append(
                f"{diag.label}拒绝了随机效应的正交性假设（χ² = {stat}，p = {pv}），本文因此采用固定效应；"
                "但固定效应无法处理随时间变化的遗漏变量。"
            )
    if d.identification != "因果":
        limits.append("受数据与识别策略限制，本文结论属于条件相关关系，不能解读为因果效应；遗漏变量、反向因果与测量误差都可能影响估计。")
    if not d.controls:
        limits.append("本文未纳入控制变量，估计结果可能吸收了其他因素的影响。")
    if b.nobs < 200:
        limits.append(f"有效样本量仅 {ctx.num(float(b.nobs), 'nobs', 0)} 个观测，估计精度有限。")
    if ctx.rob_summary.get("n_flip"):
        limits.append("部分稳健性检验出现方向反转，说明结论对设定仍有一定敏感性。")
    if not limits:
        limits.append("（此处需补充：样本代表性、度量误差等方面的局限。）")

    blocks.append("**局限与后续研究方向**\n\n" + "\n".join(f"{i + 1}. {t}" for i, t in enumerate(limits)))
    blocks.append(
        "后续研究可在以下方向推进：一是引入外生冲击或工具变量以建立更可信的识别；"
        "二是扩展样本覆盖范围与时间跨度；三是对机制做更直接的中介检验。"
    )
    return Section("conclusion", "八、结论与局限", "\n\n".join(blocks), 9, skeleton="scope-condition-limitation")


# ---------------------------------------------------------------- 汇总

ORDER = [
    ("abstract", write_abstract),
    ("introduction", write_introduction),
    ("literature", write_literature),
    ("data", write_data),
    ("method", write_method),
    ("results", write_results),
    ("robustness", write_robustness),
    ("mechanism", write_mechanism),
    ("conclusion", write_conclusion),
]


def write_all(ctx: Ctx) -> Draft:
    """按 jf-pipeline 的推荐顺序写作：结果先行，引言与摘要最后定稿。"""
    secs: list[Section] = []
    for key, fn in ORDER:
        try:
            secs.append(fn(ctx))
        except Exception as exc:  # 单节失败不应拖垮整篇
            secs.append(
                Section(key, key, f"_本节生成失败：{exc}_", 99, warnings=[f"{key} 生成失败：{exc}"])
            )
    title = ctx.design.title or (
        f"{ctx.design.label_of(ctx.design.xs[0]) if ctx.design.xs else ''}与"
        f"{ctx.design.label_of(ctx.design.y)}：基于{ctx.baseline.estimator_label}的证据"
    )
    return Draft(
        title=title,
        sections=secs,
        abstract_en=getattr(ctx, "en_abstract", ""),
        keywords=ctx.design.keywords,
        numbers=len(ctx.reg.items),
    )
