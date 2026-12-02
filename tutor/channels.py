"""把「机制 / 异质性 / 识别」从类别推进到可执行方案。

needs_advice 回答的是「可能要拆哪几类」；这一层回答三个更具体的问题：
  1. 这条检验具体怎么做（design）
  2. 做它需要哪些字段，当前数据里有几个（fields + feasibility）
  3. 缺的字段去哪个数据集拿（source）

一条硬约束：**来源清单是人工维护的，不由模型生成**。
模型擅长编出「中国数字金融指数（北大，2011-2021）」这种听起来很像、
但字段和口径对不上的东西；清单里只写能核对的东西，并标明「需自行下载」。

另一条：这里只判断「数据够不够做」，不判断「该不该做」。
后者是研究设计问题，学生自己定。
"""

from __future__ import annotations

import re

ROLE_LABEL = {"mechanism": "机制", "hetero": "异质性", "ident": "识别"}

# 每条：关键词 → 具体数据集 + 需要哪些字段（别名任一命中即算有）+ 口径提醒
# fields 里每个元素是一组别名，例如 ("size", "资产", "规模") 表示同一个字段
_KNOWN: tuple[dict, ...] = (
    {
        "keys": ("融资约束", "信贷", "融资", "资金"),
        "dataset": "CSMAR 公司研究系列—财务指标 / 现金流量表",
        "fields": (("size", "asset", "资产"), ("age", "成立", "上市年")),
        "note": "SA 指数 = −0.737·Size + 0.043·Size² − 0.040·Age，需要总资产与成立年限；也可用利息支出/总资产近似。",
    },
    {
        "keys": ("规模",),
        "dataset": "CSMAR 资产负债表（总资产）或员工人数表",
        "fields": (("size", "asset", "资产", "employee", "员工"),),
        "note": "一般取总资产的自然对数；用员工人数要说明口径。",
    },
    {
        "keys": ("行业",),
        "dataset": "CSMAR 公司基本信息—行业代码（证监会 2012 版）",
        "fields": (("industry", "行业", "ind"),),
        "note": "制造业建议用二级代码，否则一半样本会挤在同一个大类里。",
    },
    {
        "keys": ("所有制", "产权", "国企", "国有"),
        "dataset": "CSMAR 公司基本信息—实际控制人性质",
        "fields": (("soe", "owner", "国有", "产权"),),
        "note": "国企=1 / 非国企=0；混合所有制要单独说明怎么归类。",
    },
    {
        "keys": ("地区", "区域", "省份", "城市"),
        "dataset": "CSMAR 公司基本信息—注册地（省 / 市代码）",
        "fields": (("province", "city", "region", "省", "地区"),),
        "note": "注册地不等于经营地；按地区分组时要说清用的是哪一个。",
    },
    {
        "keys": ("政策", "试点", "冲击", "改革", "实施"),
        "dataset": "国务院 / 部委试点名单（无统一数据库，需按研究期逐年核对）",
        "fields": (("treat", "policy", "试点", "政策"), ("post", "after", "post")),
        "note": "试点批次和年份必须自己核实：同一政策不同批次的处理组不一样。",
    },
    {
        "keys": ("工具变量", "iv", "滞后", "外生"),
        "dataset": "多数可由现有数据构造：滞后项、同行业均值、同地区均值",
        "fields": (("_lag", "lag", "滞后"), ("_iv", "iv", "工具")),
        "note": "外部工具变量没有现成数据库可买；排他性只能靠制度与文献论证。",
    },
    {
        "keys": ("研发", "创新", "专利"),
        "dataset": "CSMAR 公司研究系列—研发投入 / CNRDS 专利数据库",
        "fields": (("rd", "研发"), ("patent", "专利")),
        "note": "研发支出常有大面积缺失，必须报告缺失率，别默认缺失是随机的。",
    },
    {
        "keys": ("生产率", "tfp", "效率"),
        "dataset": "CSMAR 财务数据（OP / LP 法需自行估计 TFP）",
        "fields": (("output", "产出", "revenue", "营业收入"), ("labor", "员工"), ("capital", "固定资产", "capital")),
        "note": "TFP 需要产出、劳动、资本三项，且要说明用的是 OP 还是 LP。",
    },
    {
        "keys": ("投资", "资本支出", "扩张"),
        "dataset": "CSMAR 现金流量表—购建固定资产、无形资产支付的现金",
        "fields": (("invest", "capex", "投资", "固定资产"),),
        "note": "常用期初总资产标准化；直接取原值会让大公司主导结果。",
    },
    {
        "keys": ("现金流", "现金", "流动性"),
        "dataset": "CSMAR 现金流量表—经营活动产生的现金流量净额",
        "fields": (("cash", "cf", "现金流"),),
        "note": "除以期初总资产；金融行业的口径与制造业不同。",
    },
    {
        "keys": ("杠杆", "负债", "债务"),
        "dataset": "CSMAR 资产负债表—总负债 / 总资产",
        "fields": (("leverage", "lev", "负债", "debt"),),
        "note": "账面杠杆与市场杠杆结论可能不同，要说明用哪个。",
    },
    {
        "keys": ("盈利", "业绩", "绩效", "roa", "roe"),
        "dataset": "CSMAR 财务指标—总资产收益率 / 净资产收益率",
        "fields": (("roa", "roe", "profit", "利润", "盈利"),),
        "note": "ROA 与 ROE 对杠杆的敏感度不同，选哪个要和机制故事一致。",
    },
    {
        "keys": ("成长", "增长"),
        "dataset": "CSMAR 财务指标—营业收入增长率 / 总资产增长率",
        "fields": (("growth", "增长", "成长"),),
        "note": "增长率对基期异常值敏感，建议缩尾 1%。",
    },
    {
        "keys": ("审计", "评级", "中介"),
        "dataset": "CSMAR 审计意见 / 信用评级数据库",
        "fields": (("audit", "rating", "审计", "评级"),),
        "note": "评级缺失往往与公司质量相关，删缺失会引入选择偏误。",
    },
    {
        "keys": ("门槛", "阈值", "资格", "分数线", "临界"),
        "dataset": "资格名单 / 分数线 / 评级分档（无统一数据库，需按规则自己核对）",
        "fields": (("score", "分数", "running", "rating", "评级"),),
        "note": "断点回归要求个体无法精确操纵驱动变量；门槛两侧的其他规则也要连续。",
    },
)

# 需要「处理组 + 时期」两个字段的识别策略
_DID_KEYS = ("政策", "试点", "冲击", "改革", "实施", "did", "双重差分")


def _norm(s: str) -> str:
    return re.sub(r"[\s_\-（）()]", "", str(s).lower())


def _tokens(name: str) -> set[str]:
    """firm_size → {firm, size}。短别名（age / rd / cf）必须整段对上，
    否则 'age' 会在 'leverage' 里命中——这是实际踩过的坑。"""
    return {t for t in re.split(r"[_\-\s]+", str(name).lower()) if t}


def _has_cjk(s: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", s))


def _hit(alias: str, column: str) -> bool:
    a, n = _norm(alias), _norm(column)
    if not a:
        return False
    if a == n:
        return True
    if _has_cjk(a):
        return a in n
    if len(a) >= 4:
        return a in n
    return a in _tokens(column)


def _match(field_alias: tuple[str, ...], columns: list[dict]) -> list[str]:
    """一个字段可能有多个别名，任一别名被某个列名包含就算命中。"""
    return [c["name"] for c in columns if any(_hit(a, c["name"]) for a in field_alias if a)]


def _known_for(label: str) -> dict | None:
    low = label.lower()
    for row in _KNOWN:
        if any(k.lower() in low for k in row["keys"]):
            return row
    return None


def _check_fields(label: str, columns: list[dict]) -> tuple[list[dict], str, dict | None]:
    """核对这条建议需要的字段。返回 (逐字段结果, 结论, 来源)。"""
    src = _known_for(label)
    if src is None:
        return [], "unknown", None
    rows: list[dict] = []
    for alias in src["fields"]:
        hit = _match(alias, columns)
        rows.append({"want": alias[0], "label": "/".join(alias[:2]), "have": hit})
    have = [r for r in rows if r["have"]]
    if not rows:
        verdict = "unknown"
    elif len(have) == len(rows):
        verdict = "ready"
    elif have:
        verdict = "buildable"
    else:
        verdict = "missing"
    return rows, verdict, src


_FEAS_TEXT = {
    "ready": "字段齐了，现在就能做",
    "buildable": "缺字段，补齐就能做",
    "missing": "这份数据做不了，要外部数据",
    "unknown": "没有可核对的字段清单",
}


def _design(role: str, label: str, proxy: str, have: list[str], src: dict | None, spec_vars: dict,
            columns: list[dict]) -> str:
    """把「怎么做」写成人话。有具体列就用具体列名，没有就用概念名。"""
    x = (spec_vars.get("x") or ["核心解释变量"])[0]
    y = spec_vars.get("y") or "被解释变量"
    m = have[0] if have else (proxy or label)
    kind_of = {c["name"]: c.get("kind", "numeric") for c in columns}

    if role == "mechanism":
        return (
            f"三步：①{y} 对 {x} 回归，记下系数 c；②用 {m} 对 {x} 回归，记下 a；"
            f"③{y} 对 {x} 和 {m} 一起回归，记下 b 与 c′。"
            f"a、b 显著且 c′ 比 c 小，才与「{label} 起中介作用」的说法不矛盾。"
        )
    if role == "hetero":
        # 分类变量不能取中位数，只能按取值分组——写错会让学生直接照着做错
        if m in kind_of and kind_of[m] != "numeric":
            split = f"按 {m} 的取值分组（取值太多时取样本量最大的几组）"
        else:
            split = f"按 {m} 的中位数把样本切成两组"
        return (
            f"{split}，各跑一次基准模型；"
            f"再用 {x} × 分组哑变量做一次交乘，检验两组系数是否真的不同。"
            "只看「一组显著、另一组不显著」不算异质性。"
        )
    # ident
    if src and any(k in label.lower() for k in _DID_KEYS):
        return (
            "两步：先用「是否受政策影响」×「政策前后」做 DiD 看平均效应；"
            "再把「处理组 × 相对期」逐期放进模型做事件研究，"
            "政策前各期系数都接近 0，才谈得上平行趋势——这一点回归本身证明不了，只能看。"
        )
    if src and any(k in label for k in ("门槛", "阈值", "资格", "分数线", "评级", "临界")):
        return (
            "断点回归：以驱动变量（分数 / 规模 / 评级）为横轴，在阈值两侧各拟合一条线，"
            "看阈值处的跳跃。前提是个体无法精确操纵驱动变量——"
            "如果大家都能把分数做到刚好过线，两侧就不可比。"
        )
    if src and "工具" in label:
        return (
            f"用工具变量给 {x} 做两阶段最小二乘：第一阶段用工具解释 {x}，"
            "第二阶段用拟合值估计对 y 的影响。工具必须与 x 相关、与误差无关，后一条只能论证不能检验。"
        )
    return (
        f"先确定一个外生变化来源（政策分批、制度断点、外部冲击），"
        f"再把它和 {x} 的关系写成可检验的设定；没有这一步，只能谈条件相关。"
    )


def _effect(role: str, label: str, have: list[str], columns: list[dict], spec_vars: dict) -> tuple[str, dict]:
    """能预填就预填，不能就返回空——不猜。"""
    names = [c["name"] for c in columns]
    if role == "mechanism" and have:
        return "mediation", {"m": have[0]}
    if role == "hetero" and have:
        return "subsample", {"by": have[0]}
    if role == "ident":
        treat = next((n for n in names if any(k in _norm(n) for k in ("treat", "处理", "试点"))), "")
        post = next((n for n in names if any(k in _norm(n) for k in ("post", "after", "后期"))), "")
        if treat and post:
            return "did", {"treat": treat, "post": post}
        instr = next((n for n in names if any(k in _norm(n) for k in ("_iv", "iv", "instrument"))), "")
        if instr:
            return "iv", {"endog": (spec_vars.get("x") or [])[:1], "instruments": [instr]}
    return "", {}


def enrich(role: str, items: list[dict], columns: list[dict], spec_vars: dict) -> list[dict]:
    """给 needs_advice 的条目补上 design / fields / source / feasibility / effect。

    不修改原条目里的 label、why、have —— 那些是上一层的判断，
    这一层只加「怎么做」和「够不够做」。
    """
    out: list[dict] = []
    for it in items or []:
        label = it.get("label", "")
        have = list(it.get("have") or [])
        fields, verdict, src = _check_fields(label, columns)
        # 模型已经挑到具体列，说明这条能落地，不必再要求「字段清单全齐」
        if have and verdict in {"missing", "unknown"}:
            verdict = "ready"
        elif have and verdict == "buildable":
            verdict = "ready"
        kind, params = _effect(role, label, have, columns, spec_vars)
        out.append(
            {
                **it,
                "design": _design(role, label, it.get("proxy", ""), have, src, spec_vars, columns),
                "fields": fields,
                "feasibility": verdict,
                "feasibility_text": _FEAS_TEXT[verdict],
                "source": (
                    {"dataset": src["dataset"], "note": src["note"]} if src else None
                ),
                "effect_kind": kind,
                "effect_params": params,
            }
        )
    return out
