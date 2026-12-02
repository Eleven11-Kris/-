"""判分器：把学生的答案变成可用的反馈。

三条原则：
  1 能算对的就精确判（选择、数值），不猜。
  2 简答题只报「要点覆盖度」，不假装能判断论证质量——
    关键词命中不等于逻辑成立，这一点必须对学生讲清楚。
  3 答错时指出**具体是哪一类误解**，而不是笼统地说「再想想」。
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from tutor.problems import Problem


class GradeResult(BaseModel):
    correct: bool | None          # None = 简答题，无法自动判定对错
    score: float                  # 0..1
    verdict: str
    matched: list[str] = Field(default_factory=list)
    missed: list[str] = Field(default_factory=list)
    feedback: str = ""
    misconception: str = ""
    needs_self_check: bool = False


_LETTER = re.compile(r"^\s*([A-Da-d])")


def _norm_choice(answer: str) -> str:
    m = _LETTER.match(answer or "")
    return m.group(1).upper() if m else ""


def _parse_number(answer: str) -> float | None:
    if answer is None:
        return None
    s = str(answer).strip().replace("，", "").replace(",", "").replace("−", "-").replace("%", "")
    try:
        return float(s)
    except ValueError:
        return None


def grade(problem: Problem, answer: str) -> GradeResult:
    if problem.kind == "choice":
        given = _norm_choice(answer)
        right = problem.answer.upper()
        if not given:
            return GradeResult(
                correct=False,
                score=0.0,
                verdict="没有读到选项",
                feedback="请填写选项字母（A / B / C / D）。",
                misconception="",
            )
        ok = given == right
        chosen_text = ""
        idx = "ABCD".find(given)
        if 0 <= idx < len(problem.options):
            chosen_text = problem.options[idx]
        return GradeResult(
            correct=ok,
            score=1.0 if ok else 0.0,
            verdict="正确" if ok else f"不对，正确答案是 {right}",
            feedback=(
                problem.explanation
                if ok
                else (f"你选的是 {given}：{chosen_text}\n\n{problem.explanation}")
            ),
            misconception="" if ok else problem.misconception,
        )

    if problem.kind == "numeric":
        v = _parse_number(answer)
        target = float(problem.answer)
        if v is None:
            return GradeResult(
                correct=False,
                score=0.0,
                verdict="没有读到数值",
                feedback="请直接填写数字，例如 0.5 或 -1。\n\n" + problem.explanation,
                misconception=problem.misconception,
            )
        tol = max(problem.tolerance, abs(target) * 1e-3)
        ok = abs(v - target) <= tol
        return GradeResult(
            correct=ok,
            score=1.0 if ok else 0.0,
            verdict="正确" if ok else f"不对，正确答案是 {target:g}",
            feedback=problem.explanation,
            misconception="" if ok else problem.misconception,
        )

    # ---- 简答题：只报要点覆盖度
    text = (answer or "").strip()
    if len(text) < 6:
        return GradeResult(
            correct=None,
            score=0.0,
            verdict="回答太短，没法判断",
            feedback="把你想到的理由展开写出来——这道题考的是推理，不是关键词。",
            needs_self_check=True,
        )
    low = text.lower()
    matched, missed = [], []
    for point in problem.rubric:
        hit = any(kw.lower() in low for kw in point.keywords)
        (matched if hit else missed).append(point.text)

    total = len(problem.rubric) or 1
    score = len(matched) / total
    verdict = f"覆盖 {len(matched)}/{total} 个要点"

    parts = []
    if matched:
        parts.append("你提到了：\n" + "\n".join(f"· {m}" for m in matched))
    if missed:
        parts.append("还差：\n" + "\n".join(f"· {m}" for m in missed))
    parts.append("参考解析：\n" + problem.explanation)
    if score < 1:
        parts.append(
            "注意：这只说明要点覆盖度，不代表论证一定成立——"
            "请对照上面的「还差」自己检查逻辑是否完整。"
        )
    return GradeResult(
        correct=None,
        score=round(score, 3),
        verdict=verdict,
        matched=matched,
        missed=missed,
        feedback="\n\n".join(parts),
        misconception=problem.misconception if score < 0.6 else "",
        needs_self_check=score < 1,
    )
