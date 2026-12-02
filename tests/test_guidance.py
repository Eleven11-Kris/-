"""「学生第一眼该做什么」的护栏。

对应评审里的七条：默认配置、时间变量混入普通变量、主任务入口、
合并来源解释、概览优先级、预检查的可读性、项目与下一步的衔接。
"""

from __future__ import annotations

import pandas as pd

from app.main import _todos, dataset_variables
from finmetrics import precheck, roles
from finmetrics.dataio import load_dataframe, profile_dataframe, save_upload
from finmetrics.sampledata import ensure_samples
from finmetrics.schema import ModelSpec
from learning import store


def _panel_df():
    return load_dataframe(ensure_samples()["firm_panel"])


def _register(df: pd.DataFrame, name: str) -> str:
    dataset_id, stored = save_upload(df.to_csv(index=False).encode("utf-8"), name)
    store.save_dataset(profile_dataframe(load_dataframe(stored), dataset_id, name))
    return dataset_id


# ---------------------------------------------------------------- 默认配置

def test_default_config_is_panel_fe_with_cluster_se():
    """面板数据默认就该是固定效应 + 企业聚类，而不是常规标准误。"""
    df = _panel_df()
    v = roles.model_candidates(df, profile_dataframe(df, "x", "firm_panel.csv"))
    assert v["recommended"]["model"] == "panel_fe"
    assert v["recommended"]["se"] == "cluster"
    assert v["recommended"]["cluster"] == "firm_id"


def test_absorbed_variable_is_not_in_default_model():
    """firm_size 组内不变，默认不该进模型；但要能被解释，不是被藏起来。"""
    df = _panel_df()
    v = roles.model_candidates(df, profile_dataframe(df, "x", "firm_panel.csv"))
    assert "firm_size" in v["absorbed"]
    assert "firm_size" not in v["recommended"]["x"]


# ---------------------------------------------------------------- 时间变量

def test_year_is_not_a_y_candidate():
    """年份能当数值算，但把「年份」当因变量是机械设定。"""
    df = _panel_df()
    v = roles.model_candidates(df, profile_dataframe(df, "x", "firm_panel.csv"))
    assert "year" not in v["y"]


def test_time_fields_are_grouped_separately():
    df = _panel_df()
    v = roles.model_candidates(df, profile_dataframe(df, "x", "firm_panel.csv"))
    assert v["x_time"] == ["year"]
    assert "year" not in v["x_numeric"]


def test_variables_endpoint_serves_the_same_plan():
    """计量页只认这一个接口，避免前端自己再猜一遍。"""
    did = _register(_panel_df(), "guide_panel.csv")
    v = dataset_variables(did)
    assert v["recommended"]["y"] == "roa"
    assert v["entity"] == "firm_id" and v["time"] == "year"


# ---------------------------------------------------------------- 预检查

def test_every_precheck_item_has_a_plain_sentence():
    """每条检查都要有一句人话，学生不用先读懂技术解释。"""
    df = _panel_df()
    spec = ModelSpec(model="panel_fe", y="roa", x=["growth", "firm_size"], entity="firm_id", time="year", se="nonrobust")
    items = precheck.run(df, spec)
    assert items
    assert all(i.plain for i in items), "每条都要有 plain"


# ---------------------------------------------------------------- 概览优先级

def test_todos_lead_with_the_failure():
    latest = {"status": "failed"}
    todos = _todos(latest, None, {"items": []}, 0)
    assert todos[0]["level"] == "error"
    assert todos[0]["view"] == "model"


def test_todos_include_run_diagnostics():
    latest_success = {"diag": [{"label": "被固定效应吸收的变量", "verdict": "warn", "message": "firm_size 被吸收"}]}
    todos = _todos(None, latest_success, {"items": []}, 0)
    assert any(t["level"] == "warn" for t in todos)


def test_todos_point_to_the_next_stage_view():
    projects = {
        "items": [
            {
                "title": "企业成长性研究",
                "stage": {"complete": False, "next": "研究设计", "next_hint": "写清假设", "next_view": "paper"},
            }
        ]
    }
    todos = _todos(None, None, projects, 0)
    assert todos[0]["view"] == "paper"
    assert "研究设计" in todos[0]["label"]


def test_todos_are_capped_at_three():
    latest = {"status": "failed"}
    diag = [{"label": f"问题{i}", "verdict": "warn", "message": "x"} for i in range(5)]
    projects = {"items": [{"title": "p", "stage": {"complete": False, "next": "n", "next_hint": "h", "next_view": "data"}}]}
    assert len(_todos(latest, {"diag": diag}, projects, 9)) == 3


# ---------------------------------------------------------------- 项目衔接

def test_project_stage_knows_which_page_to_open():
    import workspace

    p = workspace.create("衔接测试", "问题")
    try:
        st = p["stage"]
        assert st["next_view"] == "data"
        assert all("view" in row for row in st["stages"])
    finally:
        workspace.remove(p["project_id"])


# ---------------------------------------------------------------- 合并来源

def test_derived_dataset_keeps_its_provenance():
    """合并数据集要能自己解释来源与样本变化，而不是只留一个文件名。"""
    df = pd.DataFrame({"firm_id": ["F1", "F2"], "roa": [1.0, 2.0]})
    meta = {"sources": ["firm_panel.csv", "aux_leverage.csv"], "keys": ["firm_id+year"], "rows_before": [480, 450], "rows_after": 450, "coverage": 0.94}
    did = _register(df, "guide_merged.csv")
    store.save_dataset(profile_dataframe(df, did, "guide_merged.csv"), kind="derived", meta=meta)
    row = next(r for r in store.list_datasets() if r["dataset_id"] == did)
    assert row["kind"] == "derived"
    assert row["meta"]["sources"] == ["firm_panel.csv", "aux_leverage.csv"]
    assert row["meta"]["rows_after"] == 450


# ---------------------------------------------------------------- 能力边界
def test_every_concept_declares_its_capability():
    """知识库里有这个节点，不等于系统能真的算。

    没标清楚，学生问「帮我跑个 PSM」时会以为系统会做——这是最伤信任的落差。
    """
    from tutor import knowledge

    for key, c in knowledge.CONCEPTS.items():
        assert c.runnable in knowledge.RUNNABLE_LABEL, f"{key} 的能力标记非法：{c.runnable}"


def test_capability_labels_match_what_the_engine_can_actually_do():
    """标签必须和引擎对齐：能跑的标 direct，没实现的标 explain。"""
    from tutor import knowledge

    for key in ("ols", "fe", "re", "panel", "iv", "did", "event"):
        assert knowledge.get(key).runnable == "direct", f"{key} 已经有估计器，不该标成不能跑"
    for key in ("psm", "fm", "ldv"):
        assert knowledge.get(key).runnable == "explain", f"{key} 没有估计器，不能标成能跑"
    # 老师明确说不加，单独一档，别混进「还没做」
    assert knowledge.get("mle").runnable == "unsupported"


def test_capability_label_reaches_both_the_bank_and_the_concept_api():
    """标签要出现在学生看得到的地方：题库的知识点页和概念接口。"""
    from app.main import concept_list
    from tutor import practice

    bank = practice.bank()
    assert all(c["runnable_label"] for c in bank["concepts"])
    assert all(c["runnable"] for c in concept_list())
