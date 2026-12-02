"""项目主页、判断力评分、稳健性教学题、复现包——这一轮新增的四块能力。

每个用例都对着一个具体风险写：
  主页   → 学生看不出「这步做了什么决定 / 还差什么」
  评分   → 只给一个总分，说不出哪里弱
  教学题 → 讲 A 跑 B，题目和实际检验对不上
  复现包 → 只有单次代码，复现不了整份研究
"""

from __future__ import annotations

import io
import json
import zipfile

import pytest

from finmetrics.schema import ModelSpec
from finmetrics.sampledata import make_firm_panel
from learning import store
from tutor import judgement

import workspace


# ---------------------------------------------------------------- 公共
def _dataset() -> str:
    from finmetrics.dataio import load_dataframe, profile_dataframe, save_upload

    raw = make_firm_panel().to_csv(index=False).encode("utf-8")
    dataset_id, stored = save_upload(raw, "home_panel.csv")
    store.save_dataset(profile_dataframe(load_dataframe(stored), dataset_id, "home_panel.csv"))
    return dataset_id


def _spec() -> ModelSpec:
    return ModelSpec(
        model="panel_fe", y="roa", x=["growth", "leverage"], entity="firm_id", time="year",
        se="cluster", cluster="firm_id",
    )


def _run(dataset_id: str) -> str:
    from finmetrics.inproc import execute_inproc

    rec = execute_inproc(dataset_id, _spec())
    store.save_run(rec)
    return rec.run_id


@pytest.fixture()
def project():
    did = _dataset()
    p = workspace.create("主页测试", "杠杆率是否影响企业成长", did)
    pid = p["project_id"]
    workspace.attach_run(pid, _run(did))
    yield {"pid": pid, "did": did}
    workspace.remove(pid)


# ---------------------------------------------------------------- 项目主页
def test_home_lists_seven_stages_in_research_order(project):
    h = workspace.home(project["pid"])
    labels = [s["label"] for s in h["stages"]]
    assert labels == ["数据版本", "研究设计", "基准模型", "模型诊断", "稳健性检验", "结果解释", "研究报告"]
    assert [s["index"] for s in h["stages"]] == list(range(1, 8))


def test_home_tells_each_stage_what_is_missing(project):
    """「未解决问题」是主页存在的理由——没有它，主页只是一张进度条。"""
    h = workspace.home(project["pid"])
    by_key = {s["key"]: s for s in h["stages"]}
    assert by_key["design"]["issues"], "研究设计没填，必须点名"
    assert by_key["explain"]["issues"], "还没写解读，必须点名"
    assert all("没有成功的估计" not in i["label"] for i in by_key["model"]["issues"]), "跑过回归就不该再报「没有估计」"
    assert by_key["model"]["issues"], "Mundlak 告警要能在主页看到"


def test_home_shows_recent_decisions_per_stage(project):
    h = workspace.home(project["pid"])
    model_stage = next(s for s in h["stages"] if s["key"] == "model")
    assert model_stage["decisions"], "跑过回归就要能在主页看到那条记录"
    assert "估计" in model_stage["decisions"][0]["title"]


def test_home_carries_dataset_version_into_every_stage(project):
    """每个阶段都要标出用的是哪份数据，避免看串。"""
    h = workspace.home(project["pid"])
    assert h["dataset"]["name"] == "home_panel.csv"
    assert all(s["dataset"] == "home_panel.csv" for s in h["stages"])


def test_home_next_points_at_first_unconfirmed(project):
    h = workspace.home(project["pid"])
    assert h["stage"]["next"] == "数据版本"
    workspace.confirm(project["pid"], "data")
    assert workspace.home(project["pid"])["stage"]["next"] == "研究设计"


def test_home_of_unknown_project_is_none():
    assert workspace.home("nope") is None


# ---------------------------------------------------------------- 判断力评分
def test_judgement_separates_four_dimensions():
    """四维分开评：一个总分说不出「哪里弱」。"""
    out = judgement.evaluate(
        "杠杆率每上升 1 个百分点，roa 平均下降 1.07 个百分点，幅度不算小；"
        "p 值 0.0000 说明统计上显著。"
    )
    by_key = {c["key"]: c for c in out["criteria"]}
    assert by_key["coefficient"]["score"] == 1.0
    assert by_key["statistical"]["score"] == 1.0
    assert by_key["model"]["score"] == 0.0
    assert by_key["boundary"]["score"] == 0.0
    assert 0 < out["overall"] < 1


def test_judgement_names_the_misconception_not_the_gap():
    """说了但说偏（0.5）比没说更值得当场纠正——主要问题要指前者。"""
    out = judgement.evaluate("杠杆率上升会降低 roa，因为负债多了利息支出增加")
    assert "没说有多大" in out["main_issue"]


def test_judgement_calls_out_significance_confusion():
    out = judgement.evaluate("杠杆率每上升 1 个单位，roa 下降 1.07 个单位，p 值很小，所以结果是显著的。")
    stat = next(c for c in out["criteria"] if c["key"] == "statistical")
    assert stat["score"] == 0.5
    assert "显著" in out["main_issue"]


def test_judgement_rejects_one_liner():
    out = judgement.evaluate("有影响")
    assert out["overall"] == 0.0
    assert out["level"] == "需要加强"


def test_judgement_gives_a_concrete_hint_with_real_numbers():
    out = judgement.evaluate("杠杆率影响 roa", {"coef": -1.0683, "p": 0.0, "x": "leverage", "y": "roa"})
    assert "-1.0683" in out["hint"], "提示要用这次真实的系数，不能是模板句"


def test_judgement_is_deterministic():
    text = "杠杆率上升会降低 roa，因为负债多了利息支出增加"
    assert judgement.evaluate(text)["overall"] == judgement.evaluate(text)["overall"]


def test_rubric_matches_evaluation_keys():
    keys = [c["key"] for c in judgement.rubric()["criteria"]]
    assert keys == [c.key for c in judgement.CRITERIA]


# ---------------------------------------------------------------- 稳健性教学题
def test_quiz_has_exactly_one_correct_option():
    from paper import battery

    q = battery.teach(_spec(), make_firm_panel())
    assert q["ok"] is True
    assert sum(1 for o in q["options"] if o["correct"]) == 1
    assert len(q["options"]) == 4


def test_quiz_asks_about_a_threat_that_actually_has_cases():
    """题目和实际会跑的检验必须对应，不能讲 A 跑 B。"""
    from paper import battery

    df = make_firm_panel()
    q = battery.teach(_spec(), df)
    plan = battery.plan(_spec(), df)
    plan_threats = {c["threat"] for c in plan["cases"]}
    assert q["threat"] in plan_threats
    assert q["cases"], "这道题必须至少对应一条真能跑的检验"


def test_run_threat_returns_verdicts_for_the_chosen_threat(project):
    from paper import battery

    df = make_firm_panel()
    out = battery.run_threat(_spec(), df, "标准误层", project["did"])
    assert out["ok"] is True
    assert out["results"], "选了威胁就要真跑"
    assert all(r["verdict"] for r in out["results"])


def test_mark_robust_is_what_unlocks_the_stage(project):
    pid = project["pid"]
    assert next(s for s in workspace.get(pid)["stage"]["stages"] if s["key"] == "robust")["status"] == "todo"
    workspace.mark_robust(pid, {"threat": "标准误层", "done": 2})
    assert next(s for s in workspace.get(pid)["stage"]["stages"] if s["key"] == "robust")["status"] == "pending"


# ---------------------------------------------------------------- 模型对比
def test_compare_reports_premise_and_diagnostics(project):
    from finmetrics import compare

    r = compare.run(project["did"], _spec())
    first = r["rows"][0]
    assert first["premise"], "每个设定都要写清成立前提"
    assert "diagnostics" in first and "significant" in first
    assert all("premise" in row for row in r["rows"] if row["ok"])


def test_compare_warns_when_only_a_switch_makes_it_significant():
    """「换个设定才显著」必须当场提醒，而不是让学生自己发现。"""
    from finmetrics.compare import _caution

    rows = [
        {"label": "基准", "ok": True, "significant": False},
        {"label": "随机效应", "ok": True, "significant": True},
    ]
    assert "不要因为换个设定就显著" in _caution(rows, "growth")
    assert _caution([{"label": "基准", "ok": True, "significant": True}], "growth") == ""


def test_compare_still_never_recommends(project):
    from finmetrics import compare

    r = compare.run(project["did"], _spec())
    assert "推荐" not in r["reading"]


# ---------------------------------------------------------------- 复现包
def _zip_of(pid: str) -> zipfile.ZipFile:
    from app.main import project_reproduce

    resp = project_reproduce(pid)
    return zipfile.ZipFile(io.BytesIO(resp.body))


def test_reproduce_package_contains_data_code_results_and_readme(project):
    z = _zip_of(project["pid"])
    names = z.namelist()
    assert any(n.startswith("data/") for n in names), "数据副本必须在包里"
    assert any(n.startswith("analysis/") for n in names), "代码必须在包里"
    assert any(n.startswith("results/") for n in names), "结果必须在包里"
    assert "manifest.json" in names and "README.md" in names


def test_reproduce_readme_states_the_final_spec(project):
    z = _zip_of(project["pid"])
    readme = z.read("README.md").decode("utf-8")
    assert "最终设定" in readme
    assert "roa" in readme and "growth" in readme
    assert "复现步骤" in readme


def test_reproduce_manifest_carries_the_timeline(project):
    z = _zip_of(project["pid"])
    manifest = json.loads(z.read("manifest.json").decode("utf-8"))
    assert manifest["project"]["title"] == "主页测试"
    assert any(e["kind"] == "run" for e in manifest["timeline"])


def test_reproduce_rejects_unknown_project():
    from fastapi import HTTPException

    from app.main import project_reproduce

    with pytest.raises(HTTPException):
        project_reproduce("no-such-project")


# ---------------------------------------------------------------- 回归：假失败
def test_paper_runs_are_persisted_so_no_phantom_failure(project):
    """论文流水线的运行必须落库，否则档案里会出现「找不到运行记录」这种假失败。"""
    from paper import pipeline

    df = make_firm_panel()
    rec = pipeline._persist(pipeline.runner.execute(project["did"], _spec()))
    assert store.get_run(rec.run_id) is not None
    assert rec.status == "ok"


def test_reproduce_falls_back_to_the_run_input_copy(project, monkeypatch):
    """数据文件真丢了，也要能从运行目录里的输入副本还原——否则「复现」名不副实。"""
    import app.main as M

    def gone(_):
        raise FileNotFoundError("数据集文件已不在")

    monkeypatch.setattr(M, "resolve_dataset", gone)
    z = zipfile.ZipFile(io.BytesIO(M.project_reproduce(project["pid"]).body))
    names = z.namelist()
    assert any(n.startswith("data/") for n in names), "应退回运行时的输入副本"
    assert "输入副本" in z.read("README.md").decode("utf-8")


# ---------------------------------------------------------------- 新建项目
def test_create_project_returns_a_seven_stage_container():
    """项目是研究的容器：建完就该有七个待办阶段，而不是一个空壳。"""
    from app.main import ProjectIn, project_create, project_list

    p = project_create(ProjectIn(title="第二个项目", question="研发投入是否影响成长"))
    try:
        assert len(p["stage"]["stages"]) == 7
        assert p["stage"]["next"] == "数据版本"
        assert any(x["project_id"] == p["project_id"] for x in project_list())
    finally:
        workspace.remove(p["project_id"])


def test_create_project_can_bind_a_dataset_up_front():
    from app.main import ProjectIn, project_create

    did = _dataset()
    p = project_create(ProjectIn(title="带数据创建", dataset_id=did))
    try:
        h = workspace.home(p["project_id"])
        assert h["dataset"]["id"] == did
        assert h["stages"][0]["status"] == "pending", "挂了数据就是「等你确认」"
    finally:
        workspace.remove(p["project_id"])
