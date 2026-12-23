"""连续评分器。

原则：
- 数值题按容差给部分分，不搞 0/1；
- 文字题按「要点覆盖」给分，不做语义猜谜；
- 明确的越界表述（例如相关性设计却说「证明了因果」）扣分。

评分只依赖题目自带的 rubric，因此三套系统可以用同一把尺子。
"""

from __future__ import annotations

import json
import math
import re
from typing import Any


def _norm(text: str) -> str:
    text = (text or "").lower()
    text = re.sub(r"[\s，。；：、（）()\[\]【】\"'“”‘’]", "", text)
    return text


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        raw = value.strip().replace(",", "").replace("%", "")
        try:
            return float(raw)
        except ValueError:
            return None
    return None


def _find_value(criterion: dict, values: dict, text: str) -> float | None:
    key = str(criterion.get("id", ""))
    if key in values:
        got = _as_float(values[key])
        if got is not None:
            return got
    # 大小写/别名兜底
    for k, v in values.items():
        if str(k).lower() == key.lower():
            got = _as_float(v)
            if got is not None:
                return got
    aliases = [key, *(criterion.get("aliases") or [])]
    for alias in aliases:
        pattern = rf"{re.escape(str(alias))}\s*[:：=]?\s*(-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)"
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            try:
                return float(match.group(1))
            except ValueError:
                continue
    return None


def _numeric_score(got: float | None, gold: float, tol: float, weight: float, mode: str) -> tuple[float, str]:
    if got is None or not math.isfinite(got):
        return 0.0, "未找到数值"
    if mode == "relative":
        tol = abs(gold) * tol if gold else tol
    diff = abs(got - gold)
    if diff <= tol:
        return weight, f"{got:.6g} ≈ {gold:.6g}"
    if diff <= tol * 3 and tol > 0:
        ratio = 1.0 - (diff - tol) / (2 * tol)
        return weight * max(0.0, min(1.0, ratio)), f"{got:.6g} 偏离 {gold:.6g}（部分分）"
    return 0.0, f"{got:.6g} 不在 {gold:.6g} ± {tol:.3g} 内"


def _concept_score(criterion: dict, text: str) -> tuple[float, str]:
    normalized = _norm(text)
    for phrase in criterion.get("none") or []:
        if _norm(str(phrase)) and _norm(str(phrase)) in normalized:
            return 0.0, f"命中禁止表述：{phrase}"

    groups = criterion.get("all")
    if groups:
        hits = []
        for group in groups:
            options = group if isinstance(group, list) else [group]
            hit = any(_norm(str(o)) in normalized for o in options if str(o).strip())
            hits.append(hit)
        ratio = sum(hits) / len(hits) if hits else 0.0
        return ratio, f"要点覆盖 {sum(hits)}/{len(hits)}"

    options = criterion.get("any") or []
    for option in options:
        if _norm(str(option)) and _norm(str(option)) in normalized:
            return 1.0, f"命中：{option}"
    return 0.0, "未命中要点"


def score_answer(question: dict, answer: dict | None) -> dict:
    answer = answer or {}
    values = answer.get("values") or {}
    if isinstance(values, str):
        try:
            values = json.loads(values)
        except Exception:
            values = {}
    if not isinstance(values, dict):
        values = {}

    text = " ".join(
        [
            str(answer.get("answer", "")),
            str(answer.get("method", "")),
            " ".join(str(x) for x in (answer.get("diagnostics") or [])),
            str(answer.get("interpretation", "")),
        ]
    )

    criteria = (question.get("rubric") or {}).get("criteria") or []
    total = 0.0
    possible = 0.0
    details = []
    for criterion in criteria:
        weight = float(criterion.get("weight", 0) or 0)
        possible += weight
        ctype = str(criterion.get("type", "concept"))
        if ctype == "numeric":
            got = _find_value(criterion, values, text)
            ratio, note = _numeric_score(
                got,
                float(criterion.get("value", 0)),
                float(criterion.get("tol", 0)),
                weight,
                str(criterion.get("tol_mode", "absolute")),
            )
        elif ctype == "choice":
            expected = str(criterion.get("value", ""))
            got = str(values.get(criterion.get("id"), "")).strip()
            ratio = weight if got == expected else 0.0
            note = f"{got or '缺失'} vs {expected}"
        else:
            ratio, note = _concept_score(criterion, text)
            ratio *= weight
        total += ratio
        details.append(
            {
                "id": criterion.get("id"),
                "label": criterion.get("label", ""),
                "weight": weight,
                "earned": round(ratio, 2),
                "note": note,
            }
        )

    score = 100.0 * total / possible if possible else 0.0

    penalties = []
    normalized = _norm(text)
    for penalty in (question.get("rubric") or {}).get("penalties") or []:
        for phrase in penalty.get("any") or []:
            if _norm(str(phrase)) and _norm(str(phrase)) in normalized:
                deduct = float(penalty.get("deduct", 0) or 0)
                score -= deduct
                penalties.append({"phrase": phrase, "deduct": deduct, "reason": penalty.get("reason", "")})
                break

    return {
        "score": round(max(0.0, min(100.0, score)), 2),
        "raw": round(score, 2),
        "details": details,
        "penalties": penalties,
    }


def summarize(rows: list[dict]) -> dict:
    scores = [float(r.get("score", 0)) for r in rows if "score" in r]
    tokens = [int((r.get("usage") or {}).get("total_tokens", 0)) for r in rows]
    costs = [float(r.get("cost_usd", 0) or 0) for r in rows]
    durations = [float(r.get("duration_s", 0) or 0) for r in rows]
    errors = [r for r in rows if r.get("error")]
    by_category: dict[str, list[float]] = {}
    for row in rows:
        category = str(row.get("category", "未分类"))
        if "score" in row:
            by_category.setdefault(category, []).append(float(row["score"]))
    return {
        "n": len(rows),
        "mean_score": round(sum(scores) / len(scores), 2) if scores else 0.0,
        "median_score": round(sorted(scores)[len(scores) // 2], 2) if scores else 0.0,
        "min_score": min(scores) if scores else 0.0,
        "max_score": max(scores) if scores else 0.0,
        "total_tokens": sum(tokens),
        "mean_tokens": round(sum(tokens) / len(tokens), 1) if tokens else 0.0,
        "total_cost_usd": round(sum(costs), 4),
        "total_duration_s": round(sum(durations), 1),
        "mean_duration_s": round(sum(durations) / len(durations), 1) if durations else 0.0,
        "errors": len(errors),
        "by_category": {
            k: round(sum(v) / len(v), 2) for k, v in sorted(by_category.items())
        },
    }
