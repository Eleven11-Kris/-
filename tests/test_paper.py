"""论文流水线测试。

重点不是"能不能跑通"，而是三件事：
  1) 知识库审计必须诚实（占位内容不能算可用）
  2) 数字溯源必须真的能拦住无出处的数字
  3) 识别层级不够时，因果措辞必须被标记
"""

from __future__ import annotations

import json

import pandas as pd
import pytest

from finmetrics.dataio import load_dataframe, profile_dataframe, resolve_dataset, save_upload
from finmetrics.registry import estimate
from finmetrics.sampledata import ensure_samples
from finmetrics.schema import ModelSpec
from paper import battery, jfkb, tables
from paper.design import ResearchDesign, VariableSpec, design_to_spec, prefill
from paper.export import markdown_to_docx
from paper.integrity import NumberRegistry, audit


# ---------------------------------------------------------------- 知识库

def test_kb_audit_reports_usable_and_unusable():
    a = jfkb.audit()
    assert a["found"], "找不到 jf-system-v1.0"
    assert len(a["usable"]) >= 3
    assert len(a["unusable"]) >= 3
    joined = json.dumps(a["unusable"], ensure_ascii=False)
    assert "Phase 5b" in joined or "占位" in joined


def test_paragraph_patterns_are_real():
    pats = jfkb.paragraph_patterns()
    assert len(pats) >= 10
    for p in pats:
        assert p["structure"], f"{p['key']} 缺结构描述"
        assert p["frequency"] > 0
    with_examples = [p for p in pats if p["examples"]]
    assert len(with_examples) >= 8, "段落骨架应带原文例句"


def test_rubric_weights_sum_to_100():
    rb = jfkb.rubric()
    assert len(rb["dimensions"]) == 4
    assert sum(d["weight"] for d in rb["dimensions"]) == 100
    assert jfkb.decision_for(88)["decision"].lower().startswith("accept")
    assert jfkb.decision_for(50)["decision"].lower().startswith("reject")


def test_journal_styles_flagged_as_placeholder():
    a = jfkb.audit()
    hit = [u for u in a["unusable"] if "journal-styles" in u["asset"]]
    assert hit, "期刊风格文件是占位，必须被标为不可用"


# ---------------------------------------------------------------- 溯源

def test_registry_traces_registered_number():
    reg = NumberRegistry()
    tok = reg.add(1.5039, "run:abc:growth.coef", 4)
    rep = audit(f"系数为 {tok}。", reg, "相关性")
    assert rep["n_untraced"] == 0
    assert rep["coverage"] == 1.0
    assert rep["passed"]


def test_registry_catches_fabricated_number():
    reg = NumberRegistry()
    reg.add(1.5039, "run:abc:growth.coef", 4)
    rep = audit("系数为 1.5039，另有一处 9.8765 无出处。", reg, "相关性")
    assert rep["n_untraced"] == 1
    assert rep["untraced"][0]["token"] == "9.8765"
    assert not rep["passed"]


def test_battery_skips_individual_cluster_without_entity():
    """横截面没有个体标识，不能再排一条注定失败的「个体聚类」。"""
    from finmetrics.dataio import load_dataframe
    from finmetrics.sampledata import ensure_samples

    df = load_dataframe(ensure_samples()["cross_section"])
    spec = ModelSpec(model="ols", y="return_annual", x=["momentum"], se="robust")
    skipped: list[dict] = []
    cases = battery.build(spec, df, entity=None, time=None, skipped=skipped)
    assert all(c.key != "se_cluster" for c in cases)
    assert any(s["key"] == "se_cluster" and "横截面" in s["reason"] for s in skipped)


def test_summary_says_failed_cases_are_not_counted():
    ok = battery.CaseResult(
        "a", "不纳入控制变量", "设定层", "", "ok", "r1", "momentum",
        coef=1.0, se=0.1, pvalue=0.01, nobs=300, verdict="稳健（1% 显著）",
    )
    bad = battery.CaseResult("b", "缩尾处理", "样本层", "", "failed", "", "momentum", error="boom")
    s = battery.summarize([ok, bad], 1.0)
    assert "未能估计" in s["overall"]
    assert s["n_failed"] == 1


def test_structural_numbers_are_not_flagged():
    reg = NumberRegistry()
    rep = audit("表 4 报告结果，在 5% 水平上显著，共 3 列。", reg, "相关性")
    assert rep["n_untraced"] == 0


def test_year_is_structural_not_a_fabricated_number():
    """样本区间里的年份不是数据断言，不该被判「无出处」。"""
    rep = audit("样本区间为 2016—2023 年。", NumberRegistry(), "相关性")
    assert rep["n_untraced"] == 0


def test_integer_count_does_not_fuzzy_match_neighbour():
    """481 不能因为注册表里有 480 就算「有出处」。"""
    reg = NumberRegistry()
    reg.add(480, "run:x:nobs", 0)
    rep = audit("样本量为 481。", reg, "相关性")
    assert rep["n_untraced"] == 1


def test_percentage_does_not_match_raw_value():
    """12.3% 不能命中一个 12.3 的系数。"""
    reg = NumberRegistry()
    reg.add(12.3, "run:x:coef", 4)
    rep = audit("占比为 12.3%。", reg, "相关性")
    assert rep["n_untraced"] == 1


def test_registered_percentage_is_traceable():
    """按百分数登记的数值必须能命中，不能因为带 % 就判无出处。"""
    reg = NumberRegistry()
    token = reg.add(27.1, "run:x:dev_pct", 1, suffix="%")
    assert token == "27.1%"
    rep = audit("偏离基准 +27.1%。", reg, "相关性")
    assert rep["n_untraced"] == 0


def test_display_rounded_value_is_traceable():
    """表格按 3 位显示、登记按 4 位时，不能把正确舍入的数字判成伪造。"""
    reg = NumberRegistry()
    reg.add(0.1624, "run:x:p", 4)
    rep = audit("p = 0.162。", reg, "相关性")
    assert rep["n_untraced"] == 0


def test_untraced_context_does_not_match_longer_number():
    """0.777 的上下文不能抓成正文里的 0.7777。"""
    rep = audit("正文 p = 0.7777。\n\n| 0.777 |", NumberRegistry(), "相关性")
    hit = next(u for u in rep["untraced"] if u["token"] == "0.777")
    assert "0.7777" not in hit["context"]
    assert "|" in hit["context"]


def test_causal_language_flagged_when_identification_is_association():
    reg = NumberRegistry()
    reg.add(0.42, "run:x:coef", 4)
    rep = audit("杠杆率导致盈利能力下降 0.42 个单位。", reg, "相关性")
    assert rep["causal_flags"], "相关性层级下不应允许带数字的因果断言"
    assert not rep["passed"]


def test_causal_language_allowed_when_identification_is_causal():
    reg = NumberRegistry()
    reg.add(0.42, "run:x:coef", 4)
    rep = audit("杠杆率导致盈利能力下降 0.42 个单位。", reg, "因果")
    assert not rep["causal_flags"]


def test_negated_causal_sentence_is_not_flagged():
    reg = NumberRegistry()
    reg.add(0.42, "run:x:coef", 4)
    rep = audit("该结果不能解读为因果效应，系数为 0.42。", reg, "相关性")
    assert not rep["causal_flags"]


# ---------------------------------------------------------------- 设计

def _cross_section_dataset() -> str:
    from finmetrics.dataio import save_upload
    from finmetrics.sampledata import ensure_samples

    did, _ = save_upload(ensure_samples()["cross_section"].read_bytes(), "prefill_proj.csv")
    return did


def test_prefill_inherits_project_title_and_question():
    import workspace

    from app.main import PrefillIn, paper_prefill

    did = _cross_section_dataset()
    p = workspace.create("规模与收益", "规模是否影响年度收益", did)
    try:
        out = paper_prefill(
            PrefillIn(
                dataset_id=did, y="return_annual", x=["momentum"], controls=[],
                project_id=p["project_id"],
            )
        )
        assert out["title"] == "规模与收益"
        assert out["question"] == "规模是否影响年度收益"
    finally:
        workspace.remove(p["project_id"])


def test_paper_run_returns_422_when_design_incomplete():
    from fastapi import HTTPException

    from app.main import PaperIn, paper_run
    from finmetrics.dataio import load_dataframe, profile_dataframe, resolve_dataset

    did = _cross_section_dataset()
    df = load_dataframe(resolve_dataset(did))
    prof = profile_dataframe(df, did, "prefill_proj.csv")
    design = json.loads(prefill(df, prof, "return_annual", ["momentum"], []).model_dump_json())
    with pytest.raises(HTTPException) as exc:
        paper_run(PaperIn(design=design, model="ols", se="robust"))
    assert exc.value.status_code == 422
    assert "研究设计还缺" in exc.value.detail["error"]

def _profile(name: str = "firm_panel"):
    path = ensure_samples()[name]
    ds_id, _ = save_upload(path.read_bytes(), path.name)
    df = load_dataframe(resolve_dataset(ds_id))
    return ds_id, df, profile_dataframe(df, ds_id, path.name)


def test_design_readiness_blocks_without_variables():
    d = ResearchDesign(title="空设计")
    r = d.readiness()
    assert r["score"] < 0.3
    assert not r["can_draft"]
    fields = {b["field"] for b in r["blockers"]}
    assert {"y", "x"} <= fields


def test_prefill_picks_panel_and_controls():
    _, df, prof = _profile()
    d = prefill(df, prof, y="roa", x=["growth", "leverage"], controls=None)
    assert d.entity == "firm_id" and d.time == "year"
    assert d.y == "roa" and d.xs == ["growth", "leverage"]
    assert d.controls, "未指定控制变量时应自动补"


def test_design_to_spec_carries_all_variables():
    _, df, prof = _profile()
    d = prefill(df, prof, y="roa", x=["growth"], controls=["leverage"])
    spec = design_to_spec(d, model="panel_fe", se="cluster")
    assert spec.y == "roa"
    assert spec.x == ["growth", "leverage"]
    assert spec.entity == "firm_id"
    assert spec.cluster == "firm_id"
    assert spec.entity_effects is True


# ---------------------------------------------------------------- 表格

def test_regression_table_has_two_rows_per_variable():
    _, df, _ = _profile()
    spec = ModelSpec(model="panel_fe", y="roa", x=["growth", "leverage"], entity="firm_id", time="year", se="cluster", cluster="firm_id")
    res = estimate(df, spec)
    md = tables.regression_table([tables.RegColumn("基准", res, fe_entity=True, se_desc="聚类")], title="表 4")
    assert "表 4" in md
    assert "成长性" not in md  # 没有传 labels 时应显示原始变量名
    assert "growth***" in md or "growth" in md
    # 每个变量两行：系数行 + 括号标准误行
    assert md.count("| (") == 2
    assert "观测数" in md and "个体固定效应" in md


def test_descriptive_table_registers_numbers():
    _, df, _ = _profile()
    reg = NumberRegistry()
    md = tables.descriptive_table(df, ["roa", "growth"], reg=reg)
    assert "均值" in md
    assert len(reg.items) >= 10
    rep = audit(md, reg, "相关性")
    assert rep["n_untraced"] == 0, f"描述统计表的数字应全部可溯源：{rep['untraced']}"


# ---------------------------------------------------------------- 稳健性编排

def test_battery_covers_four_threat_types():
    _, df, prof = _profile()
    d = prefill(df, prof, y="roa", x=["growth", "leverage"], controls=None)
    spec = design_to_spec(d)
    cases = battery.build(spec, df, entity=d.entity, time=d.time)
    threats = {c.threat for c in cases}
    assert {"标准误层", "设定层", "样本层", "度量层"} <= threats
    # 混合 OLS 是教学对照，不参与稳健性判定
    pooled = [c for c in cases if c.key == "pooled"]
    assert pooled and pooled[0].purpose == "illustration"


def test_judge_detects_sign_flip():
    base = estimate(
        pd.DataFrame({"y": [1.0, 2, 3, 4, 5, 6], "x": [1.0, 2, 3, 4, 5, 6]}),
        ModelSpec(model="ols", y="y", x=["x"]),
    )
    alt = estimate(
        pd.DataFrame({"y": [6.0, 5, 4, 3, 2, 1], "x": [1.0, 2, 3, 4, 5, 6]}),
        ModelSpec(model="ols", y="y", x=["x"]),
    )
    assert battery.judge(base, alt, "x") == "方向反转"


# ---------------------------------------------------------------- 端到端

def test_pipeline_produces_paper_with_full_traceability(tmp_path, monkeypatch):
    from paper import pipeline

    monkeypatch.setattr(pipeline, "PAPERS_DIR", tmp_path / "papers")

    ds_id, df, prof = _profile()
    d = prefill(df, prof, y="roa", x=["growth", "leverage"], controls=[])
    d.title = "测试论文"
    d.question = "成长性与盈利能力的关系如何？"
    d.gap = "既有研究多用截面数据"
    d.hypothesis = "成长性与盈利能力正相关"
    d.identification = "相关性"
    d.identification_note = "固定效应吸收个体特征"
    d.sample_desc = "60 家企业 8 年平衡面板"
    d.data_source = "firm_panel.csv"
    d.mechanism = "规模扩张摊薄固定成本"
    d.heterogeneity = ["firm_size"]
    d.variables = [
        VariableSpec(name="roa", role="y", label="盈利能力", measure="资产收益率"),
        VariableSpec(name="growth", role="x", label="成长性", measure="营业收入增长率"),
        VariableSpec(name="leverage", role="x", label="杠杆率", measure="总负债/总资产"),
        VariableSpec(name="firm_size", role="heterogeneity", label="企业规模", measure="规模"),
    ]

    m = pipeline.run_pipeline(d, model="panel_fe", se="cluster")

    assert m.get("error") is None, m.get("error")
    assert m["n_runs"] >= 5
    assert m["integrity"]["coverage"] == 1.0, m["integrity"]["untraced"]
    assert m["integrity"]["passed"], m["integrity"]["verdict"]
    assert not m["integrity"]["causal_flags"]

    # 正文必须包含九节
    for title in ["摘要", "引言", "文献回顾", "数据与变量", "模型设定", "实证结果", "稳健性", "机制", "结论"]:
        assert title in m["markdown"], f"缺少章节：{title}"

    # 已知 DGP 的真实系数是 1.5，FE 应能复原
    assert "1.50" in m["markdown"]

    # 指定了异质性维度，就要有一张「高组 vs 低组」的均值差异表：
    # 分组回归的系数差异，只有在两组基线可比时才读得懂
    assert "分组的均值差异" in m["markdown"], "缺分组描述统计表"
    assert "p 值来自 Welch t 检验" in m["markdown"]

    from pathlib import Path

    for f in ["paper.md", "paper.docx", "tables.tex", "integrity.json", "trace.json", "manifest.json"]:
        p = Path(m["files"]["dir"]) / f
        assert p.exists(), f"缺少产物 {f}"
        assert p.stat().st_size > 0


def test_export_docx_builds_three_line_tables(tmp_path):
    md = "# 标题\n\n## 一、引言\n\n正文一段。\n\n| 变量 | 系数 |\n|---|---|\n| x | 1.0 |\n"
    out = tmp_path / "t.docx"
    markdown_to_docx(md, out, title="标题")
    import docx

    doc = docx.Document(str(out))
    assert len(doc.tables) == 1
    assert doc.tables[0].cell(0, 0).text == "变量"
    assert any("正文一段" in p.text for p in doc.paragraphs)
