"""研究问题驱动的数据方案：问题 → 变量需求 → 与项目数据匹配 → 可行路径。

这一层只做三件事，每件都尽量少做判断：
  1. 把问题拆成「角色需求」（被解释变量 / 核心解释变量 / 控制 / 面板键 / 机制 / 异质性 / 识别）
  2. 拿项目里已有的列去对，给出 已有 / 部分可用 / 缺失
  3. 按缺口生成几条能走的路，每条写清「能回答什么、要补什么、代价」

三条自我约束：
- 不代拟研究问题，只做变量映射；
- 机制 / 异质性 / 识别三类只标「待拆解」，不假装已经想清楚；
- 结论只给三档（能 / 部分 / 不能）+ 一句人话，不给百分比分数。
"""

from __future__ import annotations

import re

from finmetrics import roles as rolemod
from tutor import channels, needs_advice, variable_advice

# 问题里的连接词：左边当核心解释变量，右边当被解释变量
_SPLIT = ("是否促进", "是否影响", "是否有助", "是否", "影响", "的效应", "作用于", "对")
_VERB = re.compile(r"^(促进|影响|提高|降低|提升|抑制|推动|改善|增加|减少)")

# (key, 角色名, 分层, 没有它能不能做)
_SPEC = (
    ("y", "被解释变量", "must", "没有它就没有要解释的对象"),
    ("x", "核心解释变量", "must", "没有它，研究问题本身无法回答"),
    ("controls", "控制变量", "should", "不致命，但遗漏明显因素会让系数有偏"),
    ("entity", "个体键", "must", "没有它就只能做混合回归，用不了固定效应"),
    ("time", "时间键", "must", "没有它做不了时间固定效应，也做不了滞后"),
    ("mechanism", "机制变量", "optional", "不影响基准结论，影响的是「为什么」"),
    ("hetero", "异质性变量", "optional", "不影响基准结论，影响的是「对谁更明显」"),
    ("ident", "识别所需变量", "optional", "不影响相关性分析，决定能不能谈因果"),
)


def _split_question(q: str) -> tuple[str, str]:
    """把「A 是否影响 B」拆成 (A, B)。拆不出来就返回 ('', 整句)。"""
    q = (q or "").strip().rstrip("？?。.")
    for word in _SPLIT:
        i = q.find(word)
        if i > 0:
            left = q[:i].strip("，,、 ")
            right = _VERB.sub("", q[i + len(word):].strip("，,、 "))
            return left, right
    return "", q


def _plausible(concept: str, column: str) -> bool:
    """概念和列名有没有字面联系。用于拦「问题问数字金融、模型却给了 roa」这种硬凑。"""
    if not concept or not column:
        return False
    c, n = concept.lower(), column.lower()
    if c in n or n in c:
        return True
    grams = {c[i:i + 2] for i in range(len(c) - 1) if re.match(r"[\u4e00-\u9fff]{2}", c[i:i + 2])}
    return any(g in n for g in grams)


def _verify(concept: str, columns: list[dict], used: set[str]) -> str:
    """先用离线词表做一次「概念 → 列名」的核对；核对不到就返回空，宁可报缺失。"""
    if not concept:
        return ""
    return variable_advice._pick_column(concept, columns, used) or ""


def _evidence_text(ev: dict) -> str:
    bits = []
    if ev.get("missing_rate") is not None:
        bits.append(f"缺失 {ev['missing_rate']:.0%}")
    if ev.get("within_share") is not None:
        bits.append(f"组内变异 {ev['within_share']:.0%}")
    if ev.get("n_unique"):
        bits.append(f"{ev['n_unique']} 个取值")
    return "，".join(bits)


def build(df, profile, question: str) -> dict:
    """返回一份可直接渲染的数据方案。"""
    cand = rolemod.model_candidates(df, profile)
    full = rolemod.recommend(df, profile)
    ev = {v["name"]: v.get("evidence") or {} for v in full["variables"]}
    kinds = {v["name"]: v["kind"] for v in full["variables"]}

    x_concept, y_concept = _split_question(question)
    advice = variable_advice.suggest(
        question,
        [{"name": n, "kind": kinds.get(n, "numeric")} for n in kinds],
        cand["absorbed"],
    ) if question.strip() else {"y": "", "x": [], "controls": [], "reason": "", "mode": "none"}

    columns = [{"name": n, "kind": kinds.get(n, "numeric")} for n in kinds]
    if question.strip():
        # 概念必须能落到具体列上：先过离线词表，再过字面核对。
        # 两道都不过就报缺失——不能让模型「挑一个最像的」。
        vy = _verify(y_concept, columns, set())
        if not vy and advice.get("y") and _plausible(y_concept, advice["y"]):
            vy = advice["y"]
        vx = _verify(x_concept, columns, {vy} if vy else set())
        if not vx and advice.get("x") and _plausible(x_concept, advice["x"][0]):
            vx = advice["x"][0]
        y = vy or ""
        x = [vx] if vx else []
        guess = (advice.get("x") or [None])[0] if not vx else None
    else:
        y = cand["recommended"]["y"]
        x = (advice.get("x") or [])[:1]
        guess = None
    controls = [
        c
        for c in (advice.get("controls") or [])
        if c not in cand["absorbed"] and c != y and c not in x
    ]
    # 模型挑的控制变量可能全被过滤掉（比如只挑了组内不变的列）。
    # 这时从剩下的数值列里补，而不是直接报「缺失」——数据里有就是有。
    if len(controls) < 2:
        for c in cand["x_numeric"]:
            if c in {y, *x, *controls} or c in cand["absorbed"]:
                continue
            controls.append(c)
            if len(controls) >= 2:
                break
    controls = controls[:3]
    entity, time_col = cand["entity"], cand["time"]

    rows: list[dict] = []

    def add(key: str, want: str, found: list[str], status: str, why: str, confirm: str, if_absent: str, extra: dict | None = None):
        spec = next(s for s in _SPEC if s[0] == key)
        rows.append(
            {
                "key": key,
                "role": spec[1],
                "tier": spec[2],
                "want": want,
                "found": found,
                "status": status,
                "why": why,
                "confirm": confirm,
                "if_absent": if_absent,
                "items": [],
                "suggest": [],
                **(extra or {}),
            }
        )

    # Y
    if y:
        add(
            "y", y_concept or "被解释变量", [y], "ok",
            f"{y}：{_evidence_text(ev.get(y, {}))}",
            f"「{y_concept or y}」用 {y} 度量，是否符合你的研究设定？",
            _SPEC[0][3],
        )
    else:
        add("y", y_concept or "被解释变量", [], "missing", "数据里没有能当被解释变量的连续数值列",
            "先确认你要解释的结果变量叫什么", _SPEC[0][3])

    # X
    if x:
        add(
            "x", x_concept or "核心解释变量", x, "ok",
            f"{x[0]}：{_evidence_text(ev.get(x[0], {}))}" + ("（组内不变，固定效应会吸收）" if x[0] in cand["absorbed"] else ""),
            f"「{x_concept or x[0]}」用 {x[0]} 度量，这个代理变量够不够直接？",
            _SPEC[1][3],
        )
    else:
        add(
            "x", x_concept or "核心解释变量", [], "missing",
            "问题里的核心概念在数据列里找不到对应字段" if question.strip() else "还没有写研究问题，无法判断核心解释变量",
            f"「{x_concept}」打算用什么指标度量？" if x_concept else "先写清研究问题里的 A 是什么",
            _SPEC[1][3],
            {
                "suggest": ["地区或行业层面的同类指标", "企业层面的文本/行为代理变量"],
                "dropped_guess": guess,
            },
        )

    # 控制
    have = [c for c in controls if c in ev]
    add(
        "controls", "规模 / 杠杆 / 盈利能力等", have,
        "ok" if len(have) >= 2 else "partial" if have else "missing",
        "；".join(f"{c}：{_evidence_text(ev.get(c, {}))}" for c in have) or "没有可用作控制的数值列",
        "这些控制变量为什么该放进模型？漏掉哪个会最影响结论？",
        _SPEC[2][3],
    )

    # 面板键
    add(
        "entity", "企业 / 个体标识", [entity] if entity else [],
        "ok" if entity else "missing",
        f"识别到 {entity}，取值 {ev.get(entity, {}).get('n_unique', '—')} 个" if entity else "没有识别到个体标识列",
        "这一列能唯一区分个体吗？有没有重复编码？",
        _SPEC[3][3],
    )
    add(
        "time", "年份 / 时期", [time_col] if time_col else [],
        "ok" if time_col else "missing",
        f"识别到 {time_col}，取值 {ev.get(time_col, {}).get('n_unique', '—')} 个" if time_col else "没有识别到时间列",
        "时间列是年度还是季度？跨度够不够做固定效应？",
        _SPEC[4][3],
    )

    # 机制 / 异质性 / 识别：只出「可能」，挑不到代理变量就标「建议补充」
    # 已经被 Y / X / 控制 / 键占用的列，不能再算成机制或异质性——那是重复计数
    used = {c for c in [y, *x, *controls, entity, time_col] if c}
    extra = (
        needs_advice.suggest(
            question, {"x": x_concept, "y": y_concept}, columns, used=used, absorbed=set(cand["absorbed"])
        )
        if question.strip()
        else {k: [] for k in needs_advice.ROLES}
    )
    spec_vars = {"y": y, "x": x, "controls": controls}
    summary: dict[str, dict] = {}
    for key, want, hint in (
        ("mechanism", "融资约束 / 投资支出 / 生产率", "用于解释「为什么产生影响」，不是基准模型的必需项"),
        ("hetero", "规模 / 行业 / 所有制 / 地区", "用于比较「对谁更明显」，需要分组变量"),
        ("ident", "政策冲击 / 工具变量", "决定能不能谈因果；固定效应本身不解决内生性"),
    ):
        # 三类只到这里还不够：学生看到「融资约束」仍然不知道怎么做、缺什么。
        # channels 把每条补成「怎么做 + 字段核对 + 去哪个数据集拿」。
        items = channels.enrich(key, extra.get(key) or [], columns, spec_vars)
        have = sorted({c for it in items for c in it.get("have", [])})
        labels = [it["label"] for it in items]
        # 「能跑」和「补字段就能跑」要分开：前者有预填参数，后者还得先去拿数据
        runnable = [it for it in items if it.get("effect_kind")]
        buildable = [
            it for it in items
            if not it.get("effect_kind") and it.get("feasibility") in {"ready", "buildable"}
        ]
        summary[key] = {
            "total": len(items),
            "runnable": len(runnable),
            "buildable": len(buildable),
            "blocked": len(items) - len(runnable) - len(buildable),
            "label": channels.ROLE_LABEL[key],
        }
        add(
            key,
            "、".join(labels) or want,
            have,
            "partial" if (runnable or buildable) else ("suggest" if items else "todo"),
            "；".join(f"{it['label']}：{it['why']}" for it in items if it.get("why")) or hint,
            "这条渠道在你的研究里成立吗？有没有更直接的代理变量？"
            if items
            else "这一类需要更细的问题拆解",
            "不影响上面的相关性分析，但会影响「为什么」和「能不能谈因果」",
            {"items": items, "suggest": labels},
        )

    counts = {
        k: sum(1 for r in rows if r["status"] == k) for k in ("ok", "partial", "missing", "suggest", "todo")
    }

    # 结论：只给三档 + 一句人话
    if not y:
        level, sentence = "cannot", f"还不能回答：数据里找不到能代表「{y_concept or '结果变量'}」的列。"
    elif not x:
        level = "partial"
        base = f"能做「{y} 与现有企业特征」的条件相关分析"
        sentence = (
            f"{base}；还不能回答「{x_concept}促进{y_concept}」——核心解释变量不在项目数据里。"
            if x_concept
            else f"{base}；但还没有明确的核心解释变量。"
        )
    elif not (entity and time_col):
        level, sentence = "partial", f"能做横截面分析；缺少个体或时间标识，用不了面板固定效应。"
    else:
        level = "can"
        sentence = (
            f"可回答相关性层面：能做 {x[0]} 与 {y} 的条件相关分析（面板固定效应 + 个体聚类）。"
            "因果识别所需的变量（政策冲击 / 工具变量）还没有到位，先不要下因果结论。"
        )

    missing_x = x_concept or "核心解释变量"
    paths = [
        {
            "key": "A",
            "title": "现有数据做条件相关分析" if x else "现有数据做描述与相关分析",
            # 没有核心解释变量时，仍然能用现有企业特征和 Y 做相关——不能把这条路说成走不通
            "what": f"{x[0]} 与 {y or '结果变量'} 的条件相关" if x else f"{y or '结果变量'} 与现有企业特征的相关",
            "cost": "现在就能开始" if y else "缺被解释变量，先确认结果变量",
            "available": bool(y),
        },
        {
            "key": "B",
            "title": "加入时间固定效应" if x else "补核心解释变量后做面板研究",
            "what": (
                "在基准模型上控制年份，排除共同时间冲击"
                if x
                else f"补齐「{missing_x}」后，用面板固定效应重做"
            ),
            "cost": "现在就能开始" if x else "需补 1 类数据",
            "available": bool(y and entity and time_col),
        },
        {
            "key": "C",
            "title": "加入识别变量后再考虑因果",
            "what": "政策冲击、工具变量或其他外生变化",
            "cost": "需补 2 类数据，且要写清识别假设",
            "available": False,
        },
    ]

    return {
        "question": question,
        "concepts": {"x": x_concept, "y": y_concept},
        "needs": rows,
        "counts": counts,
        "verdict": {"level": level, "sentence": sentence},
        "paths": paths,
        # 第 4 步「采用」要用：直接可写进计量页的变量
        "variables": {"y": y, "x": x, "controls": controls, "entity": entity or "", "time": time_col or ""},
        "mode": advice.get("mode", "none"),
        "reason": advice.get("reason", ""),
        # 三类各自「几条能落地」：第 3 步顶部一句话说清，不用学生自己数
        "channels": summary,
    }
