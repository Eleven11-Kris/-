"""按研究问题推荐变量角色。

两段：先用词表在问题里找线索（离线可用、完全可控），再让模型在**真实列名**里挑。
模型输出必须过白名单：不在列名集合里的一律丢弃，不纠正、不猜测——
和「数字必须有出处」是同一个思路。

红线：只推荐变量映射，不代拟研究问题。题目、缺口、假设只能学生自己写。
"""

from __future__ import annotations

import json
import re

from tutor import llm

# 研究问题里的说法 → 变量名里可能出现的词
_FAMILIES = (
    {"ask": ("成长", "增长", "growth"), "col": ("growth", "grow", "增长", "成长")},
    {"ask": ("盈利", "业绩", "绩效", "利润", "roa", "roe"), "col": ("roa", "roe", "profit", "earn", "业绩", "利润", "盈利")},
    {"ask": ("杠杆", "负债", "资产负债率", "leverage"), "col": ("lev", "leverage", "debt", "负债", "杠杆")},
    {"ask": ("规模", "资产规模", "size"), "col": ("size", "asset", "规模", "总资产")},
    {"ask": ("风险", "波动", "volatility"), "col": ("risk", "vol", "sigma", "风险", "波动")},
    {"ask": ("创新", "研发", "专利", "innovation", "研发投入"), "col": ("patent", "rd", "innovation", "专利", "研发")},
    {"ask": ("投资", "资本支出", "investment"), "col": ("invest", "capex", "投资", "资本支出")},
    {"ask": ("现金流", "cash"), "col": ("cash", "现金流")},
    {"ask": ("估值", "托宾", "tobin", "市值"), "col": ("tobin", "value", "估值", "市值")},
)

_SPLIT = ("是否影响", "影响", "的效应", "作用于", "导致了", "决定了", "对")


def _pick_column(question: str, columns: list[dict], used: set[str]) -> str | None:
    """问题里提到的概念 → 具体列名。命中多个时取最短的（通常是最直接的那个）。"""
    q = question.lower()
    for fam in _FAMILIES:
        if not any(word.lower() in q for word in fam["ask"]):
            continue
        hits = [
            c["name"]
            for c in columns
            if c["kind"] == "numeric"
            and c["name"] not in used
            and any(token in c["name"].lower() for token in fam["col"])
        ]
        if hits:
            return min(hits, key=len)
    return None


def _rule(question: str, columns: list[dict], absorbed: list[str]) -> dict:
    """离线：按「A 是否影响 B」把 A 当核心 X、B 当 Y。"""
    cut = min((question.find(s) for s in _SPLIT if s in question), default=-1)
    left, right = (question[:cut], question[cut:]) if cut > 0 else ("", question)

    y = _pick_column(right, columns, set()) or _pick_column(question, columns, set())
    x = _pick_column(left, columns, {y} if y else set())
    controls = [
        c["name"]
        for c in columns
        if c["kind"] == "numeric" and c["name"] not in {y, x} and c["name"] not in absorbed
    ][:3]
    return {
        "y": y or "",
        "x": [x] if x else [],
        "controls": controls,
        "reason": f"问题里提到「{question.strip()[:40]}」，按「A 是否影响 B」把 B 当被解释变量、A 当核心解释变量。",
        "mode": "rule",
        "dropped": [],
    }


_SYSTEM = """你在帮学生把研究问题落到具体变量上。

严格规则：
1. 只能用给出的列名，一个都不许新增或改写。
2. 只输出 JSON，不要解释、不要代码块。格式：
   {"y":"列名","x_core":["列名"],"controls":["列名"],"reason":"一句话"}
3. 判断不了就留空字符串/空数组，不要猜。
4. reason 用中文，不超过 40 字，说明你为什么这么映射。
"""


def _llm(question: str, columns: list[dict], absorbed: list[str]) -> dict | None:
    cfg = llm.load_config()
    if cfg is None:
        return None
    listing = "、".join(f"{c['name']}（{c['kind']}）" for c in columns)
    body = f"研究问题：{question}\n\n可用列名（只能用这些）：{listing}\n\n不随时间变化、固定效应会吸收的列：{('、'.join(absorbed) or '无')}"
    try:
        raw = llm.complete(_SYSTEM, [{"role": "user", "content": body}], max_tokens=400)
    except Exception:
        return None

    text = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
    try:
        data = json.loads(text)
    except Exception:
        return None

    names = {c["name"] for c in columns}
    numeric = {c["name"] for c in columns if c["kind"] == "numeric"}
    dropped: list[str] = []

    def clean(value) -> str:
        if not isinstance(value, str):
            return ""
        if value in numeric:
            return value
        if value and value not in names:
            dropped.append(value)  # 编出来的列名，直接丢
        return ""

    y = clean(data.get("y", ""))
    xs = [clean(v) for v in (data.get("x_core") or [])]
    xs = [v for v in xs if v and v != y][:1]
    cs = [v for v in (clean(v) for v in (data.get("controls") or [])) if v and v not in {y, *xs}][:4]
    if not y:
        return None
    return {
        "y": y,
        "x": xs,
        "controls": cs,
        "reason": str(data.get("reason", ""))[:60] or "模型按问题语义做的映射。",
        "mode": "llm",
        "dropped": dropped,
    }


def suggest(question: str, columns: list[dict], absorbed: list[str] | None = None) -> dict:
    """先让模型在真实列名里挑，不行（或没配模型）就退回词表规则。"""
    question = (question or "").strip()
    absorbed = absorbed or []
    if not question or not columns:
        return {"y": "", "x": [], "controls": [], "reason": "", "mode": "none", "dropped": []}

    out = _llm(question, columns, absorbed)
    if not (out and out["y"]):
        out = _rule(question, columns, absorbed)
    # 问题指向的变量在样本期内不变时，不能假装它能估出来
    if out["x"] and out["x"][0] in absorbed:
        out["reason"] += f"（注意：{out['x'][0]} 在样本期内不变，固定效应会把它吸收）"
    return out
