"""练习闭环：出题 → 判分 → 更新掌握度 → 安排复习。

选题不是随机的：
  优先补「当前最弱的维度」，而不是重复已经答对的部分。
  同一个知识点连续答对三次之后才会自动跳到下一个知识点。

刻意不做的事：
  不因为「跑过一次模型」就给掌握度加分——掌握度只由答题证据驱动。
"""

from __future__ import annotations

from learning import store
from tutor import grader, knowledge, problems
from tutor import misconceptions as mc
from tutor.problems import DIMENSION_HINT, DIMENSION_LABEL, DIMENSIONS

# 没有历史记录时的入门顺序
DEFAULT_ORDER = ("ols", "se", "pvalue", "r2", "hetero", "multicollinearity", "panel", "endogeneity", "fe")


def _public(p: problems.Problem) -> dict:
    """对外暴露的题面：绝不包含答案与解析。"""
    return {
        "id": p.id,
        "concept": p.concept,
        "concept_name": (knowledge.get(p.concept).name if knowledge.get(p.concept) else p.concept),
        "dimension": p.dimension,
        "dimension_label": DIMENSION_LABEL.get(p.dimension, p.dimension),
        "dimension_hint": DIMENSION_HINT.get(p.dimension, ""),
        "kind": p.kind,
        "difficulty": p.difficulty,
        "stem": p.stem,
        "options": list(p.options),
    }


def _dimension_scores(topic: str) -> dict[str, float]:
    prof = store.profile_summary()
    row = next((t for t in prof["topics"] if t["topic"] == topic), None)
    if not row:
        return {}
    return {d: v["score"] for d, v in row["dimensions"].items()}


def _pick_concept(requested: str | None) -> tuple[str, str]:
    """返回 (知识点, 选择理由)。"""
    if requested and problems.by_concept(requested):
        return requested, "按你的选择"

    prof = store.profile_summary()
    with_problems = {p.concept for p in problems.PROBLEMS}
    ranked = [t for t in prof["topics"] if t["topic"] in with_problems]
    if ranked:
        weakest = ranked[0]
        if len(ranked) >= 2:
            return weakest["topic"], f"「{weakest['name']}」目前掌握度最低（{weakest['mastery']:.0%}），先补它"
        return weakest["topic"], f"继续巩固「{weakest['name']}」"

    for key in DEFAULT_ORDER:
        if key in with_problems:
            return key, "按入门顺序从基础概念开始"
    return problems.PROBLEMS[0].concept, "默认起点"


def _pick_dimension(topic: str, requested: str | None) -> tuple[str, str]:
    if requested in DIMENSIONS:
        return requested, "按你的选择"
    scores = _dimension_scores(topic)
    available = [d for d in DIMENSIONS if any(p.dimension == d for p in problems.by_concept(topic))]

    # 有历史记录时，先补「还没测过」的维度——没有证据不等于掌握
    if scores:
        untested = [d for d in available if d not in scores]
        if untested:
            return untested[0], f"「{DIMENSION_LABEL[untested[0]]}」这一维还没有测过"
        cand = [(d, scores[d]) for d in available if d in scores]
        if cand:
            d, sc = min(cand, key=lambda x: x[1])
            return d, f"你在「{DIMENSION_LABEL[d]}」这一维最弱（{sc:.0%}）"

    for d in available:
        return d, "从概念理解开始"
    return DIMENSIONS[0], ""


def _concept_order(requested: str | None) -> list[tuple[str, str]]:
    """候选知识点顺序：指定 > 掌握度最低 > 入门顺序 > 其余。"""
    with_problems = {p.concept for p in problems.PROBLEMS}
    if requested and requested in with_problems:
        return [(requested, "按你的选择")]

    out: list[tuple[str, str]] = []
    used: set[str] = set()
    ranked = [t for t in store.profile_summary()["topics"] if t["topic"] in with_problems]
    for t in ranked:
        if t["topic"] in used:
            continue
        used.add(t["topic"])
        why = (
            f"「{t['name']}」掌握度最低（{t['mastery']:.0%}）"
            if len(ranked) >= 2
            else f"继续巩固「{t['name']}」"
        )
        out.append((t["topic"], why))
    for key in DEFAULT_ORDER:
        if key in with_problems and key not in used:
            used.add(key)
            out.append((key, "按入门顺序从基础概念开始"))
    for key in sorted(with_problems):
        if key not in used:
            out.append((key, ""))
    return out


def _find(topic: str, dim: str, seen: set[str]) -> tuple[problems.Problem | None, str]:
    p = problems.pick(topic, dim, exclude=seen)
    if p is not None:
        return p, dim
    for d in DIMENSIONS:
        p = problems.pick(topic, d, exclude=seen)
        if p is not None:
            return p, d
    return None, dim


def next_question(
    concept: str | None = None,
    dimension: str | None = None,
    stay: bool = False,
    exclude: set[str] | None = None,
) -> dict:
    """stay=True 时只在指定知识点内换题；做完则返回 exhausted，由调用方决定是否换知识点。

    exclude 用来排除「当前正在显示的那道题」——只按「做过的题」去重的话，
    学生还没作答时点「换一题」会一直拿到同一道题。
    """
    seen = store.attempted_problem_ids() | set(exclude or ())
    order = _concept_order(concept)
    if stay and concept:
        order = order[:1]

    for topic, why_concept in order:
        dim, why_dim = _pick_dimension(topic, dimension)
        p, dim = _find(topic, dim, seen)
        if p is None:
            continue
        concept_obj = knowledge.get(topic)
        return {
            "problem": _public(p),
            "reason": "；".join(x for x in (why_concept, why_dim) if x),
            "concept": {
                "key": topic,
                "name": concept_obj.name if concept_obj else topic,
                "difficulty": concept_obj.difficulty if concept_obj else None,
                "prerequisites": list(concept_obj.prerequisites) if concept_obj else [],
            },
            "dimension_scores": _dimension_scores(topic),
            "is_review": False,
        }

    if stay and concept:
        return {
            "problem": None,
            "exhausted": True,
            "concept": concept,
            "reason": "这个知识点的题都做完了，换一个知识点继续？",
        }

    # 所有题都做过了 → 进入复习模式，挑掌握度最低的那一维重做
    topic = _concept_order(concept)[0][0]
    dim, _ = _pick_dimension(topic, dimension)
    p = problems.pick(topic, dim) or problems.pick(topic)
    if p is None:
        return {"problem": None, "reason": "题库为空"}
    concept_obj = knowledge.get(topic)
    return {
        "problem": _public(p),
        "reason": "这个知识点的题都做过了，进入复习模式",
        "concept": {
            "key": topic,
            "name": concept_obj.name if concept_obj else topic,
            "difficulty": concept_obj.difficulty if concept_obj else None,
            "prerequisites": list(concept_obj.prerequisites) if concept_obj else [],
        },
        "dimension_scores": _dimension_scores(topic),
        "is_review": True,
    }


def get_question(problem_id: str) -> dict | None:
    """按 id 直接取题（题库浏览用）。返回结构与 next_question 一致。"""
    p = problems.get(problem_id)
    if p is None:
        return None
    concept_obj = knowledge.get(p.concept)
    return {
        "problem": _public(p),
        "reason": "从题库中选取",
        "concept": {
            "key": p.concept,
            "name": concept_obj.name if concept_obj else p.concept,
            "difficulty": concept_obj.difficulty if concept_obj else None,
            "prerequisites": list(concept_obj.prerequisites) if concept_obj else [],
        },
        "dimension_scores": _dimension_scores(p.concept),
        "is_review": p.id in store.attempted_problem_ids(),
    }


def bank(concept: str | None = None) -> dict:
    """题库全貌：按知识点分组，标注每道题做没做过、每个维度有几道。"""
    seen = store.attempted_problem_ids()
    coverage = problems.coverage()
    out = []
    for key in sorted(coverage, key=lambda k: (knowledge.get(k).difficulty if knowledge.get(k) else 9, k)):
        c = knowledge.get(key)
        rows = [p for p in problems.by_concept(key)]
        done = sum(1 for p in rows if p.id in seen)
        out.append(
            {
                "key": key,
                "name": c.name if c else key,
                "difficulty": c.difficulty if c else None,
                "runnable": c.runnable if c else "explain",
                "runnable_label": knowledge.RUNNABLE_LABEL.get(c.runnable, "") if c else "",
                "total": len(rows),
                "done": done,
                "dimensions": coverage[key],
                "problems": [
                    {
                        "id": p.id,
                        "dimension": p.dimension,
                        "dimension_label": DIMENSION_LABEL.get(p.dimension, p.dimension),
                        "kind": p.kind,
                        "difficulty": p.difficulty,
                        "stem": p.stem[:60] + ("…" if len(p.stem) > 60 else ""),
                        "done": p.id in seen,
                    }
                    for p in rows
                ],
            }
        )
    return {
        "stats": problems.stats(),
        "dimensions": [
            {"key": d, "label": DIMENSION_LABEL[d], "hint": DIMENSION_HINT[d]} for d in DIMENSIONS
        ],
        "concepts": out,
        "focus": concept or (out[0]["key"] if out else ""),
    }


def submit(problem_id: str, answer: str) -> dict:
    p = problems.get(problem_id)
    if p is None:
        return {"ok": False, "error": "题目不存在"}

    result = grader.grade(p, answer)

    # 掌握度增量：正确 +1，错误 −1，简答题按要点覆盖度插值
    if result.correct is True:
        delta = 1.0
    elif result.correct is False:
        delta = -1.0
    else:
        delta = (result.score - 0.5) * 2

    score = store.bump_mastery(
        p.concept, delta, dimension=p.dimension, correct=result.correct if result.correct is not None else result.score >= 0.6
    )
    store.log_attempt(p.concept, p.dimension, p.id, result.score, result.correct)
    if result.misconception:
        store.log_misconception(
            result.misconception,
            p.concept,
            evidence={
                "problem_id": p.id,
                "dimension": p.dimension,
                "answer": (answer or "")[:120],
            },
        )

    # 答错 → 立刻给一道同知识点、同维度但不同情境的题。
    # 「再讲一遍」不如「换一个场景再判断一次」。
    followup = None
    if result.correct is False or (result.correct is None and result.score < 0.6):
        # 答错说明当前难度对他是偏高的：先降一档，再考虑换情境
        nxt = (
            problems.pick(p.concept, p.dimension, exclude={p.id}, max_difficulty=max(1, p.difficulty - 1))
            or problems.pick(p.concept, p.dimension, exclude={p.id})
            or problems.pick(p.concept, exclude={p.id})
        )
        if nxt is not None:
            followup = {"id": nxt.id, "stem": nxt.stem[:80], "dimension": nxt.dimension}

    mis = None
    if result.misconception:
        m = mc.by_key(result.misconception)
        if m:
            mis = {"key": m.key, "title": m.title, "belief": m.belief, "why_wrong": m.why_wrong}

    return {
        "ok": True,
        "problem_id": p.id,
        "concept": p.concept,
        "dimension": p.dimension,
        "dimension_label": DIMENSION_LABEL.get(p.dimension, p.dimension),
        "correct": result.correct,
        "score": result.score,
        "verdict": result.verdict,
        "feedback": result.feedback,
        "matched": result.matched,
        "missed": result.missed,
        "needs_self_check": result.needs_self_check,
        "misconception": mis,
        "followup": followup,
        "mastery_after": round(score, 3),
        "explanation": p.explanation,
    }


def profile() -> dict:
    prof = store.profile_summary()
    dims = {
        d: {
            "key": d,
            "label": DIMENSION_LABEL[d],
            "hint": DIMENSION_HINT[d],
            "avg": 0.0,
            "n": 0,
        }
        for d in DIMENSIONS
    }
    for t in prof["topics"]:
        for d, v in t.get("dimensions", {}).items():
            if d in dims:
                dims[d]["avg"] += v["score"]
                dims[d]["n"] += 1
    for d in dims.values():
        d["avg"] = round(d["avg"] / d["n"], 3) if d["n"] else 0.0

    return {
        "topics": prof["topics"],
        "dimensions": list(dims.values()),
        "weak_topics": prof["weak_topics"],
        "due": store.due_reviews(8),
        "recent": store.recent_attempts(8),
        "bank": problems.stats(),
        "coverage": problems.coverage(),
    }
