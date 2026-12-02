"""变量角色与研究方案的护栏。

评审文档的两条 P0：
  - 每一列都要有「候选角色 + 证据 + 待确认」，而不是只说「这是个数值变量」
  - 方案要是可执行的（Y / X / 键 / 合并代价 / 下一步），不是一段文字
"""

from __future__ import annotations

import pandas as pd

from finmetrics import research
from finmetrics import roles as rolemod
from finmetrics.dataio import load_dataframe, profile_dataframe, save_upload
from finmetrics.sampledata import ensure_samples
from learning import store


def _register(df: pd.DataFrame, name: str) -> str:
    raw = df.to_csv(index=False).encode("utf-8")
    dataset_id, stored = save_upload(raw, name)
    store.save_dataset(profile_dataframe(load_dataframe(stored), dataset_id, name))
    return dataset_id


def _panel() -> str:
    path = ensure_samples()["firm_panel"]
    dataset_id, stored = save_upload(path.read_bytes(), "firm_panel.csv")
    store.save_dataset(profile_dataframe(load_dataframe(stored), dataset_id, "firm_panel.csv"))
    return dataset_id


# ---------------------------------------------------------------- 变量角色

def test_every_variable_has_roles_and_evidence():
    df = load_dataframe(ensure_samples()["firm_panel"])
    prof = profile_dataframe(df, "x", "firm_panel.csv")
    out = rolemod.recommend(df, prof)
    assert len(out["variables"]) == df.shape[1]
    for v in out["variables"]:
        assert v["roles"], f"{v['name']} 没有任何候选角色"
        assert "missing_rate" in v["evidence"] and "n_unique" in v["evidence"]


def test_roles_are_always_candidates_not_decisions():
    """系统不能替学生定稿：每条都要标待确认。"""
    df = load_dataframe(ensure_samples()["firm_panel"])
    out = rolemod.recommend(df, profile_dataframe(df, "x", "firm_panel.csv"))
    assert all(v["needs_confirmation"] for v in out["variables"])


def test_constant_and_text_columns_are_excluded():
    df = pd.DataFrame(
        {
            "y": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
            "x": [2.0, 3.0, 1.0, 5.0, 4.0, 6.0],
            "site": ["A"] * 6,
            "note": ["这是一段很长的政策文本内容用于测试文本列判定" * 3] * 6,
        }
    )
    out = rolemod.recommend(df, profile_dataframe(df, "x", "t.csv"))
    kinds = {v["name"]: [r["role"] for r in v["roles"]] for v in out["variables"]}
    assert kinds["site"] == ["exclude"]
    assert kinds["note"] == ["exclude"]
    assert "y" in out["y_candidates"] and "x" in out["x_candidates"]


def test_time_invariant_variable_is_flagged_for_fe():
    """firm_size 组内不变，固定效应下估不出来——必须标出来，而不是默默放进控制变量。"""
    df = load_dataframe(ensure_samples()["firm_panel"])
    out = rolemod.recommend(df, profile_dataframe(df, "x", "firm_panel.csv"))
    size = next(v for v in out["variables"] if v["name"] == "firm_size")
    assert size["evidence"]["within_share"] == 0
    assert any("固定效应" in r["why"] for r in size["roles"])


# ---------------------------------------------------------------- 研究方案

def test_plan_does_not_use_time_key_as_regressor():
    """year 是时间键，放进右边就变成线性趋势，方案不能这么推荐。"""
    plan = research.build([_panel()], "")
    assert plan["keys"]["time"] == "year"
    assert "year" not in plan["variables"]["x"]
    assert "year" not in plan["variables"]["controls"]


def test_plan_moves_absorbed_variable_to_excluded():
    plan = research.build([_panel()], "")
    assert "firm_size" in plan["variables"]["excluded"]
    assert "firm_size" not in plan["variables"]["controls"]


def test_plan_carries_grain_and_next_actions():
    plan = research.build([_panel()], "杠杆率对企业成长的影响")
    assert plan["grain"]["structure"] == "panel"
    assert plan["grain"]["entities"] == 60 and plan["grain"]["periods"] == 8
    labels = [a["label"] for a in plan["next_actions"]]
    assert "确认变量角色" in labels


def test_plan_previews_merge_before_executing():
    """合并方案必须在执行前给出匹配率与样本损失，而不是合并完才知道。"""
    base = load_dataframe(ensure_samples()["firm_panel"])
    aux = base[["firm_id", "year"]].drop_duplicates().iloc[:400].copy()
    aux["year"] = aux["year"].astype(str)
    aux["ind"] = "银行"

    plan = research.build([_panel(), _register(aux, "aux_industry.csv")], "")
    merge = plan["merge"]
    assert merge["steps"][0]["label"] == "firm_id+year"
    assert merge["preview"]["rows_after"] == 400
    assert merge["preview"]["loss"]["rows"] == 80
    assert plan["grain"]["after_merge_rows"] == 400
    assert any("确认合并方案" in a["label"] for a in plan["next_actions"])


def test_plan_marks_primary_and_auxiliary_tables():
    base = load_dataframe(ensure_samples()["firm_panel"])
    aux = base[["firm_id", "year"]].drop_duplicates().head(100).copy()
    plan = research.build([_panel(), _register(aux, "aux_small.csv")], "")
    roles = {d["filename"]: d["role"] for d in plan["datasets"]}
    assert roles["firm_panel.csv"] == "主表"
    assert roles["aux_small.csv"] == "辅助表"
