"""教学闭环测试：题库完整性、判分正确性、掌握度与复习调度。

这里最该守的两条：
  1 题库本身不能有错（答案字母越界、概念不存在、误解键不存在）
  2 掌握度只能由答题证据驱动 —— 不能因为"跑过一次模型"就涨
"""

from __future__ import annotations

import pytest

from learning import store
from tutor import grader, knowledge, misconceptions, practice, problems


@pytest.fixture(autouse=True)
def _isolated_store(tmp_path, monkeypatch):
    """每个测试用独立存储，避免互相污染。"""
    monkeypatch.setattr(store, "STORE_PATH", tmp_path / "tutor.json")
    monkeypatch.setattr(store, "_CACHE", None)
    yield
    monkeypatch.setattr(store, "_CACHE", None)


# ---------------------------------------------------------------- 题库完整性

def test_bank_is_not_empty_and_covers_four_dimensions():
    st = problems.stats()
    assert st["total"] >= 180
    assert set(st["by_dimension"]) == set(problems.DIMENSIONS)
    assert all(v >= 45 for v in st["by_dimension"].values()), st["by_dimension"]


def test_every_concept_has_all_four_dimensions():
    """15 个知识点 × 4 个维度，一个都不能缺——缺了就意味着某个维度永远测不到。"""
    cov = problems.coverage()
    assert len(cov) == len(knowledge.CONCEPTS)
    gaps = [(k, d) for k, v in cov.items() for d, n in v.items() if n == 0]
    assert not gaps, f"这些知识点/维度没有题：{gaps}"


def test_every_problem_points_to_a_real_concept():
    for p in problems.PROBLEMS:
        assert knowledge.get(p.concept) is not None, f"{p.id} 指向不存在的知识点 {p.concept}"


def test_choice_answers_are_valid_options():
    for p in problems.PROBLEMS:
        if p.kind != "choice":
            continue
        assert p.options, f"{p.id} 没有选项"
        assert p.answer in "ABCD"[: len(p.options)], f"{p.id} 的答案 {p.answer} 超出选项范围"
        assert len(p.options) == 4


def test_numeric_problems_have_parseable_answers():
    for p in problems.PROBLEMS:
        if p.kind == "numeric":
            float(p.answer)  # 不能抛异常
            assert p.tolerance >= 0


def test_short_problems_have_rubric():
    for p in problems.PROBLEMS:
        if p.kind == "short":
            assert len(p.rubric) >= 2, f"{p.id} 的评分要点太少"
            for point in p.rubric:
                assert point.keywords, f"{p.id} 的要点没有关键词"


def test_misconception_keys_exist():
    for p in problems.PROBLEMS:
        if p.misconception:
            assert misconceptions.by_key(p.misconception) is not None, f"{p.id} 的误解键 {p.misconception} 不存在"


def test_every_problem_has_explanation():
    for p in problems.PROBLEMS:
        assert len(p.explanation) >= 20, f"{p.id} 缺解析"


# ---------------------------------------------------------------- 判分

def test_choice_grading():
    p = problems.get("fe-c1")
    assert grader.grade(p, "B").correct is True
    assert grader.grade(p, "b").correct is True, "小写字母也应接受"
    wrong = grader.grade(p, "A")
    assert wrong.correct is False
    assert wrong.misconception == p.misconception


def test_choice_rejects_garbage_input():
    p = problems.get("fe-c1")
    r = grader.grade(p, "不知道")
    assert r.correct is False
    assert "选项字母" in r.feedback


def test_numeric_grading_with_tolerance():
    p = problems.get("fe-m1")  # 答案 -0.1
    assert grader.grade(p, "-0.1").correct is True
    assert grader.grade(p, "-0.10001").correct is True
    assert grader.grade(p, "0.1").correct is False
    assert grader.grade(p, "").correct is False


def test_short_answer_reports_coverage_not_truth():
    p = problems.get("fe-j1")
    full = grader.grade(p, "固定效应只能控制不随时间变化的遗漏变量，仍有反向因果，需要识别策略。")
    assert full.correct is None, "简答题不应给出对/错判定"
    assert full.score == 1.0
    assert len(full.matched) == len(p.rubric)

    partial = grader.grade(p, "因为还有遗漏变量。")
    assert partial.correct is None
    assert 0 < partial.score < 1
    assert partial.missed
    assert "要点覆盖度" in partial.feedback


def test_short_answer_too_short_is_rejected():
    p = problems.get("fe-j1")
    r = grader.grade(p, "不知道")
    assert r.score == 0.0
    assert r.needs_self_check is True


# ---------------------------------------------------------------- 掌握度

def test_mastery_only_moves_with_evidence():
    assert store.profile_summary()["topics"] == [], "初始状态不该有任何掌握度"

    score = store.bump_mastery("fe", 1.0, dimension="conceptual", correct=True)
    assert score == pytest.approx(0.9, abs=1e-6)

    score = store.bump_mastery("fe", -1.0, dimension="conceptual", correct=False)
    assert score < 0.9


def test_mastery_is_tracked_per_dimension():
    store.bump_mastery("fe", 1.0, dimension="conceptual", correct=True)
    store.bump_mastery("fe", -1.0, dimension="judgment", correct=False)
    prof = store.profile_summary()
    t = prof["topics"][0]
    assert set(t["dimensions"]) == {"conceptual", "judgment"}
    assert t["dimensions"]["conceptual"]["score"] > t["dimensions"]["judgment"]["score"]


def test_flat_mastery_migrates_to_conceptual(tmp_path):
    import json

    path = tmp_path / "old.json"
    path.write_text(
        json.dumps({"mastery": {"ols": {"score": 0.7, "attempts": 3, "updated_at": "2026-01-01T00:00:00"}}}),
        encoding="utf-8",
    )
    store.STORE_PATH = path
    store._CACHE = None
    prof = store.profile_summary()
    t = prof["topics"][0]
    assert t["topic"] == "ols"
    assert "conceptual" in t["dimensions"]
    assert t["dimensions"]["conceptual"]["score"] == pytest.approx(0.7)


def test_review_is_scheduled_after_attempt():
    store.bump_mastery("fe", 1.0, dimension="conceptual", correct=True)
    t = store.profile_summary()["topics"][0]
    assert t["dimensions"]["conceptual"]["next_review"], "应安排下一次复习"


# ---------------------------------------------------------------- 出题

def test_next_question_does_not_repeat_recently_answered():
    n1 = practice.next_question()
    assert n1["problem"]
    practice.submit(n1["problem"]["id"], "B")
    n2 = practice.next_question()
    assert n2["problem"]["id"] != n1["problem"]["id"]


def test_next_question_returns_no_answer():
    n = practice.next_question()
    body = str(n["problem"])
    assert "answer" not in body
    assert "explanation" not in body, "题面不能带解析"


def test_submit_updates_mastery_and_logs_misconception():
    n = practice.next_question("fe")
    p = n["problem"]
    # 故意选一个错误选项（A 通常不是正确答案）
    wrong = "A" if p["kind"] == "choice" else "-999"
    r = practice.submit(p["id"], wrong)
    assert r["ok"]
    assert r["correct"] is False
    prof = store.profile_summary()
    assert prof["topics"], "答错也应记录掌握度（下降）"
    assert store.recent_attempts(1)[0]["problem_id"] == p["id"]


def test_profile_reports_four_dimensions():
    practice.submit(practice.next_question("fe")["problem"]["id"], "B")
    prof = practice.profile()
    labels = [d["label"] for d in prof["dimensions"]]
    assert labels == ["概念理解", "数学理解", "模型应用", "研究判断"]
    assert prof["bank"]["total"] >= 20


# ---------------------------------------------------------------- 练习回流讲解

def test_remedy_reply_is_targeted():
    from tutor import chain

    r = chain.respond("", remedy={"concept": "fe", "dimension": "judgment", "misconception": "fe_endogeneity"})
    assert r.intent == "remedy"
    assert "固定效应" in r.answer
    assert "研究判断" in r.answer
    assert "以为固定效应解决了内生性" in r.answer
    assert "再确认一下" in r.answer
    # 不该把整章搬过来
    assert len(r.answer) < 3000


def test_remedy_without_misconception_still_gives_probe():
    from tutor import chain

    r = chain.respond("", remedy={"concept": "hetero", "dimension": "mathematical", "misconception": ""})
    assert r.intent == "remedy"
    assert "数学理解" in r.answer
    assert "再确认一下" in r.answer


def test_remedy_unknown_concept_degrades_gracefully():
    from tutor import chain

    r = chain.respond("", remedy={"concept": "not_a_concept", "dimension": "conceptual"})
    assert r.answer
    assert "没有找到" in r.answer


def test_remedy_renders_list_fields_as_bullets():
    from tutor import chain

    r = chain.respond("", remedy={"concept": "fe", "dimension": "judgment"})
    assert "('" not in r.answer, "元组字段必须转成列表，不能直接打印 Python repr"
    assert "- " in r.answer


# ---------------------------------------------------------------- 题库浏览

def test_bank_lists_all_concepts_with_counts():
    b = practice.bank()
    assert b["stats"]["total"] == len(problems.PROBLEMS)
    assert len(b["concepts"]) == len(knowledge.CONCEPTS)
    for c in b["concepts"]:
        per_dim = set(c["dimensions"].values())
        assert len(per_dim) == 1, f"{c['name']} 四个维度的题数不均衡：{c['dimensions']}"
        assert per_dim.pop() >= 3, f"{c['name']} 每个维度至少要有 3 道题"
        assert c["total"] == sum(c["dimensions"].values())


def test_bank_does_not_leak_answers():
    b = practice.bank()
    body = str(b)
    for p in problems.PROBLEMS:
        assert p.explanation[:20] not in body, "题库列表不能带解析"
    assert "answer" not in body


def test_bank_marks_done_after_attempt():
    q = practice.next_question("fe")
    practice.submit(q["problem"]["id"], "B")
    b = practice.bank()
    fe = next(c for c in b["concepts"] if c["key"] == "fe")
    assert fe["done"] == 1
    assert any(p["done"] for p in fe["problems"])


def test_get_question_returns_public_view():
    q = practice.get_question("iv-c1")
    assert q["problem"]["id"] == "iv-c1"
    assert "answer" not in str(q["problem"])
    assert q["concept"]["key"] == "iv"


def test_get_question_unknown_returns_none():
    assert practice.get_question("nope") is None


# ---------------------------------------------------------------- 概念内换题

def test_stay_keeps_within_concept():
    a = practice.next_question("iv", stay=True)
    practice.submit(a["problem"]["id"], "B")
    b = practice.next_question("iv", stay=True)
    assert b["problem"]["concept"] == "iv"
    assert b["problem"]["id"] != a["problem"]["id"]


def test_stay_reports_exhausted_when_concept_done():
    total = len(problems.by_concept("did"))
    for _ in range(total + 1):
        n = practice.next_question("did", stay=True)
        if not n.get("problem"):
            break
        practice.submit(n["problem"]["id"], "B")
    n = practice.next_question("did", stay=True)
    assert n.get("exhausted") is True
    assert "换一个知识点" in n["reason"]


def test_global_next_still_moves_across_concepts():
    for _ in range(len(problems.by_concept("r2")) + 1):
        n = practice.next_question("r2", stay=True)
        if not n.get("problem"):
            break
        practice.submit(n["problem"]["id"], "B")
    nxt = practice.next_question()
    assert nxt.get("problem") is not None
    assert nxt["problem"]["concept"] != "r2", "全局出题应在题库耗尽后换知识点"


def test_exclude_prevents_repeating_current_question():
    """换一题必须排除当前显示的那道题，否则没作答时会一直拿到同一题。"""
    a = practice.next_question("fe", stay=True)
    b = practice.next_question("fe", stay=True, exclude={a["problem"]["id"]})
    assert b["problem"]["id"] != a["problem"]["id"]
    c = practice.next_question("fe", stay=True, exclude={a["problem"]["id"], b["problem"]["id"]})
    assert c["problem"]["id"] not in {a["problem"]["id"], b["problem"]["id"]}


# ---------------------------------------------------------------- 扩库后的内容护栏

def test_no_duplicate_stems():
    """扩库最容易出的错是复制粘贴导致的重复题干。"""
    from collections import Counter

    dup = [s for s, n in Counter(p.stem for p in problems.PROBLEMS).items() if n > 1]
    assert not dup, f"重复题干：{dup[:3]}"


def test_each_dimension_has_four_questions():
    """每个知识点/维度至少 4 道，保证一个维度不会很快被做空。"""
    for concept, dims in problems.coverage().items():
        for dim, n in dims.items():
            assert n >= 4, f"{concept}/{dim} 只有 {n} 道题"


def test_answer_letter_matches_option_prefix():
    """选项以「A.」开头，答案就必须是那个字母，否则判分会对错人。"""
    for p in problems.PROBLEMS:
        if p.kind != "choice":
            continue
        assert any(o.startswith(f"{p.answer}.") for o in p.options), p.id
