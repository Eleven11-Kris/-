"""合并逻辑的护栏。

每条对应评审文档里点名的一个风险，失败信息写清「防的是什么」：
  1 检测用规范化、合并用原始列 —— 判断能匹配，实际合并不上
  2 多键合并只统计第一个键 —— 组合覆盖率被高估
  3 内连接丢样本但说不出丢了谁
  4 同名变量冲突被静默丢弃
  5 只能识别同名键
"""

from __future__ import annotations

import pandas as pd
import pytest

from finmetrics import merge as m


def _left():
    return pd.DataFrame(
        {
            "firm_id": ["F1", "F1", "F2", "F3"],
            "year": [2016, 2017, 2016, 2016],
            "roa": [1.0, 2.0, 3.0, 4.0],
            "size": [10.0, 11.0, 12.0, 13.0],
        }
    )


def _right():
    # year 是字符串、还带 .0 尾巴；少 F3 多 F9 —— 制造样本损失
    return pd.DataFrame(
        {
            "firm_id": ["F1", "F1", "F2", "F9"],
            "year": ["2016", "2017", "2016.0", "2016"],
            "lev": [0.4, 0.5, 0.6, 0.9],
        }
    )


# ---------------------------------------------------------------- 键识别

def test_composite_key_ranks_first_for_panel_data():
    """面板数据的观测单位是 企业 × 年度，组合键必须排在单列前面。"""
    keys = m.detect_keys(_left(), _right())
    assert keys[0]["keys_a"] == ["firm_id", "year"]
    assert keys[0]["one_to_one"] is True


def test_single_column_coverage_would_overstate_combination():
    """防的是「firm_id 全命中就以为合并没问题」：组合键覆盖率必须更低。"""
    left = pd.DataFrame(
        {"firm_id": ["F1", "F1", "F2", "F2"], "year": [2016, 2017, 2016, 2017], "roa": [1.0, 2.0, 3.0, 4.0]}
    )
    right = pd.DataFrame(
        {"firm_id": ["F1", "F1", "F2", "F2"], "year": [2016, 2017, 2016, 2018], "lev": [0.1, 0.2, 0.3, 0.4]}
    )
    plan = m.plan(left, right)
    by_name = {k["column"]: k for k in plan["keys"]}
    assert by_name["firm_id"]["overlap"] == 1.0, "单看企业代码是全覆盖"
    assert plan["preview"]["key_coverage"] < 1.0, "企业 × 年度 才暴露缺口"


def test_semantic_key_is_only_a_suggestion():
    """不同名但同概念的键只作候选，必须人工确认。"""
    aux = pd.DataFrame({"stock_code": ["F1", "F2", "F3"], "ind": ["银行", "证券", "保险"]})
    keys = m.detect_keys(_left(), aux)
    semantic = [k for k in keys if k["semantic"]]
    assert semantic, "firm_id ↔ stock_code 应该被提出来"
    assert all(k["needs_confirmation"] for k in semantic)


# ---------------------------------------------------------------- 键规范化

def test_int_and_string_keys_actually_merge():
    """防的是旧版的假匹配：检测说能对上，pandas 合并却一行都匹配不上。"""
    out, summary = m.merge(_left(), _right(), ["firm_id", "year"], how="inner")
    assert len(out) == 3, "整数 year 与字符串 year 必须真的匹配上"
    assert summary["key_coverage"] == 0.75


def test_normalization_handles_float_suffix_and_spaces():
    """「2016.0」和「 2016 」是同一个年份，规范化必须同时处理。"""
    right = pd.DataFrame({"firm_id": ["F1"], "year": [" 2016.0 "], "lev": [0.4]})
    out, _ = m.merge(_left(), right, ["firm_id", "year"], how="inner")
    assert len(out) == 1 and out.iloc[0]["lev"] == 0.4


def test_merge_does_not_duplicate_key_columns():
    """键列在结果里只能有一份，不能被 suffixes 拆成 year / year_b。"""
    out, _ = m.merge(_left(), _right(), ["firm_id", "year"], how="inner")
    assert list(out.columns) == ["firm_id", "year", "roa", "size", "lev"]


# ---------------------------------------------------------------- 预览与代价

def test_preview_names_dropped_entities_and_periods():
    """防的是「丢了 1 行」这种说了等于没说的提示：要能点名企业和年份。"""
    prev = m.plan(_left(), _right())["preview"]
    assert prev["loss"]["rows"] == 1
    assert prev["loss"]["firm_id"]["distinct"] == 1
    assert prev["loss"]["firm_id"]["top"][0]["value"] == "F3"
    assert prev["loss"]["year"]["distinct"] >= 1


def test_notes_explain_the_loss_in_words():
    _, summary = m.merge(_left(), _right(), ["firm_id", "year"], how="inner")
    notes = m.notes(summary)
    assert any("被排除" in n for n in notes)
    assert any("匹配 75%" in n for n in notes)
    # 前端拿这两个字段画「行数 A + B → N」，重构时不能弄丢
    assert summary["rows_before"] == {"a": 4, "b": 4}
    assert summary["rows_after"] == 3


def test_grain_warns_when_rows_expand():
    """一对多会让粒度变掉，预览必须说出来，而不是只报行数。"""
    left = pd.DataFrame({"firm_id": ["F1", "F1"], "year": [2016, 2016], "roa": [1.0, 2.0]})
    right = pd.DataFrame({"firm_id": ["F1", "F1", "F1"], "year": [2016, 2016, 2016], "lev": [0.1, 0.2, 0.3]})
    prev = m.preview(left, right, ["firm_id", "year"])
    assert prev["rows_after"] == 6
    assert "扩行" in prev["grain"]


def test_left_join_keeps_all_primary_rows():
    out, summary = m.merge(_left(), _right(), ["firm_id", "year"], how="left")
    assert len(out) == len(_left())
    assert summary["rows_after"] == len(_left())


# ---------------------------------------------------------------- 同名冲突

def test_conflict_policy_keep_left():
    right = _right().assign(roa=[9.0, 9.0, 9.0, 9.0])
    out, summary = m.merge(_left(), right, ["firm_id", "year"], conflict_policy="keep_left")
    assert summary["conflict_columns"] == ["roa"]
    assert out.iloc[0]["roa"] == 1.0


def test_conflict_policy_keep_right():
    right = _right().assign(roa=[9.0, 9.0, 9.0, 9.0])
    out, _ = m.merge(_left(), right, ["firm_id", "year"], conflict_policy="keep_right")
    assert out.iloc[0]["roa"] == 9.0


def test_conflict_policy_rename_both_keeps_both():
    right = _right().assign(roa=[9.0, 9.0, 9.0, 9.0])
    out, _ = m.merge(_left(), right, ["firm_id", "year"], conflict_policy="rename_both")
    assert "roa" in out.columns and "roa_b" in out.columns


def test_unknown_key_raises_actionable_error():
    with pytest.raises(ValueError) as exc:
        m.merge(_left(), _right(), ["firm_id", "nope"])
    assert "nope" in str(exc.value)


def test_different_named_keys_are_coalesced():
    """不同名键合并后，主表的键列要补上辅助表那一侧的值，不能留空。"""
    aux = pd.DataFrame({"stock_code": ["F1", "F2", "F8"], "year": [2016, 2016, 2016], "ind": ["银行", "证券", "保险"]})
    out, _ = m.merge(_left(), aux, [{"a": "firm_id", "b": "stock_code"}, {"a": "year", "b": "year"}], how="outer")
    assert "F8" in set(out["firm_id"])
    assert out["firm_id"].notna().all()


# ---------------------------------------------------------------- 多数据源

MAIN = pd.DataFrame({"firm_id": ["F1", "F1", "F2"], "year": [2016, 2017, 2016], "roa": [1.0, 2.0, 3.0]})
LEV_FULL = pd.DataFrame({"firm_id": ["F1", "F1", "F2"], "year": [2016, 2017, 2016], "lev": [0.4, 0.5, 0.6]})
LEV_PART = pd.DataFrame({"firm_id": ["F1", "F2"], "year": [2016, 2016], "lev": [0.4, 0.6]})
IND = pd.DataFrame({"firm_id": ["F1", "F2"], "ind": ["银行", "证券"]})
MACRO = pd.DataFrame({"year": [2016, 2017], "gdp": [6.1, 6.9]})


def test_chain_merges_all_sources_in_order():
    """研究数据从来不止两份：财务 + 股权 + 宏观要能一次并完。"""
    out, steps = m.chain([("主表", MAIN), ("杠杆", LEV_FULL), ("行业", IND), ("宏观", MACRO)])
    assert len(steps) == 3 and all(s["ok"] for s in steps)
    assert {"roa", "lev", "ind", "gdp"} <= set(out.columns)
    assert len(out) == 3


def test_chain_reports_each_step_separately():
    """每一步都要能单独回答「匹配多少、丢了什么」，而不是只给一个最终行数。"""
    _, steps = m.chain([("主表", MAIN), ("杠杆", LEV_PART), ("行业", IND)])
    assert steps[0]["label"] == "firm_id+year"
    assert steps[0]["preview"]["key_coverage"] == round(2 / 3, 4)
    assert steps[0]["preview"]["loss"]["rows"] == 1
    assert steps[1]["candidates"], "每一步都要带上候选键，方便学生换"


def test_chain_marks_source_without_key_as_unusable():
    """并进来的表如果找不到键，要明确标出并跳过，不能悄悄丢掉。"""
    stray = pd.DataFrame({"x": [1, 2], "y": [3, 4]})
    out, steps = m.chain([("主表", MAIN), ("无关表", stray)])
    assert steps[-1]["ok"] is False
    assert "连接键" in steps[-1]["reason"]
    assert "x" not in out.columns


def test_chain_respects_key_override():
    """学生可以把某一步的键换掉，预览要按他选的键重算（单键会把重复企业撑成多行）。"""
    dup = pd.DataFrame({"firm_id": ["F1", "F1", "F2"], "seg": ["a", "b", "c"]})
    out, steps = m.chain([("主表", MAIN), ("分部", dup)], overrides={0: [{"a": "firm_id", "b": "firm_id"}]})
    assert steps[0]["label"] == "firm_id"
    assert len(out) == 5, "F1 两行 × 两行 + F2 一行 × 一行"
