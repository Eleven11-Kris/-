"""Research Workspace：项目实体与阶段推进。"""

from __future__ import annotations

import pytest

import workspace
from learning import store


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "STORE_PATH", tmp_path / "tutor.json")
    monkeypatch.setattr(store, "_CACHE", None)
    yield
    monkeypatch.setattr(store, "_CACHE", None)


def test_new_project_starts_at_data_stage():
    p = workspace.create("研究", "问题", "ds-1")
    st = p["stage"]
    assert st["stages"][0]["done"] is True, "系统侧：数据已挂上"
    assert st["stages"][0]["status"] == "pending", "但还要学生确认"
    assert st["progress"] == 0, "没确认就不计入进度"
    assert st["next"] == "数据版本"
    workspace.confirm(p["project_id"], "data")
    assert workspace.get(p["project_id"])["stage"]["next"] == "研究设计"


def test_stage_requires_real_artifacts():
    p = workspace.create("研究", "问题", "ds-1")
    pid = p["project_id"]
    # 只填问题、没有假设 → 设计阶段不算完成
    def design_stage():
        return next(s for s in workspace.get(pid)["stage"]["stages"] if s["key"] == "design")

    workspace.update(pid, design={"question": "杠杆是否影响成长"})
    assert design_stage()["done"] is False, "缺假设就不算有产物"
    workspace.update(pid, design={"question": "杠杆是否影响成长", "hypothesis": "负向"})
    assert design_stage()["done"] is True
    assert design_stage()["status"] == "pending"


def test_run_and_paper_advance_stage():
    p = workspace.create("研究", "问题", "ds-1")
    pid = p["project_id"]
    workspace.update(pid, design={"question": "q", "hypothesis": "h"})
    workspace.attach_run(pid, "run-1")
    assert workspace.get(pid)["stage"]["stages"][2]["done"] is True
    workspace.mark_robust(pid, {"threat": "标准误层", "done": 2})
    workspace.record("x", "explain", "")  # 占位：不存在项目应返回 False
    workspace.record(pid, "explain", "写下了自己的解读", "杠杆率上升会降低 roa")
    workspace.attach_paper(pid, "paper-1")
    g = workspace.get(pid)
    assert all(s["done"] for s in g["stage"]["stages"]), "七个阶段的产物都在"
    assert g["stage"]["complete"] is False, "但学生还没确认，不算完成"
    for k in ("data", "design", "model", "diagnose", "robust", "explain", "paper"):
        workspace.confirm(pid, k)
    g = workspace.get(pid)
    assert g["stage"]["progress"] == 1.0
    assert g["stage"]["complete"] is True
    assert g["stage"]["next"] == ""


def test_run_ids_deduplicate():
    p = workspace.create("研究", "问题")
    pid = p["project_id"]
    workspace.attach_run(pid, "run-1")
    workspace.attach_run(pid, "run-1")
    assert workspace.get(pid)["run_ids"] == ["run-1"]


def test_list_sorted_by_update_and_summary():
    a = workspace.create("A", "", None)
    b = workspace.create("B", "", None)
    workspace.attach_run(a["project_id"], "r")
    rows = workspace.list_all()
    assert rows[0]["project_id"] == a["project_id"], "最近更新的排前面"
    s = workspace.summary()
    assert s["count"] == 2
    assert s["active"] == 2


def test_delete_is_soft():
    p = workspace.create("要删的", "", None)
    assert workspace.remove(p["project_id"]) is True
    assert workspace.get(p["project_id"]) is None
    assert p["project_id"] in store._load().get("projects_trash", {})


def test_unknown_project_returns_none():
    assert workspace.get("nope") is None
    assert workspace.update("nope", title="x") is None


# ---------------------------------------------------------------- 系统完成 ≠ 学生完成

def test_stage_starts_as_todo():
    p = workspace.create("状态机测试", "问题")
    try:
        assert {s["status"] for s in p["stage"]["stages"]} == {"todo"}
        assert p["stage"]["progress"] == 0
    finally:
        workspace.remove(p["project_id"])


def test_artifact_makes_it_pending_not_done():
    """系统生成了产物，只能算「等你确认」，不能算学生已完成。"""
    p = workspace.create("待确认测试", "问题")
    try:
        workspace.update(p["project_id"], dataset_id="d1")
        st = workspace.get(p["project_id"])["stage"]
        data = next(s for s in st["stages"] if s["key"] == "data")
        assert data["status"] == "pending"
        assert data["confirmed"] is False
        assert st["progress"] == 0, "没确认就不该计入进度"
    finally:
        workspace.remove(p["project_id"])


def test_confirm_marks_student_done():
    p = workspace.create("确认测试", "问题")
    try:
        workspace.update(p["project_id"], dataset_id="d1")
        workspace.confirm(p["project_id"], "data")
        st = workspace.get(p["project_id"])["stage"]
        assert next(s for s in st["stages"] if s["key"] == "data")["status"] == "student"
        assert st["progress"] == round(1 / 7, 3), "七个阶段，确认一个就是 1/7"
    finally:
        workspace.remove(p["project_id"])


def test_changing_the_artifact_requires_recheck():
    """换了数据版本，之前的确认就过期了——这是「需要重新检查」的来源。"""
    p = workspace.create("重查测试", "问题")
    try:
        workspace.update(p["project_id"], dataset_id="d1")
        workspace.confirm(p["project_id"], "data")
        workspace.update(p["project_id"], dataset_id="d2")
        st = workspace.get(p["project_id"])["stage"]
        data = next(s for s in st["stages"] if s["key"] == "data")
        assert data["status"] == "recheck"
        assert data["confirmed"] is False
    finally:
        workspace.remove(p["project_id"])


def test_confirm_rejects_unknown_stage():
    p = workspace.create("非法阶段", "问题")
    try:
        assert workspace.confirm(p["project_id"], "nope") is None
    finally:
        workspace.remove(p["project_id"])


def test_next_points_at_the_first_unconfirmed_stage():
    p = workspace.create("下一步测试", "问题")
    try:
        workspace.update(p["project_id"], dataset_id="d1")
        workspace.confirm(p["project_id"], "data")
        st = workspace.get(p["project_id"])["stage"]
        assert st["next"] == "研究设计"
        assert st["next_status"] == "todo"
    finally:
        workspace.remove(p["project_id"])


# ---------------------------------------------------------------- 研究档案

def _panel_dataset() -> str:
    from finmetrics.dataio import load_dataframe, profile_dataframe, save_upload
    from finmetrics.sampledata import ensure_samples

    path = ensure_samples()["firm_panel"]
    did, stored = save_upload(path.read_bytes(), "dossier_panel.csv")
    store.save_dataset(profile_dataframe(load_dataframe(stored), did, "dossier_panel.csv"))
    return did


def _run(did: str, x: list[str]) -> str:
    """和 /api/analysis/run 一样：跑完先落库，再挂到项目上。"""
    from finmetrics.inproc import execute_inproc
    from finmetrics.schema import ModelSpec

    spec = ModelSpec(model="panel_fe", y="roa", x=x, entity="firm_id", time="year", se="cluster", cluster="firm_id")
    rec = execute_inproc(did, spec)
    store.save_run(rec)
    return rec.run_id


def test_dossier_records_runs_and_variable_changes():
    """档案要能回答：试过什么、最后用了什么、变量怎么变的。"""
    did = _panel_dataset()
    p = workspace.create("档案测试", "杠杆影响成长吗")
    pid = p["project_id"]
    try:
        workspace.update(pid, dataset_id=did)
        workspace.attach_run(pid, _run(did, ["growth"]))
        workspace.attach_run(pid, _run(did, ["growth", "leverage"]))
        d = workspace.dossier(pid)
        assert d["dataset"]["name"] == "dossier_panel.csv"
        assert len(d["runs"]) == 2
        assert d["final"]["x"] == ["growth", "leverage"]
        assert "leverage" in d["variable_changes"]["added"]
        assert d["final"]["core"]["name"] == "growth"
        assert any(e["kind"] == "run" for e in d["timeline"])
    finally:
        workspace.remove(pid)


def test_failed_run_is_recorded_not_hidden():
    did = _panel_dataset()
    p = workspace.create("失败记录", "问题")
    pid = p["project_id"]
    try:
        workspace.attach_run(pid, _run(did, ["no_such_column"]))
        d = workspace.dossier(pid)
        assert d["n_failed"] >= 1
        assert any(e["kind"] == "run_failed" for e in d["timeline"])
    finally:
        workspace.remove(pid)


def test_note_is_the_students_own_reason():
    p = workspace.create("理由测试", "问题")
    pid = p["project_id"]
    try:
        assert workspace.note(pid, "   ") is None, "空内容不该入档"
        assert workspace.note(pid, "先用 FE，因为 Hausman 拒绝 RE") is not None
        d = workspace.dossier(pid)
        notes = [e for e in d["timeline"] if e["kind"] == "note"]
        assert notes and "Hausman" in notes[0]["detail"]
    finally:
        workspace.remove(pid)


def test_confirm_is_written_into_the_timeline():
    p = workspace.create("确认入档", "问题")
    pid = p["project_id"]
    try:
        workspace.update(pid, dataset_id="d-x")
        workspace.confirm(pid, "data")
        d = workspace.dossier(pid)
        assert any(e["kind"] == "confirm" and "数据版本" in e["title"] for e in d["timeline"])
    finally:
        workspace.remove(pid)


def test_dossier_of_unknown_project_is_none():
    assert workspace.dossier("no-such-project") is None


def test_effect_only_project_does_not_fake_baseline_or_final():
    """只有 IV / 交乘时：不能点亮「基准模型」，也不能把它当最终设定。"""
    from finmetrics import effects
    from finmetrics.dataio import load_dataframe, resolve_dataset
    from finmetrics.schema import ModelSpec

    did = _panel_dataset()
    df = load_dataframe(resolve_dataset(did))
    spec = ModelSpec(
        model="panel_fe", y="roa", x=["growth"], entity="firm_id", time="year",
        se="cluster", cluster="firm_id",
    )
    body = effects.run(df, spec, "interaction", by="leverage")
    saved = effects.persist(did, spec, body, df)
    store.save_run(saved["record"], extra=saved["extra"])

    p = workspace.create("只有延伸分析", "问题", did)
    pid = p["project_id"]
    try:
        workspace.attach_run(pid, saved["run_id"])
        g = workspace.get(pid)
        model = next(s for s in g["stage"]["stages"] if s["key"] == "model")
        assert model["done"] is False, "延伸分析不能把基准模型阶段点亮"
        d = workspace.dossier(pid)
        assert d["final"] is None, "没有基准估计时不能拿延伸分析当最终设定"
        assert d["effects"][0]["core"]["name"] == "growth_x_leverage"
    finally:
        workspace.remove(pid)
