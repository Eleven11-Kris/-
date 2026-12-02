"""数据页改版的后端：项目数据归属 + 研究问题驱动的数据方案。

对每个用例都写清它防的是什么：
  归属   → 数据散在全局，学生每次要在 20 个文件里找
  方案   → 只显示「能跑 OLS」，不回答「我的问题能不能答」
  缺失   → 模型把最像的一列硬塞成核心解释变量
"""

from __future__ import annotations

import pytest

from finmetrics.dataio import load_dataframe, profile_dataframe, save_upload
from finmetrics.sampledata import make_firm_panel
from learning import store
from tutor import data_plan

import workspace


@pytest.fixture()
def dataset() -> str:
    raw = make_firm_panel().to_csv(index=False).encode("utf-8")
    did, stored = save_upload(raw, "dp_panel.csv")
    store.save_dataset(profile_dataframe(load_dataframe(stored), did, "dp_panel.csv"))
    return did


@pytest.fixture()
def project(dataset):
    p = workspace.create("数据页测试", "杠杆率是否影响企业成长")
    yield {"pid": p["project_id"], "did": dataset}
    workspace.remove(p["project_id"])


# ---------------------------------------------------------------- 数据归属
def test_attach_makes_the_first_dataset_primary(project):
    """第一份进来的数据就是主分析数据——学生不需要再点一次「设为主数据」。"""
    workspace.attach_dataset(project["pid"], project["did"])
    h = workspace.home(project["pid"])
    assert h["dataset"]["id"] == project["did"]
    assert h["datasets"][0]["is_primary"] is True
    assert h["datasets"][0]["role"] == "主分析数据"


def test_attach_is_idempotent(project):
    workspace.attach_dataset(project["pid"], project["did"])
    workspace.attach_dataset(project["pid"], project["did"])
    assert len(workspace.home(project["pid"])["datasets"]) == 1


def test_detach_falls_back_to_the_next_dataset(project, dataset):
    raw = make_firm_panel().to_csv(index=False).encode("utf-8")
    other, stored = save_upload(raw, "dp_aux.csv")
    store.save_dataset(profile_dataframe(load_dataframe(stored), other, "dp_aux.csv"))

    workspace.attach_dataset(project["pid"], dataset)
    workspace.attach_dataset(project["pid"], other)
    workspace.detach_dataset(project["pid"], dataset)

    h = workspace.home(project["pid"])
    assert [d["dataset_id"] for d in h["datasets"]] == [other]
    assert h["dataset"]["id"] == other, "移除主数据后要顺延，不能留空"


def test_project_list_does_not_leak_other_projects_data(project, dataset):
    raw = make_firm_panel().to_csv(index=False).encode("utf-8")
    other_ds, stored = save_upload(raw, "dp_elsewhere.csv")
    store.save_dataset(profile_dataframe(load_dataframe(stored), other_ds, "dp_elsewhere.csv"))

    workspace.attach_dataset(project["pid"], dataset)
    ids = [d["dataset_id"] for d in workspace.home(project["pid"])["datasets"]]
    assert ids == [dataset]
    assert other_ds not in ids


# ---------------------------------------------------------------- 数据方案
def _plan(question: str, did: str) -> dict:
    df = load_dataframe(workspace.store.resolve_dataset(did)) if hasattr(workspace.store, "resolve_dataset") else None
    from finmetrics.dataio import resolve_dataset

    df = load_dataframe(resolve_dataset(did))
    prof = store.get_profile(did) or profile_dataframe(df, did, "x.csv")
    return data_plan.build(df, prof, question)


def test_plan_covers_the_eight_roles_from_the_doc(project):
    """八类角色一个不能少：少一类，学生就会以为「缺的就是那几个」。"""
    p = _plan("杠杆率是否影响企业成长", project["did"])
    assert [n["key"] for n in p["needs"]] == [
        "y", "x", "controls", "entity", "time", "mechanism", "hetero", "ident"
    ]
    # 三类已经拆过：要么找到代理（partial），要么给出建议（suggest），不再停在「待拆解」
    assert p["counts"]["todo"] == 0
    for key in ("mechanism", "hetero", "ident"):
        row = next(n for n in p["needs"] if n["key"] == key)
        assert row["items"], f"{key} 应该给出建议"
        assert row["status"] in {"partial", "suggest"}


def test_missing_core_variable_is_reported_not_faked(project):
    """问题问「数字金融」，数据里没有 → 必须报缺失，不能塞一个最像的列。"""
    p = _plan("数字金融发展是否促进企业成长", project["did"])
    x = next(n for n in p["needs"] if n["key"] == "x")
    assert x["status"] == "missing"
    assert x["found"] == []
    assert "数字金融" in x["want"]
    assert p["verdict"]["level"] == "partial"
    assert "还不能回答" in p["verdict"]["sentence"]


def test_model_guess_is_dropped_and_disclosed(project):
    """模型猜过的列要丢，并且告诉学生「猜过但已丢弃」，不能悄悄用。"""
    p = _plan("数字金融发展是否促进企业成长", project["did"])
    x = next(n for n in p["needs"] if n["key"] == "x")
    assert "dropped_guess" in x


def test_controls_never_include_absorbed_variables(project):
    """组内不变的变量放进控制变量，跑 FE 时会被整体吸收，等于白列。"""
    p = _plan("杠杆率是否影响企业成长", project["did"])
    ctl = next(n for n in p["needs"] if n["key"] == "controls")
    assert "firm_size" not in ctl["found"]


def test_plan_gives_paths_not_a_recommendation(project):
    p = _plan("杠杆率是否影响企业成长", project["did"])
    keys = [x["key"] for x in p["paths"]]
    assert keys == ["A", "B", "C"]
    assert p["paths"][0]["available"] is True
    assert p["paths"][2]["available"] is False, "没有识别变量，因果那条路不能标成可走"


def test_plan_variables_are_ready_to_apply(project):
    p = _plan("杠杆率是否影响企业成长", project["did"])
    v = p["variables"]
    assert v["y"] == "growth" and v["x"] == ["leverage"]
    assert v["entity"] == "firm_id" and v["time"] == "year"


def test_empty_question_still_produces_a_plan(project):
    """还没写问题时也要能看出「数据里有什么」，不能整页空白。"""
    p = _plan("", project["did"])
    assert p["counts"]["ok"] >= 3
    assert p["verdict"]["sentence"]


# ---------------------------------------------------------------- 接口
def test_attach_endpoint(project, dataset):
    from app.main import DatasetRefIn, project_attach_dataset

    p = project_attach_dataset(project["pid"], DatasetRefIn(dataset_id=dataset))
    assert dataset in p["dataset_ids"]


def test_half_state_is_healed(project, dataset):
    """有主数据但列表里没有它（中途失败留下的半截状态）→ 展示时自愈，不能显示 0 份。"""
    workspace.update(project["pid"], dataset_id=dataset)
    rows = store.get_project(project["pid"])
    assert rows["dataset_ids"] == [], "这里刻意制造半截状态"
    assert [d["dataset_id"] for d in workspace.project_datasets(rows)] == [dataset]


# ---------------------------------------------------------------- 机制 / 异质性 / 识别
def test_time_trend_is_never_an_identification_variable(project):
    """年份进右边是时间固定效应，不是外生冲击——不能当成识别策略。"""
    p = _plan("杠杆率是否影响企业成长", project["did"])
    ident = next(n for n in p["needs"] if n["key"] == "ident")
    labels = [it["label"] for it in ident["items"]]
    assert not any("时间" in x or "年份" in x or "固定效应" in x for x in labels)
    assert "year" not in ident["found"]


def test_mechanism_never_uses_time_invariant_columns(project):
    """组内不变的列当机制变量没用：固定效应会整体吸收，估不出中介效应。"""
    p = _plan("杠杆率是否影响企业成长", project["did"])
    mech = next(n for n in p["needs"] if n["key"] == "mechanism")
    assert "firm_size" not in mech["found"]


def test_suggestions_use_hedged_wording_only(project):
    """只能说「可能」。出现「一定」「必须」「解决内生性」就是越界。"""
    p = _plan("数字金融发展是否促进企业成长", project["did"])
    text = " ".join(it["why"] for n in p["needs"] for it in (n["items"] or []))
    for banned in ("一定", "必须", "就能解决", "彻底解决"):
        assert banned not in text


def test_optional_roles_do_not_change_the_verdict(project):
    """机制/异质性/识别缺不缺，不影响「能不能回答」的判断。"""
    p = _plan("杠杆率是否影响企业成长", project["did"])
    assert p["verdict"]["level"] == "can"
    assert p["counts"]["suggest"] >= 1


def test_suggestions_never_enter_the_default_model(project):
    """建议只到确认表为止：不能自动进 Y / X / 控制。"""
    p = _plan("数字金融发展是否促进企业成长", project["did"])
    v = p["variables"]
    mech = next(n for n in p["needs"] if n["key"] == "mechanism")
    for col in mech["found"]:
        assert col not in v["x"] and col not in v["controls"]


def test_suggestion_dropped_when_all_its_columns_are_taken(project):
    """模型把已经是控制变量的列当机制 → 这条建议在你的设定里不成立，应被丢掉。"""
    p = _plan("数字金融发展是否促进企业成长", project["did"])
    v = p["variables"]
    used = set(v["x"]) | set(v["controls"]) | {v["y"]}
    for key in ("mechanism", "hetero"):
        row = next(n for n in p["needs"] if n["key"] == key)
        assert not (set(row["found"]) & used), f"{key} 不能复用已被占用的列"
