"""教学链：路由 → 接地 → 讲解 → 追问 → 记录。

这一层不产生任何数字。所有统计结论都来自 finmetrics 的结构化结果。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from finmetrics.schema import EstimateResult, ModelSpec
from learning import store
from tutor import knowledge, llm, materials, misconceptions
from tutor.prompts import RESULT_SYSTEM, TUTOR_SYSTEM

LEVELS = ("初级", "中级", "高级")

_EMPIRICAL_HINTS = ("跑", "回归", "估计", "模型", "系数", "固定效应", "随机效应", "ols", "面板", "标准误", "结果", "解读")
_CONCEPT_HINTS = ("什么是", "为什么", "区别", "怎么理解", "推导", "含义", "意思", "解释一下", "原理")


@dataclass
class TutorReply:
    intent: str
    answer: str
    level: str = "中级"
    probe: str = ""
    misconceptions: list[dict] = field(default_factory=list)
    citations: list[dict] = field(default_factory=list)
    concepts: list[dict] = field(default_factory=list)
    next_actions: list[str] = field(default_factory=list)
    mode: str = "offline"
    error: str = ""


def infer_level(text: str, fallback: str = "中级", mastery: float | None = None) -> str:
    """定讲解难度：显式声明 > 这个知识点的历史掌握度 > 默认。

    只看当前这句话是不够的——同一个学生第一次答错、第二次再问同一个概念，
    讲法不该一模一样。掌握度来自答题证据，不是聊天次数。
    """
    if any(k in text for k in ("大一", "大二", "刚学", "初学", "零基础", "没学过", "简单说", "通俗")):
        return "初级"
    if any(k in text for k in ("硕士", "博士", "论文", "识别策略", "稳健性", "高阶", "深入", "证明")):
        return "高级"
    if mastery is None or fallback not in LEVELS:
        return fallback
    i = LEVELS.index(fallback)
    if mastery < 0.4:
        return LEVELS[max(0, i - 1)]
    if mastery > 0.75:
        return LEVELS[min(len(LEVELS) - 1, i + 1)]
    return fallback


def route(message: str, *, has_run: bool, has_dataset: bool, concept_hits: list) -> str:
    m = message.lower()
    if has_run and any(k in m for k in ("结果", "系数", "解读", "解释", "这张表", "显著", "怎么样")):
        return "result"
    if any(k in m for k in _EMPIRICAL_HINTS) and (has_dataset or any(k in m for k in ("跑", "估计"))):
        return "empirical"
    if concept_hits:
        return "concept"
    if any(k in m for k in _CONCEPT_HINTS):
        return "concept"
    return "general"


def _fmt_pct(x: float | None) -> str:
    return "—" if x is None else f"{x:.3f}"


def explain_result(res: EstimateResult, spec: ModelSpec | None = None) -> str:
    """把结构化结果翻译成人话。数字全部来自 res，不重算、不推测。"""
    out: list[str] = []
    out.append("### 这个模型在估什么")
    out.append(
        f"{res.estimator_label}，样本 {res.nobs} 条"
        + (f"，{res.n_entities} 个个体 × {res.n_periods} 个时期" if res.n_entities else "")
        + f"。设定为 `{res.formula}`。"
    )

    out.append("")
    out.append("### 系数怎么读")
    body = [p for p in res.params if p.name not in ("const", "Intercept")]
    if not body:
        out.append("模型里没有解释变量，无法解读。")
    for p in body:
        direction = "正" if p.coef > 0 else "负"
        if p.pvalue < 0.01:
            sig = "在 1% 水平上显著"
        elif p.pvalue < 0.05:
            sig = "在 5% 水平上显著"
        elif p.pvalue < 0.1:
            sig = "只在 10% 水平上边缘显著"
        else:
            sig = "在常规水平上不显著"
        out.append(
            f"- **{p.name}**：系数 {p.coef:.4f}（{sig}，p={p.pvalue:.4f}，"
            f"95% 区间 [{p.ci_low:.4f}, {p.ci_high:.4f}]）。"
            f"在其他变量不变时，{p.name} 每上升 1 个单位，被解释变量平均{direction}向变动约 {abs(p.coef):.4f} 个单位。"
        )

    out.append("")
    out.append("### 拟合与诊断")
    if res.model == "panel_fe" and res.r2_within is not None:
        out.append(f"- 组内 R² = {res.r2_within:.4f}：固定效应模型应看这个，它衡量「个体内部变异」被解释了多少。")
    elif res.r2 is not None:
        out.append(f"- R² = {res.r2:.4f}" + (f"，调整 R² = {res.r2_adj:.4f}" if res.r2_adj is not None else "") + "。")
    warns = [d for d in res.diagnostics if d.verdict in ("warn", "bad")]
    if warns:
        for d in warns[:4]:
            out.append(f"- **{d.label}**：{d.message}")
    else:
        out.append("- 主要诊断项没有报警，但这不等于模型设定正确。")

    out.append("")
    out.append("### 这个结果不能支持的三件事")
    out.append("1. 不能直接说因果。除非你有明确的识别策略（随机化、外生冲击、IV、DID），否则系数只是条件相关。")
    out.append("2. 不能说「效应很大」。显著性讲的是证据强度，效应大小要看系数和置信区间。")
    out.append("3. 不能外推到样本之外。样本筛选规则变了，系数可能就变了。")
    return "\n".join(out)


CRITIQUE_SYSTEM = """你是金融计量助教。学生刚跑完一个回归，先写下了自己的解读。你要**逐条评价**，不要重讲一遍。

输出结构（markdown 小标题）：
1. **对的地方**：指出哪句话成立、依据是什么。
2. **不准确的地方**：错在哪，给正确说法。
3. **漏掉的**：学生没提但必须提的（识别边界、诊断问题、经济意义）。
4. 最后一句：给一个更小的检查问题。

规则：数字只能引用给定结果，禁止编造；不要重复完整解读；不超过 400 字。"""


def _critique_offline(result: EstimateResult, critique: dict) -> str:
    """模型不可用时的评价：只讲能由结果直接判定的事实。"""
    core = next((p for p in result.params if p.name.lower() not in {"const", "intercept"}), None)
    warns = [d for d in result.diagnostics if d.verdict in {"warn", "bad"}]
    kind = critique.get("kind", "")
    blocks = ["### 对的地方\n你愿意先写下自己的判断，这一步比看讲解有用得多。"]
    if core:
        sig = "显著" if core.pvalue < 0.05 else "不显著"
        blocks.append(
            f"### 需要核对的事实\n核心系数 {core.name} = {core.coef:.4f}，"
            f"p = {core.pvalue:.4f}（{sig}）。如果你的解读里出现了别的数字，那是不成立的。"
        )
    if kind == "因果":
        blocks.append(
            "### 不准确的地方\n你判断为因果关系。但本模型只做了条件相关："
            "固定效应挡不住随时间变化的遗漏变量与反向因果，"
            "要主张因果必须另给识别策略（IV / DID / 断点等）。"
        )
    elif warns:
        blocks.append(
            "### 漏掉的\n诊断里有需要交代的问题："
            + "；".join(f"{w.label}——{w.message}" for w in warns)
            + "。这些会影响结论能说多满。"
        )
    else:
        blocks.append("### 漏掉的\n没有报警不等于设定正确：还要说明为什么这些控制变量足够、结论的适用边界在哪。")
    blocks.append("### 再确认一下\n如果审稿人问「凭什么说是因果」，你的回答是什么？")
    return "\n\n".join(blocks)


REMEDY_FOCUS = {
    "conceptual": ("概念理解", "definition", "intuition"),
    "mathematical": ("数学理解", "formula", "assumptions"),
    "application": ("模型应用", "assumptions", "pitfalls"),
    "judgment": ("研究判断", "pitfalls", "assumptions"),
}


def remedy_reply(remedy: dict, level: str = "中级") -> str:
    """把「练习答错了」变成一次有针对性的讲解。

    不讲整章，只讲三件事：这道题考哪个维度、你错在哪一类、这一维的核心是什么。
    """
    key = remedy.get("concept", "")
    dim = remedy.get("dimension", "conceptual")
    mis_key = remedy.get("misconception") or ""
    concept = knowledge.get(key)
    if concept is None:
        return "这道题对应的知识点我这边没有找到，换个说法再问我一次？"

    dim_label, field_a, field_b = REMEDY_FOCUS.get(dim, REMEDY_FOCUS["conceptual"])
    blocks = [f"### 你卡在哪\n这道题考的是「{concept.name} / {dim_label}」——不是记住定义，而是{_focus_sentence(dim)}。"]

    m = misconceptions.by_key(mis_key) if mis_key else None
    if m:
        blocks.append(
            f"### 你命中的误解\n**{m.title}**\n\n"
            f"你倾向于认为：{m.belief}\n\n"
            f"问题在于：{m.why_wrong}"
        )

    core = []
    for field in (field_a, field_b):
        val = getattr(concept, field, "")
        if isinstance(val, (list, tuple)):
            val = "\n".join(f"- {x}" for x in val)
        if val:
            label = {"definition": "定义", "intuition": "直觉", "formula": "公式", "assumptions": "前提", "pitfalls": "常见坑"}[field]
            core.append(f"**{label}**：\n{val}" if "\n" in str(val) else f"**{label}**：{val}")
    if core:
        blocks.append("### 这一维的核心\n" + "\n\n".join(core))

    if m and m.fix:
        blocks.append(f"### 怎么补\n{m.fix}")

    probe = m.probe if m else {
        "conceptual": f"用你自己的话讲一遍：{concept.name}到底在度量什么？",
        "mathematical": "把公式里的每个符号，对应到你手上数据的一个具体变量——你能对上几个？",
        "application": "举一个「这个模型不该用」的具体场景，说明为什么。",
        "judgment": "如果审稿人问「凭什么说是因果」，你的回答是什么？",
    }[dim]
    blocks.append(f"### 再确认一下\n{probe}")
    return "\n\n".join(blocks)


def _focus_sentence(dim: str) -> str:
    return {
        "conceptual": "说清这个量在度量什么",
        "mathematical": "把公式算对、并知道每个符号对应什么",
        "application": "判断它在你手上这份数据里该不该用",
        "judgment": "判断结论能说到什么程度",
    }.get(dim, "把基本概念说清楚")


def layered_concept(concept: knowledge.Concept, level: str) -> str:
    out: list[str] = []
    out.append(f"### {concept.name}")
    out.append(concept.definition)
    out.append("")
    out.append("### 直觉")
    out.append(concept.intuition)
    if level in ("中级", "高级") and concept.formula:
        out.append("")
        out.append("### 形式")
        out.append(f"$${concept.formula}$$")
    if level in ("中级", "高级") and concept.assumptions:
        out.append("")
        out.append("### 成立条件")
        out.extend(f"- {a}" for a in concept.assumptions)
    if concept.pitfalls:
        out.append("")
        out.append("### 最容易踩的坑")
        out.extend(f"- {p}" for p in concept.pitfalls)
    if level == "高级" and concept.related:
        rel = [knowledge.get(k) for k in concept.related if knowledge.get(k)]
        if rel:
            out.append("")
            out.append("### 边界与相邻概念")
            out.append("、".join(c.name for c in rel) + "。真正理解一个概念，标准是能说清它和这些概念的边界在哪。")
    if concept.prerequisites:
        pre = [knowledge.get(k) for k in concept.prerequisites if knowledge.get(k)]
        if pre:
            out.append("")
            out.append("### 需要的先修")
            out.append("、".join(c.name for c in pre) + "。如果这里没把握，先补这一段。")
    return "\n".join(out)


MATERIAL_SYSTEM = """你在按学生自己课件的讲法回答。

规则：
1. 只使用给出的课件摘录，不要引入摘录之外的公式、定义或结论。
2. 摘录不足以回答时，直接说「课件这一段没展开」，并指出还缺哪部分。
3. 说明内容来自哪个文件。
4. 中文，300 字以内，不要客套话。"""


def _strong_cites(cites: list[dict], min_score: float = 9.0) -> bool:
    """课件里是否真的讲到了这个问题。阈值按 BM25 分数经验取值。"""
    return bool(cites) and float(cites[0].get("score", 0)) >= min_score


def _from_materials(message: str, cites: list[dict]) -> tuple[str, str, str | None]:
    """没有知识节点时，用课件原文回答——这正是 RAG 在课程场景的价值。"""
    block = "\n\n".join(f"《{c['filename']}》\n{c['text'][:420]}" for c in cites[:3])
    offline = (
        "### 你课件里的相关内容\n"
        + "\n".join(f"- 《{c['filename']}》：{c['text'][:170].strip()}…" for c in cites[:2])
        + "\n\n### 怎么用\n"
        "先把它对应到你的数据：结果变量、解释变量、样本期分别是哪一列。"
        "课件没展开的推导或代码我不替你补——可以继续问具体是哪一步。"
    )
    return _try_llm(MATERIAL_SYSTEM, f"学生的问题：{message}\n\n课件摘录：\n{block}", offline)


EMPIRICAL_SYSTEM = """你是金融计量助教。学生问「怎么做某个实证分析」，你要直接给方案，不要用反问开场。

输出结构（用 Markdown 小标题，不要写客套话）：
1. **这个问题的计量形式**：被解释变量、核心解释变量、控制变量分别是什么，一句话说明为什么。
2. **模型与设定**：用 OLS / 面板 FE / RE / IV 中的哪个，固定效应加在哪一层，标准误怎么选，各给一句理由。
3. **三个必须先查的东西**：数据结构（能否构成面板）、变量的组内变异、可能的遗漏变量。
4. **做完之后看什么**：不只看显著性，还要看经济意义和识别边界。

规则：不要编造数字；不确定的就说需要看数据；全文控制在 400 字以内。"""


def empirical_guide(message: str, dataset_id: str | None = None) -> tuple[str, str, str | None]:
    """没有现成结果时给出的实操方案（不是反问）。"""
    offline = (
        "### 这个问题的计量形式\n"
        "先把它拆成：被解释变量（你要解释的结果）、核心解释变量（你关心的那个原因）、"
        "控制变量（同时影响两者的其他因素）。三者各自对应数据里的哪一列，必须写下来。\n\n"
        "### 模型与设定\n"
        "- 数据有「个体 × 时间」结构 → 用面板固定效应，个体固定效应吸收不随时间变化的异质性。\n"
        "- 只有横截面 → 用 OLS，并说明为什么没有个体效应问题。\n"
        "- 核心变量几乎不随时间变化 → 固定效应会把它吸收，改用随机效应或组间估计量。\n"
        "- 标准误按误差相关的最小层级聚类，企业面板通常按企业聚类。\n\n"
        "### 三个必须先查的东西\n"
        "1. 数据结构能不能构成面板（个体—时间组合是否唯一）。\n"
        "2. 核心变量的组内变异占比——太低说明固定效应下几乎没有信息量。\n"
        "3. 有没有随时间变化的遗漏变量（政策、行情），固定效应挡不住这类冲击。\n\n"
        "### 做完之后看什么\n"
        "系数方向与大小、经济意义（每上升一个标准差影响多少）、以及这个结论能不能说成因果。"
    )
    if dataset_id:
        offline += "\n\n> 你已上传数据，可以直接在「计量」页按上面的设定跑一次，我把结果逐项解释。"
    return _try_llm(EMPIRICAL_SYSTEM, message, offline)


def _clarify(dataset_id: str | None) -> str:
    out = ["### 先确认几件事，再动手", ""]
    if not dataset_id:
        out.append("1. **数据在哪**：请先上传 CSV / Excel / DTA。没有数据我只能讲方法，不能给结论。")
    else:
        out.append("1. **数据已就位**，但还需要确认模型设定。")
    out += [
        "2. **你想解释谁**：被解释变量是哪一个？它在你脑子里的经济含义是什么？",
        "3. **核心解释变量是哪个**：哪一个系数是你真正关心的？其余都是控制变量。",
        "4. **数据结构**：是同一批公司多年的面板，还是某一年的横截面？",
        "5. **最担心的混淆因素**：有什么东西既影响 x 又影响 y？它随时间变不变？",
        "",
        "把这五个问题回答完，我会给出候选模型、每个模型的适用条件，以及需要你确认的设定。"
        "**我不会替你决定用哪个模型**——那是研究设计的一部分，得你自己说得出来理由。",
    ]
    return "\n".join(out)


def _context_block(
    message: str,
    concepts: list,
    cites: list[dict],
    mis: list[dict],
    result: EstimateResult | None,
    level: str,
) -> str:
    parts = [f"【学生问题】\n{message}", f"\n【学生水平】{level}"]
    if concepts:
        blocks = []
        for c, _ in concepts:
            blocks.append(
                f"- {c.name}：{c.definition}\n  直觉：{c.intuition}\n  常见坑：{'；'.join(c.pitfalls[:2])}"
            )
        parts.append("\n【知识锚点】（讲解必须与这里一致，不要引入冲突说法）\n" + "\n".join(blocks))
    if cites:
        blocks = [f"[{i+1}] 来自《{c['filename']}》：{c['text'][:300]}" for i, c in enumerate(cites)]
        parts.append("\n【学生自己的课程材料】（优先按这里的讲法）\n" + "\n".join(blocks))
    if mis:
        blocks = [
            f"- {h['title']}：学生似乎相信「{h['belief']}」。正确认识是：{h['why_wrong']}"
            for h in mis
        ]
        parts.append(
            "\n【误解诊断】\n"
            + "\n".join(blocks)
            + "\n要求：先用一个具体情境的追问让他自己发现矛盾，不要直接纠正。"
        )
    if result is not None:
        rows = "\n".join(
            f"  {p.name}: coef={p.coef:.6f}, se={p.se:.6f}, t={p.tstat:.4f}, p={p.pvalue:.6f}, "
            f"ci=[{p.ci_low:.6f}, {p.ci_high:.6f}]"
            for p in result.params
        )
        diags = "\n".join(f"  {d.label}: {d.message}" for d in result.diagnostics if d.verdict in ("warn", "bad"))
        parts.append(
            "\n【估计结果】（唯一允许引用的数字来源）\n"
            f"模型：{result.estimator_label}\n设定：{result.formula}\nN={result.nobs}\n"
            f"R2={_fmt_pct(result.r2)}, within={_fmt_pct(result.r2_within)}\n系数：\n{rows}\n"
            + (f"诊断：\n{diags}" if diags else "诊断：无报警")
        )
    parts.append(
        "\n【输出格式】\n用 markdown，最后单独一行以「**检查一下**：」开头提出一个检验理解的问题。"
        "全文不超过 500 字。不要复述本提示。"
    )
    return "\n".join(parts)


def _is_se_comparison(message: str) -> bool:
    """「稳健 vs 普通 vs 聚类标准误」是一组比较题，不该被路由成「异方差」单点讲解。"""
    m = message.lower()
    if "标准误" not in m:
        return False
    asks = any(k in m for k in ("区别", "不同", "哪个", "该用", "怎么选", "选哪", "对比", "vs"))
    kinds = sum(1 for k in ("稳健", "普通", "常规", "聚类", "hc1", "white") if k in m)
    return asks and kinds >= 1


def _se_comparison_answer() -> str:
    return "\n".join(
        [
            "### 先说结论",
            "三种标准误的系数点估计完全一样，差别只在标准误、t 值和显著性。"
            "不是「哪个更高级」，而是「你允许误差怎么相关」。",
            "",
            "### 三种假设",
            "- **普通（nonrobust）**：同方差、无自相关。教科书默认；企业面板里几乎不成立。",
            "- **稳健（HC1）**：允许异方差，但不处理同一企业内部的误差相关。横截面常用。",
            "- **聚类（cluster）**：允许同一簇内误差相关。企业面板通常按企业聚类。",
            "",
            "### 你的论文怎么选",
            "1. 有重复观测（同一企业多年）→ 按企业聚类，这是误差相关的最小层级。",
            "2. 纯横截面、担心异方差 → HC1。",
            "3. 同一张表里不要混用不同标准误；也不要「哪个显著用哪个」。",
            "",
            "### 边界",
            "聚类数少于 30–50 时，聚类标准误本身会偏小；这时要在文中说明，"
            "并考虑 wild cluster bootstrap（本工具暂不支持）。",
        ]
    )


def respond(
    message: str,
    *,
    dataset_id: str | None = None,
    result: EstimateResult | None = None,
    spec: ModelSpec | None = None,
    level: str | None = None,
    history: list[dict] | None = None,
    remedy: dict | None = None,
    critique: dict | None = None,
) -> TutorReply:
    message = (message or "").strip()
    if not message and not remedy and not critique:
        return TutorReply(intent="general", answer="先说说你卡在哪一步？", probe="")

    mis = misconceptions.detect(message)
    concept_hits = knowledge.match_concepts(message)
    cites = materials.search(message, k=3)
    # 命中知识点时按这个点的掌握度定难度；没命中就按默认
    mastery = store.topic_mastery(concept_hits[0][0].key) if concept_hits else None
    level = level or infer_level(message, mastery=mastery)
    intent = route(message, has_run=result is not None, has_dataset=bool(dataset_id), concept_hits=concept_hits)

    reply = TutorReply(
        intent=intent,
        answer="",
        level=level,
        misconceptions=mis,
        citations=[{"filename": c["filename"], "text": c["text"][:220], "score": c["score"]} for c in cites],
        concepts=[{"key": c.key, "name": c.name} for c, _ in concept_hits],
    )

    # 标准误的选择是一组「比较题」：命中「异方差」会答偏，优先给三种口径的对照。
    if _is_se_comparison(message) and result is None:
        reply.intent = "concept"
        reply.answer = _se_comparison_answer()
        reply.mode = "offline"
        reply.probe = ""
        reply.concepts = [
            {"key": c.key, "name": c.name}
            for c in (knowledge.get("se"), knowledge.get("hetero"))
            if c is not None
        ]
        reply.next_actions = [
            "在计量页把标准误从「普通」换成「稳健（HC1）」，对比标准误变化",
            "面板数据再按企业聚类，观察聚类数对显著性的影响",
        ]
        _persist(message, reply)
        return reply

    # 课件里查得到、但知识节点里没有的主题：按老师的讲法回答，而不是拒答
    if not concept_hits and result is None and _strong_cites(cites):
        reply.answer, reply.mode, reply.error = _from_materials(message, cites)
        reply.intent = "material"
        reply.probe = ""
        reply.next_actions = [
            "把课件这一页对应到你的数据：结果变量、解释变量、样本期",
            "课件没讲清的地方，指出具体是哪一句",
        ]
        _persist(message, reply)
        return reply

    # 实证类问题但没有现成结果：直接给可执行的方案，不反问。
    # 但若已经命中了具体知识点，就交给下面的概念讲解——那里既有知识节点又有课件对照，
    # 比通用模板有用得多。
    if intent == "empirical" and result is None and not spec and not concept_hits:
        reply.answer, reply.mode, reply.error = empirical_guide(message, dataset_id)
        reply.next_actions = ["上传数据并在「计量」页跑一次", "把结果贴回来，我逐项解释"]
        _persist(message, reply)
        return reply

    # 学生先写自己的解读 → 助教逐条评价，而不是重讲一遍
    if result is not None and critique:
        answer, mode, err = _try_llm(
            CRITIQUE_SYSTEM,
            _context_block(
                f"学生的解读：{critique.get('view', '')}\n"
                f"学生判断的关系类型：{critique.get('kind', '')}\n"
                f"学生认为最值得担心的诊断：{critique.get('diag', '') or '（没填）'}",
                concept_hits, cites, mis, result, level,
            ),
            _critique_offline(result, critique),
        )
        reply.answer, reply.mode, reply.error = answer, mode, err
        reply.intent = "critique"
        reply.probe = ""
        reply.next_actions = ["去练习页做一道同知识点的题", "换稳健标准误再跑一次看结论是否变化"]
        _persist(message or "（结果解读）", reply, result)
        return reply

    # 有真实结果时优先用结果解读（数字必须来自计算）
    if result is not None and intent in ("result", "empirical"):
        offline = explain_result(result, spec)
        reply.answer, reply.mode, reply.error = _try_llm(
            RESULT_SYSTEM, _context_block(message, concept_hits, cites, mis, result, level), offline
        )
        reply.probe = ""  # 助手模式：不反问
        reply.next_actions = ["换成稳健/聚类标准误再跑一次对比", "检查被吸收变量", "用 FE 与 Pooled 的结果差异讲清楚遗漏变量偏误"]
        _persist(message, reply, result)
        return reply

    # 练习回流：带着「哪道题、哪个维度、命中什么误解」回到讲解
    if remedy:
        reply.answer = remedy_reply(remedy, level)
        reply.intent = "remedy"
        c_obj = knowledge.get(remedy.get("concept", ""))
        reply.concepts = [{"key": remedy.get("concept", ""), "name": c_obj.name if c_obj else remedy.get("concept", "")}]
        reply.next_actions = ["做一道同维度的题确认", "换一个维度继续练"]
        _persist(message, reply)
        return reply

    # 概念讲解
    if concept_hits:
        c = concept_hits[0][0]
        reply.intent = "concept"   # 命中了知识点，就不该再标成「实证类」
        offline = layered_concept(c, level)
        if cites:
            offline += "\n\n### 你课件里的说法\n" + "\n".join(
                f"- 《{x['filename']}》：{x['text'][:160]}…" for x in cites[:2]
            )
        if mis:
            offline = _mis_note(mis) + "\n\n" + offline
        reply.answer, reply.mode, reply.error = _try_llm(
            TUTOR_SYSTEM, _context_block(message, concept_hits, cites, mis, None, level), offline
        )
        reply.probe = ""  # 助手模式：不反问
        reply.next_actions = _next_actions(c)
        _persist(message, reply)
        return reply

    # 兜底
    offline = (
        "我没能把这个问题和具体的计量概念对上。为了不给你编内容，我先不展开。\n\n"
        "你可以补充一句：\n"
        "- 你想解决的是**理解**问题（某个概念、某个公式），还是**操作**问题（有数据要跑模型）？\n"
        "- 如果是理解问题，直接说概念名，比如「异方差为什么只影响标准误」。\n"
        "- 如果是操作问题，先说数据长什么样、你想解释哪个变量。"
    )
    reply.answer, reply.mode, reply.error = _try_llm(
        TUTOR_SYSTEM, _context_block(message, concept_hits, cites, mis, None, level), offline
    )
    reply.probe = ""  # 助手模式：不反问
    _persist(message, reply)
    return reply


def _try_llm(system: str, context: str, fallback: str) -> tuple[str, str, str]:
    if not llm.load_config():
        return fallback, "offline", ""
    try:
        return llm.complete(system, [{"role": "user", "content": context}]), "llm", ""
    except llm.LLMError as exc:
        return fallback + f"\n\n> 模型调用失败，已回退到离线讲解：{exc}", "offline", str(exc)


def _mis_note(mis: list[dict]) -> str:
    h = mis[0]
    return (
        f"> **先停一下。** 你的表述里有一个很常见的混淆：{h['title']}。\n"
        f"> \n"
        f"> {h['probe']}\n"
        f"> \n"
        f"> 先自己想一下再看下面的内容，效果会比直接读答案好得多。"
    )


def _default_probe(c: knowledge.Concept) -> str:
    probes = {
        "fe": "如果有个冲击同时影响 x 和 y，但它随时间变化，固定效应还能处理它吗？",
        "r2": "两个模型 R² 分别是 0.85 和 0.12，你能直接说第一个更好吗？",
        "pvalue": "样本量扩大 10 倍，同一个效应会变得更显著吗？那它变大了吗？",
        "hetero": "异方差影响的是系数的期望，还是系数的方差？",
        "endogeneity": "内生性的三个来源里，固定效应能处理哪一个？",
    }
    return probes.get(c.key, f"用自己的话说一遍：{c.name}在什么情况下会失效？")


def _next_actions(c: knowledge.Concept) -> list[str]:
    acts = []
    if c.prerequisites:
        pre = [knowledge.get(k) for k in c.prerequisites if knowledge.get(k)]
        acts.append("补先修：" + "、".join(p.name for p in pre))
    if c.related:
        rel = [knowledge.get(k) for k in c.related if knowledge.get(k)]
        acts.append("对比学习：" + "、".join(r.name for r in rel))
    acts.append("找一个反例：什么数据会让这个结论失效？")
    return acts


def _persist(message: str, reply: TutorReply, result: EstimateResult | None = None) -> None:
    try:
        store.init_db()
        store.log_message("user", message, reply.intent)
        store.log_message("assistant", reply.answer, reply.intent)
        for h in reply.misconceptions:
            store.log_misconception(h["key"], h["topic"])
        # 讲解只说明「看过」，不构成掌握证据；掌握度只由练习判分推进（见 tutor/practice.py）
    except Exception:
        pass
