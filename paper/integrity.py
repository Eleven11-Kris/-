"""完整性审计：论文里的每个数字都要有出处，每句因果都要有授权。

两道闸门：
  1) 数字溯源 —— 正文中出现的每个数值，必须能在 NumberRegistry 里找到
     同一字符串或等值记录（记录里带 source，指回某次运行的具体字段）。
  2) 因果措辞 —— 识别层级不足以支撑因果时，禁止出现"带数字的因果断言"。

审计不通过不等于文章不能看，而是必须**把问题摆到台面上**，
由作者决定是补证据还是改措辞 —— 这正是导师该做的事。
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

NUM_TOKEN = re.compile(r"[-−]?\d+(?:\.\d+)?%?")

# 结构性数字：章节号、表号、显著性水平的通用写法，不算数据断言
STRUCTURAL_INT = set(str(i) for i in range(0, 21))
STRUCTURAL_PCT = {"1%", "5%", "10%", "50%", "100%", "99%", "95%"}
# 表格脚注里的显著性门槛（*** p<0.01，** p<0.05，* p<0.1）是通用写法，不是数据断言
STRUCTURAL_LEVELS = {"0.001", "0.01", "0.05", "0.1", "0.10"}

NEGATIONS = (
    "不能", "不可", "不应", "并非", "不属于", "不构成", "避免", "无法",
    "不足以", "不得", "而非", "排除", "是否", "尚需", "待检验",
)

CAUSAL_PATTERNS = [
    (re.compile(r"(导致|使得|驱动|决定了|造成了|引起|提高了|降低了)"), "强因果动词"),
    (re.compile(r"(因果效应|外生|识别出|识别了)"), "识别性断言"),
    (re.compile(r"(对.{1,20}的效应为|的效应是)"), "效应表述"),
]


@dataclass
class NumItem:
    value: float
    source: str
    digits: int
    token: str


@dataclass
class NumberRegistry:
    items: list[NumItem] = field(default_factory=list)
    _by_token: dict[str, list[str]] = field(default_factory=dict)

    def add(self, value: float | None, source: str, digits: int = 4, suffix: str = "") -> str:
        """登记一个数值并返回它的标准打印形式 —— 正文必须使用这个返回值。

        suffix 用于百分号这类单位：登记 27.1% 就存 "27.1%"，而不是裸的 27.1，
        否则正文里的百分数只能靠数值碰运气匹配。
        """
        if value is None or (isinstance(value, float) and (math.isnan(value) or math.isinf(value))):
            return "—"
        token = f"{value:.{digits}f}{suffix}"
        if digits == 0:
            token = f"{int(round(value))}{suffix}"
        self.items.append(NumItem(value=float(value), source=source, digits=digits, token=token))
        self._by_token.setdefault(token, []).append(source)
        return token

    def lookup(self, token: str) -> str | None:
        if token in self._by_token:
            return self._by_token[token][0]
        # 百分比只认原样登记过的，不与普通数值互认（否则 12.3% 会命中系数 12.3）
        if token.endswith("%"):
            return None
        # 允许末位四舍五入差异；整数只认原样，避免 481 命中样本量 480
        try:
            v = float(token)
        except ValueError:
            return None
        for it in self.items:
            if it.value == 0 or it.digits == 0:
                continue
            if abs(it.value - v) <= max(10 ** (-it.digits), abs(v) * 1e-6):
                return it.source
        # 表格按固定小数位显示（如 p 保留 3 位），登记时可能保留 4 位。
        # 能按显示位数正确舍入的，也算找到了出处，不能因为「显示精度更低」判伪造。
        places = len(token.split(".", 1)[1]) if "." in token else 0
        if places:
            for it in self.items:
                if it.digits == 0:
                    continue
                if f"{it.value:.{places}f}" == token:
                    return it.source
        return None

    @property
    def sources(self) -> list[str]:
        return sorted({it.source for it in self.items})


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[。！？；\n])", text)
    return [p.strip() for p in parts if p.strip()]


def _mentions(text: str, token: str) -> bool:
    """整词匹配：0.162 不能因为正文里有 0.1626 就把那一句当成上下文。"""
    return re.search(rf"(?<![\d.]){re.escape(token)}(?![\d.])", text) is not None


def audit(text: str, reg: NumberRegistry, identification: str = "相关性") -> dict:
    tokens = NUM_TOKEN.findall(text)
    traced, structural, untraced = [], [], []

    for tok in tokens:
        core = tok.replace("−", "-")
        if core in STRUCTURAL_LEVELS:
            structural.append(core)
            continue
        if core.endswith("%"):
            if core in STRUCTURAL_PCT:
                structural.append(core)
                continue
        elif core.lstrip("-").isdigit():
            digits = core.lstrip("-")
            # 章节/表号等结构性小整数
            if digits in STRUCTURAL_INT:
                structural.append(core)
                continue
            # 四位年份（样本区间）也是结构性信息，不该被当成无出处的数据断言
            if len(digits) == 4 and 1900 <= int(digits) <= 2100:
                structural.append(core)
                continue
        src = reg.lookup(core)
        if src:
            traced.append({"token": core, "source": src})
        else:
            untraced.append(core)

    # 去重后统计（同一个数字出现多次不重复扣分）
    uniq_untraced = sorted(set(untraced))
    contexts = []
    for tok in uniq_untraced:
        for s in _sentences(text):
            if _mentions(s, tok):
                contexts.append({"token": tok, "context": s[:120]})
                break

    causal_flags = []
    if identification != "因果":
        for s in _sentences(text):
            if any(n in s for n in NEGATIONS):
                continue
            if not NUM_TOKEN.search(s):
                continue
            for pat, kind in CAUSAL_PATTERNS:
                m = pat.search(s)
                if m:
                    causal_flags.append(
                        {
                            "verb": m.group(0),
                            "kind": kind,
                            "sentence": s[:140],
                            "why": f"当前识别层级为「{identification}」，不足以支撑该表述",
                        }
                    )
                    break

    n_data = len(traced) + len(uniq_untraced)
    coverage = (len(traced) / n_data) if n_data else 1.0
    score = 100.0 * coverage - 6.0 * len(causal_flags)
    score = max(0.0, min(100.0, score))

    if not uniq_untraced and not causal_flags:
        verdict = "通过：所有数字均可溯源，措辞与识别层级一致。"
    elif causal_flags and uniq_untraced:
        verdict = f"需修改：{len(uniq_untraced)} 处数字无法溯源，{len(causal_flags)} 处因果表述超出识别层级。"
    elif uniq_untraced:
        verdict = f"需核对：{len(uniq_untraced)} 处数字无法在运行结果中找到出处。"
    else:
        verdict = f"需改措辞：{len(causal_flags)} 处因果表述超出当前识别层级。"

    return {
        "score": round(score, 1),
        "passed": score >= 90 and not uniq_untraced and not causal_flags,
        "identification": identification,
        "n_tokens": len(tokens),
        "n_traced": len(traced),
        "n_structural": len(structural),
        "n_untraced": len(uniq_untraced),
        "coverage": round(coverage, 4),
        "untraced": contexts[:12],
        "causal_flags": causal_flags[:8],
        "verdict": verdict,
        "traceable_sources": len(reg.sources),
    }


def trace_table(reg: NumberRegistry, limit: int = 40) -> list[dict]:
    """数字溯源表：论文里每个数字对应哪次运行的哪个字段。"""
    seen: dict[str, str] = {}
    for it in reg.items:
        seen.setdefault(it.token, it.source)
    return [{"token": k, "source": v} for k, v in list(seen.items())[:limit]]
