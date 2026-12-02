"""预检查器与变量体检的测试。

这两块的价值全在"能不能真的拦住问题"，所以测试都是围绕
已知有缺陷的设定写的：必须报出对应的问题，且不能误报。
"""

from __future__ import annotations

import pandas as pd

from finmetrics import audit, precheck
from finmetrics.dataio import load_dataframe, profile_dataframe, resolve_dataset, save_upload
from finmetrics.sampledata import ensure_samples
from finmetrics.schema import ModelSpec


def _panel():
    path = ensure_samples()["firm_panel"]
    ds_id, _ = save_upload(path.read_bytes(), path.name)
    df = load_dataframe(resolve_dataset(ds_id))
    return ds_id, df, profile_dataframe(df, ds_id, path.name)


def _spec(**kw):
    base = dict(model="panel_fe", y="roa", x=["growth", "leverage"], entity="firm_id", time="year", se="cluster", cluster="firm_id")
    base.update(kw)
    return ModelSpec(**base)


def _keys(items):
    return {i.key for i in items}


# ---------------------------------------------------------------- 预检查

def test_precheck_flags_absorbed_variable():
    _, df, prof = _panel()
    items = precheck.run(df, _spec(x=["growth", "firm_size"]), profile=prof)
    assert "absorbed" in _keys(items)
    hit = next(i for i in items if i.key == "absorbed")
    assert hit.severity == "warn"
    assert "firm_size" in hit.message


def test_precheck_blocks_role_conflict():
    _, df, prof = _panel()
    items = precheck.run(df, _spec(y="roa", x=["roa", "growth"]), profile=prof)
    assert "role_conflict" in _keys(items)
    assert precheck.summary(items)["blocked"] is True


def test_precheck_blocks_time_conflict():
    _, df, prof = _panel()
    items = precheck.run(df, _spec(x=["growth", "year"], time_effects=True), profile=prof)
    hit = next(i for i in items if i.key == "time_conflict")
    assert hit.severity == "error"


def test_precheck_blocks_time_as_x_even_without_time_fe():
    """年份是面板索引列：不开时间 FE 也一样会 KeyError，不能只给趋势提示。"""
    _, df, prof = _panel()
    items = precheck.run(df, _spec(x=["growth", "year"], time_effects=False), profile=prof)
    hit = next(i for i in items if i.key == "time_conflict")
    assert hit.severity == "error"
    assert "索引" in hit.message


def test_precheck_warns_time_as_trend_on_cross_section():
    """横截面里年份只是线性趋势，仍然允许，给 warn 就够。"""
    _, df, prof = _panel()
    items = precheck.run(
        df,
        _spec(model="ols", x=["growth", "year"], time_effects=False, se="robust", cluster=None),
        profile=prof,
    )
    assert "time_trend" in _keys(items)


def test_precheck_blocks_entity_id_as_x():
    _, df, prof = _panel()
    items = precheck.run(df, _spec(x=["growth", "firm_id"]), profile=prof)
    assert "entity_conflict" in _keys(items)
    assert precheck.summary(items)["blocked"] is True


def test_precheck_separates_dirty_numbers_from_categories():
    """12.3% / 1,234.5 是数值列混进符号，不能让学生去做哑变量。"""
    df = pd.DataFrame(
        {
            "y": [1.0, 2.0, 3.0, 4.0, 5.0],
            "x": ["12.3%", "—", "8.1%", "9.0%", "7.2%"],
            "ind": ["A", "B", "A", "C", "B"],
        }
    )
    items = precheck.run(df, ModelSpec(model="ols", y="y", x=["x", "ind"]), profile=None)
    keys = _keys(items)
    assert "dirty_numeric" in keys
    assert "not_numeric" in keys
    dirty = next(i for i in items if i.key == "dirty_numeric")
    assert "清洗" in dirty.fix
    cat = next(i for i in items if i.key == "not_numeric")
    assert "哑变量" in cat.fix


def test_precheck_warns_binary_y():
    df = pd.DataFrame({"y": [0, 1, 0, 1, 0, 1], "x": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]})
    items = precheck.run(df, ModelSpec(model="ols", y="y", x=["x"]), profile=None)
    hit = next(i for i in items if i.key == "binary_y")
    assert hit.severity == "warn"
    assert "LPM" in hit.message


def test_precheck_warns_panel_data_run_as_ols():
    _, df, prof = _panel()
    items = precheck.run(
        df, _spec(model="ols", x=["growth", "leverage"], se="robust", cluster=None), profile=prof
    )
    hit = next(i for i in items if i.key == "panel_ignored")
    assert hit.severity == "warn"
    assert "面板" in hit.message


def test_precheck_warns_nonrobust_se_on_panel():
    _, df, prof = _panel()
    items = precheck.run(df, _spec(se="nonrobust", cluster=None), profile=prof)
    assert "se_choice" in _keys(items)


def test_precheck_blocks_cluster_without_variable():
    _, df, prof = _panel()
    items = precheck.run(df, _spec(se="cluster", cluster=None), profile=prof)
    hit = next(i for i in items if i.key == "cluster_missing")
    assert hit.severity == "error"


def test_precheck_reports_sample_loss():
    _, df, prof = _panel()
    items = precheck.run(df, _spec(), profile=prof)
    hit = next(i for i in items if i.key == "sample_loss")
    assert hit.evidence["dropped"] > 0
    assert hit.evidence["usable"] < hit.evidence["rows"]


def test_precheck_clean_spec_has_no_errors():
    _, df, prof = _panel()
    items = precheck.run(df, _spec(), profile=prof)
    assert not [i for i in items if i.severity == "error"]
    assert precheck.summary(items)["blocked"] is False


def test_precheck_blocks_missing_column():
    _, df, prof = _panel()
    items = precheck.run(df, _spec(x=["not_a_column"]), profile=prof)
    assert "missing_column" in _keys(items)
    assert precheck.summary(items)["blocked"] is True


# ---------------------------------------------------------------- 变量体检

def test_audit_detects_zero_within_variation():
    _, df, prof = _panel()
    rep = audit.run(df, prof)
    by = {v["name"]: v for v in rep["variables"]}
    assert by["firm_size"]["within_sd"] == 0
    assert by["firm_size"]["constant_within"] is True
    assert by["growth"]["within_sd"] > 0
    assert by["growth"]["within_share"] > 0


def test_audit_panel_report_is_balanced():
    _, df, prof = _panel()
    rep = audit.run(df, prof)
    p = rep["panel"]
    assert p["n_entities"] == 60
    assert p["n_periods"] == 8
    assert p["balanced"] is True
    assert p["duplicated_pairs"] == 0
    assert p["fill_rate"] == 1.0


def test_audit_reports_missing_rate():
    _, df, prof = _panel()
    rep = audit.run(df, prof)
    by = {v["name"]: v for v in rep["variables"]}
    assert by["leverage"]["missing"] > 0
    assert by["leverage"]["missing_rate"] > 0


def test_audit_flags_absorbed_variable_in_issues():
    _, df, prof = _panel()
    rep = audit.run(df, prof)
    texts = " ".join(i["text"] for i in rep["issues"] if i["var"] == "firm_size")
    assert "组内标准差为 0" in texts


def test_audit_handles_cross_section():
    df = pd.DataFrame({"a": [1.0, 2, 3, 4], "b": ["x", "y", "x", "y"]})
    rep = audit.run(df, None)
    assert rep["panel"] is None
    assert rep["n_rows"] == 4
