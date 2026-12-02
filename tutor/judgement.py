"""学生判断力评分：把「写一段解释」变成四个可分别评价的能力维度。

为什么不用一个总分：一个学生可能把系数的方向和量级说得很准，
却把「显著」当成「重要」，还把相关关系说成因果。这三件事要分开评，
否则总分 60 分既不告诉他哪里弱，也不告诉老师该补什么。

四个维度对应实证结果解读的四个基本功：
  系数理解  方向 + 单位/量级
  统计判断  显著性 ≠ 经济意义
  模型判断  为什么是这个设定
  研究边界  相关 ≠ 因果

评分为规则判定（离线、可复现、可测试）：命中要素得分，不命中给具体缺什么。
规则的好处是学生能预期——同一段话每次得分一样，不会因为换了措辞忽高忽低。
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Criterion:
    key: str
    label: str
    question: str          # 这一维到底在问什么
    good: str              # 说到什么算过关


CRITERIA: tuple[Criterion, ...] = (
    Criterion("coefficient", "系数理解", "方向和量级说清楚了吗", "正负方向 + 变动量级"),
    Criterion("statistical", "统计判断", "区分了显著性和经济意义吗", "显著性判断 + 经济意义判断"),
    Criterion("model", "模型判断", "说清为什么用这个设定了吗", "模型选择 + 识别理由"),
    Criterion("boundary", "研究边界", "分清相关和因果了吗", "能推到哪 + 不能推到哪"),
)

# 每一维需要命中的两类要素：两类都中 = 1.0，中一类 = 0.5
_ELEMENTS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "coefficient": (
        ("正", "负", "上升", "下降", "提高", "降低", "增加", "减少", "抑制", "促进", "同向", "反向", "越大", "越小"),
        ("%", "百分点", "倍", "元", "单位", "幅度", "每增加", "每上升", "多少", "个点"),
    ),
    "statistical": (
        ("显著", "p值", "p 值", "p=", "p =", "p<", "p <", "统计上", "置信"),
        ("经济意义", "实际", "幅度", "多大", "重要", "值得注意", "不算大", "不算小", "可忽略", "不容忽视"),
    ),
    "model": (
        ("固定效应", "随机效应", "FE", "RE", "个体效应", "双向", "控制变量", "吸收", "聚类", "设定", "模型"),
        ("因为", "原因", "之所以", "为了", "避免", "控制住", "吸收掉", "识别", "前提", "假设"),
    ),
    "boundary": (
        ("因果", "相关", "内生", "反向", "遗漏", "识别", "工具变量", "自然实验", "外生", "同时"),
        ("不能说明", "只是", "无法", "未必", "局限", "边界", "谨慎", "不能直接", "还需要"),
    ),
}

# 说了但说偏 → 一句具体的话。按「缺的是哪一半」分别给，避免答非所问。
# (缺前一半, 缺后一半)
_ISSUE = {
    "coefficient": (
        "说了有影响，但没说是正还是负——方向是解读系数的第一步。",
        "说了方向，但没说有多大——「降低」不是结论，「每上升 1 个单位、平均变动多少」才是。",
    ),
    "statistical": (
        "只谈了影响大小，没提这个系数在统计上是否站得住——没有显著性，量级可能只是抽样噪音。",
        "把「显著」当成了「重要」——显著只说明这个系数不太可能是零，不说明影响有多大。",
    ),
    "model": (
        "说了用哪个模型，但没说为什么——模型选择本身就是一个需要辩护的决定。",
        "说了理由，但没落到具体设定上——要指出是这个设定里的哪个部分挡住了哪种威胁。",
    ),
    "boundary": (
        "只说了结果，没说这个结果能推到哪——结论的适用范围也是结论的一部分。",
        "把相关关系说成了因果关系——固定效应只能吸收不随时间变化的差异，不能自动解决内生性。",
    ),
}


def _hit(text: str, words: tuple[str, ...]) -> bool:
    return any(w in text for w in words)


def evaluate(text: str, ctx: dict | None = None) -> dict:
    """给一段学生写的解读打分。ctx 只用来生成具体提示，不参与判定。"""
    ctx = ctx or {}
    raw = (text or "").strip()
    low = raw.lower()

    rows = []
    for c in CRITERIA:
        first, second = _ELEMENTS[c.key]
        a, b = _hit(low, first), _hit(low, second)
        score = 1.0 if (a and b) else 0.5 if (a or b) else 0.0
        if score == 1.0:
            comment = "这一维说清了。"
        elif score == 0.5:
            comment = "只说到一半：" + ("缺了方向和量级中的一项。" if c.key == "coefficient" else f"「{c.good}」只做到一半。")
        else:
            comment = f"没有涉及——需要{c.good}。"
        rows.append(
            {
                "key": c.key,
                "label": c.label,
                "question": c.question,
                "score": score,
                "comment": comment,
                "missing": [w for w, ok in ((first, a), (second, b)) if not ok][:2] if score < 1.0 else [],
                # 记下缺的是哪一半，评语才能说对
                "miss_first": not a,
                "miss_second": a and not b,
            }
        )

    # 太短的答案不给高分：一句话覆盖不了四个维度，这是事实而不是惩罚
    if len(raw) < 20:
        for r in rows:
            r["score"] = min(r["score"], 0.5)

    overall = round(sum(r["score"] for r in rows) / len(rows), 3)
    # 「主要问题」要指误区，不是遗漏：0 分只说明没提到，列表里已经写清了；
    # 说了但说偏（0.5）才是需要当场纠正的认知错误。
    partial = [r for r in rows if r["score"] == 0.5]
    blanks = [r for r in rows if r["score"] == 0.0]
    weakest = (partial or blanks or [None])[0]

    hint = ""
    coef, p, label = ctx.get("coef"), ctx.get("p"), ctx.get("label") or "当前模型"
    if coef is not None and ctx.get("x"):
        hint = (
            f"参考：{label} 下 {ctx['x']} 的系数是 {coef:.4f}"
            + (f"（p = {p:.4f}）" if isinstance(p, float) else "")
            + f"。要说清它意味着「{ctx['x']} 每变动 1 个单位，{ctx.get('y', '被解释变量')} 平均变动 {coef:.4f} 个单位」。"
        )

    return {
        "criteria": rows,
        "overall": overall,
        "level": "需要加强" if overall < 0.4 else "基本到位" if overall < 0.75 else "比较完整",
        "main_issue": (
            _ISSUE[weakest["key"]][0 if weakest["miss_first"] else 1]
            if weakest["score"] == 0.5
            else f"最薄弱的是「{weakest['label']}」——需要{next(c.good for c in CRITERIA if c.key == weakest['key'])}。"
        )
        if weakest
        else "",
        "weakest": weakest["key"] if weakest else "",
        "hint": hint,
        "mode": "rule",
        "chars": len(raw),
    }


def rubric() -> dict:
    """给前端一次性拿到的评分标准，避免前后端各写一份文案。"""
    return {
        "criteria": [
            {"key": c.key, "label": c.label, "question": c.question, "good": c.good} for c in CRITERIA
        ]
    }
