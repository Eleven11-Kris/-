"""源码审查（P0）落地的护栏。

每条对应审查文档里的一个具体问题，失败信息写清「防的是什么」。
"""

from __future__ import annotations

import pandas as pd
import pytest
from fastapi import HTTPException

from finmetrics import eligibility, precheck, registry
from finmetrics.schema import ModelSpec
from finmetrics.sampledata import make_firm_panel


def _panel():
    return make_firm_panel()


# ---------------------------------------------------------------- 后端强制预检查

def test_run_endpoint_rejects_blocked_spec_without_frontend():
    """审查 P0-1：直接调接口也必须被拦住，前端不是安全边界。"""
    from app.main import RunIn, analysis_run
    from finmetrics import dataio
    from finmetrics.sampledata import ensure_samples

    path = ensure_samples()["firm_panel"]
    dataset_id, stored = dataio.save_upload(path.read_bytes(), "firm_panel.csv")
    df = dataio.load_dataframe(stored)
    from learning import store

    store.save_dataset(dataio.profile_dataframe(df, dataset_id, "firm_panel.csv"))

    # y 同时出现在 x 里 —— 结构性错误，前端会拦，后端也必须有
    spec = ModelSpec(model="ols", y="growth", x=["growth", "leverage"], se="nonrobust")
    with pytest.raises(HTTPException) as exc:
        analysis_run(RunIn(dataset_id=dataset_id, spec=spec))
    assert exc.value.status_code == 422
    detail = exc.value.detail
    assert detail["error"] == "precheck_blocked"
    assert detail["items"], "必须把具体条目一并返回，否则前端没法展示修复建议"
    assert all("fix" in i for i in detail["items"])


def test_diagnose_maps_absorbed_error_to_actionable_fixes():
    """审查 P0-3：失败要能说清发生了什么、为什么、怎么修。"""
    d = precheck.diagnose("AbsorbingEffectError: firm_size is absorbed by entity effects")
    assert "固定效应" in d["what"]
    assert d["why"]
    assert len(d["fixes"]) >= 2
    assert d["raw"]


def test_diagnose_unknown_error_still_gives_next_step():
    d = precheck.diagnose("something totally unexpected")
    assert d["what"] == "估计没有完成"
    assert d["fixes"]


# ---------------------------------------------------------------- 四档模型状态

def test_panel_marks_fe_recommended_and_re_assumption():
    """审查 P0-2：能跑 ≠ 推荐。"""
    el = eligibility.analyse(_panel())
    by = {m.model: m for m in el.models}
    assert by["panel_fe"].status == "recommended"
    assert by["panel_re"].status == "assumption"
    assert by["panel_pooled"].status == "assumption"
    # 每个可用模型都要有一句话理由
    assert all(by[k].reason for k in ("panel_fe", "panel_re", "panel_pooled"))


def test_text_data_marks_every_model_avoid():
    df = pd.DataFrame(
        {
            "标题": [f"通知{i}" for i in range(30)],
            "摘要": ["正文内容" * 60 + str(i) for i in range(30)],
            "正文": ["段落" * 200 + str(i) for i in range(30)],
            "字数": [600 + i % 50 for i in range(30)],
        }
    )
    el = eligibility.analyse(df)
    assert el.structure == "text"
    assert all(m.status == "avoid" for m in el.models)
    assert not any(m.allowed for m in el.models)


def test_cross_section_recommends_ols():
    df = pd.DataFrame(
        {
            "y": [i * 0.7 + (i % 5) for i in range(60)],
            "x": [i % 12 for i in range(60)],
            "z": [i % 7 for i in range(60)],
        }
    )
    el = eligibility.analyse(df)
    by = {m.model: m for m in el.models}
    assert by["ols"].status == "recommended"


# ---------------------------------------------------------------- 设计阶段的强制项

def _design(**kw):
    from paper.design import ResearchDesign, VariableSpec

    base = dict(
        title="t",
        question="q",
        gap="g",
        hypothesis="h",
        identification="相关性",
        identification_note="固定效应吸收个体特征",
        sample_desc="s",
        data_source="d",
        mechanism="m",
        variables=[
            VariableSpec(name="y", role="y", label="y", measure="m"),
            VariableSpec(name="x", role="x", label="x", measure="m"),
        ],
    )
    base.update(kw)
    return ResearchDesign(**base)


def test_causal_design_without_identification_note_is_blocked():
    """审查 P0：主张因果却没有识别策略，不能放行。"""
    d = _design(identification="因果", identification_note="")
    fields = [b["field"] for b in d.readiness()["blockers"]]
    assert "identification_note" in fields


def test_auto_suggested_control_needs_reason_only_while_kept():
    from paper.design import VariableSpec

    ctrl = VariableSpec(name="size", role="control", label="size", measure="m")
    kept = _design(variables=[*_design().variables, ctrl], suggested={"size": "数值变量"})
    assert "control_reason" in [b["field"] for b in kept.readiness()["blockers"]]

    kept.control_reason = "规模同时影响成长与杠杆"
    assert "control_reason" not in [b["field"] for b in kept.readiness()["blockers"]]

    # 学生把系统建议的变量删掉 → 不再要求解释
    dropped = _design(suggested={"size": "数值变量"})
    assert "control_reason" not in [b["field"] for b in dropped.readiness()["blockers"]]


# ---------------------------------------------------------------- 教学闭环三点

def test_wrong_answer_returns_followup_question():
    """审查 四：错题后自动给同知识点、不同情境的新题。"""
    from tutor import practice

    q = practice.next_question("fe")
    r = practice.submit(q["problem"]["id"], "A")
    assert r["correct"] is False
    assert r["followup"] is not None
    assert r["followup"]["id"] != q["problem"]["id"]


def test_misconception_records_evidence():
    from learning import store
    from tutor import practice

    # 固定用一道已知绑定误解的题，避免受其他测试的作答记录影响
    q = {"problem": {"id": "fe-c1"}}
    r = practice.submit("fe-c1", "A")
    key = (r["misconception"] or {}).get("key")
    assert key, "这道题应当命中一个误解"
    prof = store.profile_summary()
    hit = next(m for m in prof["misconceptions"] if m["key"] == key)
    assert hit["evidence"], "误解记录必须带证据，不能只有次数"
    assert hit["evidence"][-1]["problem_id"] == q["problem"]["id"]


def test_mastery_explains_itself():
    from learning import store
    from tutor import practice

    q = practice.next_question("fe")
    practice.submit(q["problem"]["id"], "B")
    topic = next(t for t in store.profile_summary()["topics"] if t["topic"] == q["problem"]["concept"])
    ex = topic["explain"]
    assert ex["answered"] >= 1
    assert "答" in ex["summary"]
    assert ex["next_review"], "安排复习时间才能解释这个分数的后续动作"


# ---------------------------------------------------------------- 解读前置作答

def test_critique_flags_causal_claim_without_identification():
    from tutor import chain

    df = _panel()
    spec = ModelSpec(
        model="panel_fe", y="growth", x=["leverage"], entity="firm_id", time="year", se="nonrobust"
    )
    res = registry.estimate(df, spec)
    reply = chain.respond("", result=res, critique={"view": "杠杆降低成长", "kind": "因果", "diag": ""})
    assert reply.intent == "critique"
    assert "因果" in reply.answer
    assert reply.probe == "", "助手模式不再用反问收尾"
