"""把研究问题拆成「机制 / 异质性 / 识别」三类**可能**需要的变量。

这三类和 Y / X / 控制不一样：它们不是「有没有这个数」的问题，
而是「这条渠道在你的研究里成不成立」的问题。所以这里只出建议，不下断言，
也不进默认模型——用不用、怎么用，由学生在确认表里决定。

两条硬约束：
1. 措辞只用「可能」：不写「一定」「必须」「加上就能解决内生性」。
2. 模型只能从真实列名里挑代理变量，挑不到就留空；编出来的列名直接丢弃。
"""

from __future__ import annotations

import json
import re

from tutor import llm

ROLES = ("mechanism", "hetero", "ident")

ROLE_LABEL = {"mechanism": "机制变量", "hetero": "异质性变量", "ident": "识别所需变量"}

# 给建议配的来源是「方法/口径」，不是具体数据集——避免编出不存在的指数名
_SOURCES = (
    (("融资约束", "信贷"), ("SA / KZ 指数（需自己算）", "利息支出与现金流相关字段")),
    (("所有制", "产权"), ("实际控制人性质字段",)),
    (("行业",), ("证监会或国民经济行业分类",)),
    (("地区", "区域", "省份"), ("企业注册地 / 省份代码",)),
    (("规模",), ("总资产或员工人数",)),
    (("政策", "试点", "冲击"), ("与你研究期匹配的政策试点名单（需自己核实）",)),
    (("工具变量", "滞后"), ("滞后项、同行业或同地区均值（需说明排他性）",)),
    (("研发", "创新"), ("研发支出、专利数量",)),
    (("生产率",), ("TFP 或人均产出",)),
    (("投资",), ("资本支出 / 在建工程",)),
)

_SYSTEM = """你在帮学生把研究问题拆成三类**可能**需要的变量：机制、异质性、识别。

严格规则：
1. 只能从给出的列名里挑代理变量，一个都不许新增或改写；挑不到就写空数组。
2. 措辞只能用「可能」：不要写「一定」「必须」「加上就能解决内生性」。
3. 每类最多 3 条；label 不超过 12 字，why 不超过 40 字，proxy 不超过 20 字。
4. 只输出 JSON，不要解释、不要代码块。格式：
{"mechanism":[{"label":"融资约束","why":"X 可能通过缓解融资约束影响 Y","proxy":"SA 指数","columns":["cash"]}],
 "hetero":[{"label":"企业规模","why":"大企业受约束更小","proxy":"总资产","columns":["size"]}],
 "ident":[{"label":"政策试点","why":"试点提供了外生变化","proxy":"试点名单","columns":[]}]}
"""


def _sources_for(label: str) -> list[str]:
    for words, src in _SOURCES:
        if any(w in label for w in words):
            return list(src)
    return []


# 时间趋势不是识别策略：年份进右边就是时间固定效应，别当成外生冲击
_BAD_IDENT = ("时间趋势", "年份", "时间固定", "year", "固定效应", "fe", "控制")


def _sanitize(items, names: set[str], used: set[str], role: str, absorbed: set[str] | None = None) -> list[dict]:
    out: list[dict] = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        label = str(it.get("label", "")).strip()[:12]
        if not label:
            continue
        if role == "ident" and any(w in label.lower() for w in _BAD_IDENT):
            continue
        # 已经被 Y / X / 控制 / 键占用的列，不能重复算成机制或异质性；
        # 机制变量还要求组内有变异，否则固定效应会整体吸收
        blocked = set(used) | (set(absorbed or ()) if role == "mechanism" else set())
        proposed = [c for c in (it.get("columns") or []) if isinstance(c, str)]
        cols = [c for c in proposed if c in names and c not in blocked]
        # 它想用的列全被别人占用了（比如把已经是控制变量的 roa 当机制），
        # 说明这条建议在你的设定里不成立，直接丢掉，别留在列表里误导人
        if proposed and not cols:
            continue
        out.append(
            {
                "label": label,
                "why": str(it.get("why", "")).strip()[:60],
                "proxy": str(it.get("proxy", "")).strip()[:30],
                # 只认真实存在的列；模型编的列名在这里就被丢掉了
                "have": list(dict.fromkeys(cols))[:3],
                "sources": _sources_for(label),
            }
        )
    return out[:3]


def _rule(question: str, concepts: dict, columns: list[dict], used: set[str] | None = None) -> dict:
    """离线兜底：给通用但站得住的类别，不假装懂领域。"""
    x = concepts.get("x") or "核心解释变量"
    y = concepts.get("y") or "结果变量"
    names = {c["name"] for c in columns}
    numeric = [c["name"] for c in columns if c["kind"] == "numeric"]

    used = set(used or ())

    def pick(tokens: tuple[str, ...]) -> list[str]:
        return [n for n in numeric if n not in used and any(t in n.lower() for t in tokens)][:2]

    mech = [
        {"label": "融资约束", "why": f"{x} 可能先改变融资条件，再影响 {y}", "proxy": "SA/KZ 指数", "have": pick(("cash", "cf", "现金"))},
        {"label": "投资支出", "why": f"{x} 可能通过改变投资规模影响 {y}", "proxy": "资本支出", "have": pick(("invest", "capex", "投资"))},
        {"label": "生产率", "why": f"{x} 可能提高效率，进而影响 {y}", "proxy": "TFP", "have": []},
    ]
    het = [
        {"label": "企业规模", "why": "大企业与小企业受同一冲击的程度可能不同", "proxy": "总资产", "have": pick(("size", "asset", "规模"))},
        {"label": "行业", "why": "不同行业的资金依赖度不同", "proxy": "行业分类", "have": [n for n in names if n not in used and ("industry" in n.lower() or "行业" in n)][:1]},
        {"label": "所有制", "why": "国企与民企的融资条件可能不同", "proxy": "实际控制人性质", "have": [n for n in names if n not in used and ("soe" in n.lower() or "owner" in n.lower())][:1]},
    ]
    ident = [
        {"label": "政策冲击", "why": "需要一个外生变化才能谈因果", "proxy": "试点名单", "have": []},
        {"label": "工具变量", "why": "需要与 X 相关、与误差无关的变量", "proxy": "滞后项或同行业均值", "have": []},
    ]
    return {
        "mechanism": [_with_sources(m) for m in mech],
        "hetero": [_with_sources(h) for h in het],
        "ident": [_with_sources(i) for i in ident],
        "mode": "rule",
    }


def _with_sources(item: dict) -> dict:
    item["sources"] = _sources_for(item["label"])
    item["have"] = [c for c in item.get("have", []) if c]
    return item


def _llm(question: str, concepts: dict, columns: list[dict], used: set[str], absorbed: set[str]) -> dict | None:
    cfg = llm.load_config()
    if cfg is None:
        return None
    listing = "、".join(f"{c['name']}（{c['kind']}）" for c in columns) or "（无可用列）"
    body = (
        f"研究问题：{question}\n"
        f"被解释变量概念：{concepts.get('y') or '未明确'}\n"
        f"核心解释变量概念：{concepts.get('x') or '未明确'}\n"
        f"可用列名（只能用这些）：{listing}"
    )
    try:
        raw = llm.complete(_SYSTEM, [{"role": "user", "content": body}], max_tokens=600)
    except Exception:
        return None

    text = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
    try:
        data = json.loads(text)
    except Exception:
        return None
    if not isinstance(data, dict):
        return None

    names = {c["name"] for c in columns}
    out = {k: _sanitize(data.get(k), names, used, k, absorbed) for k in ROLES}
    if not any(out.values()):
        return None
    out["mode"] = "llm"
    return out


def suggest(
    question: str,
    concepts: dict,
    columns: list[dict],
    used: set[str] | None = None,
    absorbed: set[str] | None = None,
) -> dict:
    """先问模型，拿不到就用词表。两者都只给「可能」。

    used：已经被 Y / X / 控制 / 键占用的列，不能重复算成机制或异质性。
    """
    question = (question or "").strip()
    if not question:
        return {k: [] for k in ROLES} | {"mode": "none"}
    used = set(used or ())
    absorbed = set(absorbed or ())
    out = _llm(question, concepts, columns, used, absorbed)
    if out is None:
        return _rule(question, concepts, columns, used)
    # 模型给的某类全被过滤掉了（比如把年份当识别变量），退回通用类别，
    # 总比显示「没拆过」有用
    fallback = _rule(question, concepts, columns, used)
    for key in ROLES:
        if not out.get(key):
            out[key] = fallback[key]
    return out
