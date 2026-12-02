"""多模型对比：同一组变量，换设定会怎么变。

刻意**不做**「自动选最优」。模型选择是研究设计的一部分，不是调参；
这里只把差额摆出来，让差额本身说明问题——学生自己得出「所以 FE 是基准」。
"""

from __future__ import annotations

from finmetrics.inproc import execute_inproc
from finmetrics.schema import ModelSpec

MAX_CASES = 5

# 每个设定成立的前提。写在这里而不是前端，是为了和 _cases() 一一对应——
# 新增一个对照项就必须同时写清它的前提，否则学生只会看到系数变了、不知道为什么变。
_PREMISE = {
    "基准": "核心变量在个体内部有变异，个体固定效应能吸收不随时间变化的异质性。",
    "仅核心变量": "被去掉的控制变量与核心变量不相关；否则会变成遗漏变量偏误。",
    "加入时间固定效应": "共同时间冲击是主要遗漏来源，且核心变量仍有足够的组内变异。",
    "随机效应": "个体效应与解释变量不相关（需要 Mundlak / Hausman 支持这个前提）。",
    "混合 OLS": "不存在个体异质性——通常不成立，列出来是为了展示偏误的方向和量级。",
}


def _premise(label: str) -> str:
    for key, text in _PREMISE.items():
        if label.startswith(key):
            return text
    return ""


def _cases(base: ModelSpec) -> list[tuple[str, ModelSpec]]:
    """按「威胁 → 对照」的顺序排，基准永远第一个。"""
    core = base.x[0] if base.x else ""
    out: list[tuple[str, ModelSpec]] = [("基准（当前设定）", base)]

    if len(base.x) > 1:
        out.append(("仅核心变量", base.model_copy(update={"x": [core]})))
    if base.model == "panel_fe":
        if not base.time_effects:
            out.append(("加入时间固定效应", base.model_copy(update={"time_effects": True})))
        out.append(("随机效应", base.model_copy(update={"model": "panel_re", "entity_effects": False})))
    if base.model in {"panel_fe", "panel_re"}:
        out.append(("混合 OLS（不控制个体效应）", base.model_copy(update={"model": "panel_pooled", "entity_effects": False})))
    return out[:MAX_CASES]


def _reading(rows: list[dict], core: str) -> str:
    """用差额说话，不给推荐。"""
    ok = [r for r in rows if r["ok"]]
    if len(ok) < 2:
        return ""
    base = ok[0]
    flips = [r["label"] for r in ok[1:] if r["coef"] * base["coef"] < 0]
    if flips:
        return f"{'、'.join(flips)} 里 {core} 的方向与基准相反：结论对设定敏感，不能只报基准那一列。"
    big = max(ok[1:], key=lambda r: abs(r["delta_pct"] or 0))
    if not big["delta_pct"] or abs(big["delta_pct"]) < 5:
        return f"各设定下 {core} 的系数与基准相差都在 5% 以内，结论不依赖具体设定。"
    word = "高" if big["delta_pct"] > 0 else "低"
    return (
        f"{big['label']} 的 {core} 系数比基准{word} {abs(big['delta_pct']):.1f}%"
        f"（{big['coef']} vs {base['coef']}）。方向一致，但差额本身就是设定带来的偏移。"
    )


def run(dataset_id: str, base: ModelSpec) -> dict:
    """跑几个可行设定，返回同口径对比。基准失败就整张表作废，不硬凑。"""
    core = base.x[0] if base.x else ""
    rows: list[dict] = []
    base_coef: float | None = None

    for label, spec in _cases(base):
        rec = execute_inproc(dataset_id, spec)
        if rec.status != "ok" or rec.result is None:
            rows.append({"label": label, "ok": False, "error": (rec.error or "估计失败")[-120:]})
            continue
        r = rec.result
        coef = next((p for p in r.params if p.name == core), None)
        if coef is None:
            rows.append({"label": label, "ok": False, "error": f"{core} 被吸收，这一列估不出系数"})
            continue
        if base_coef is None:
            base_coef = coef.coef
        bad = [d.label for d in r.diagnostics if d.verdict in {"warn", "bad"}]
        rows.append(
            {
                "label": label,
                "ok": True,
                "premise": _premise(label),
                "diagnostics": bad[:3],
                "significant": coef.pvalue < 0.05,
                "model": r.model,
                "coef": round(coef.coef, 4),
                "se": round(coef.se, 4),
                "p": round(coef.pvalue, 4),
                "nobs": r.nobs,
                "r2": round(r.r2_within if r.r2_within is not None else r.r2, 4)
                if (r.r2_within is not None or r.r2 is not None)
                else None,
                "delta_pct": round((coef.coef - base_coef) / abs(base_coef) * 100, 1) if base_coef else None,
            }
        )

    if not rows or not rows[0]["ok"]:
        return {"core": core, "rows": rows, "reading": "", "error": "基准设定没跑通，先修好基准再对比"}

    return {"core": core, "rows": rows, "reading": _reading(rows, core), "caution": _caution(rows, core)}


def _caution(rows: list[dict], core: str) -> str:
    """只在真的出现「换设定才显著」时提醒——平时不喊狼来了。"""
    ok = [r for r in rows if r["ok"]]
    if len(ok) < 2:
        return ""
    if ok[0]["significant"]:
        return ""
    winners = [r["label"] for r in ok[1:] if r["significant"]]
    if not winners:
        return ""
    return (
        f"基准里 {core} 不显著，而 {'、'.join(winners)} 里显著。"
        "不要因为换个设定就显著而选它——先回答这个设定为什么更可信，再谈显著性。"
    )
