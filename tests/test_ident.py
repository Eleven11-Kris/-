"""事件研究、断点回归，以及延伸分析进档案与复现包。

守的风险（每一条都在界面上看不出来）：
  事件研究 → 只报「政策后显著」，不查前置期就宣称平行趋势
  联合检验 → 受限模型漏掉政策当年，F 值被放大几十倍
  断点回归 → 只给一个带宽的跳跃，看不出结论对带宽有多敏感
  档案     → 延伸分析把「最终设定」顶掉，或复现包里没有它的代码
"""

from __future__ import annotations

import io
import json
import zipfile

import numpy as np
import pandas as pd
import pytest

from finmetrics import effects
from finmetrics.schema import ModelSpec
from learning import store

import workspace


# ---------------------------------------------------------------- 造数据
def event_panel(parallel: bool = True, n: int = 40, seed: int = 3) -> pd.DataFrame:
    """政策 2019 年实施，处理组此后 +1.5；parallel=False 时处理组本来就走得更快。"""
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n):
        treat = i % 2
        fe = rng.normal(0, 0.5)
        for year in range(2015, 2023):
            rel = year - 2019
            y = fe + 0.2 * (year - 2015)
            if not parallel and treat:
                y += 0.4 * rel
            if treat and rel >= 0:
                y += 1.5
            y += rng.normal(0, 0.4)
            rows.append({"firm": f"F{i:03d}", "year": year, "y": y, "treat": treat, "x": rng.normal()})
    return pd.DataFrame(rows)


def rd_data(n: int = 900, jump: float = 2.0, seed: int = 5) -> pd.DataFrame:
    """阈值 0 处真实跳跃 = jump，两侧斜率不同。"""
    rng = np.random.default_rng(seed)
    r = rng.uniform(-1, 1, n)
    d = (r >= 0).astype(float)
    y = 0.5 * r + jump * d + 0.3 * d * r + rng.normal(0, 0.3, n)
    return pd.DataFrame({"y": y, "score": r, "x": rng.normal(0, 1, n)})


def fe_spec(**kw) -> ModelSpec:
    base = dict(
        model="panel_fe", y="y", x=["x"], entity="firm", time="year",
        se="cluster", cluster="firm", time_effects=True,
    )
    base.update(kw)
    return ModelSpec(**base)


def ols_spec(**kw) -> ModelSpec:
    base = dict(model="ols", y="y", x=[], se="robust")
    base.update(kw)
    return ModelSpec(**base)


# ---------------------------------------------------------------- 事件研究
def test_event_base_period_is_zero():
    out = effects.run(event_panel(), fe_spec(), "event", treat="treat", policy_time=2019, window=[-4, 3])
    base = next(s for s in out["series"] if s["rel"] == -1)
    assert base["base"] is True
    assert base["coef"] == 0.0 and base["lo"] == 0.0 and base["hi"] == 0.0


def test_event_detects_parallel_trends_and_its_violation():
    """平行趋势的数据不该被拒绝；处理组本来就走得更快时必须拒绝。"""
    ok = effects.run(event_panel(True), fe_spec(), "event", treat="treat", policy_time=2019, window=[-4, 3])
    bad = effects.run(event_panel(False), fe_spec(), "event", treat="treat", policy_time=2019, window=[-4, 3])
    assert ok["joint"]["p"] > 0.05
    assert bad["joint"]["p"] < 0.05


def test_event_joint_test_keeps_policy_year_in_restricted_model():
    """受限模型必须包含政策当年（rel=0）。

    漏掉它，R² 差里就混进这一期，F 值被放大十几倍——表面上还是「拒绝平行趋势」，
    但结论是错的，而且界面上完全看不出来。
    """
    df = event_panel(True)
    out = effects.run(df, fe_spec(), "event", treat="treat", policy_time=2019, window=[-4, 3])
    assert out["joint"]["q"] == 3, "前置期只有 -4/-3/-2 三期"
    assert out["joint"]["f"] < 5, "平行趋势数据上 F 不该这么大"


def test_event_window_trims_periods():
    out = effects.run(event_panel(), fe_spec(), "event", treat="treat", policy_time=2019, window=[-2, 1])
    rels = [s["rel"] for s in out["series"]]
    assert rels == [-2, -1, 0, 1]


def test_event_requires_policy_time_and_time_column():
    with pytest.raises(effects.EstimationError):
        effects.run(event_panel(), fe_spec(), "event", treat="treat", policy_time=None)
    with pytest.raises(effects.EstimationError):
        effects.run(event_panel(), fe_spec(time=None), "event", treat="treat", policy_time=2019)


def test_event_auto_adds_time_effects():
    """不开时间固定效应时，前置期系数会把共同趋势算成政策效应。

    系统自动补上双向 FE，并在结果里说明——这一步不能留给学生自己想起来。
    """
    out = effects.run(
        event_panel(), fe_spec(time_effects=False), "event", treat="treat", policy_time=2019, window=[-3, 2]
    )
    assert any("自动加入时间固定效应" in f for f in out["facts"])
    assert any("双向固定效应" in c for c in out["cautions"])
    # 补上之后，平行趋势数据上不该被拒绝
    assert out["joint"]["p"] > 0.05


def test_event_code_runs(tmp_path, monkeypatch):
    import contextlib

    df = event_panel()
    out = effects.run(df, fe_spec(), "event", treat="treat", policy_time=2019, window=[-3, 2])
    df.to_csv(tmp_path / "input.csv", index=False)
    monkeypatch.chdir(tmp_path)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(compile(out["code"], "analysis.py", "exec"), {"__name__": "__main__"})
    assert "_es_p0" in buf.getvalue()


# ---------------------------------------------------------------- 断点回归
def test_rd_recovers_known_jump():
    out = effects.run(rd_data(jump=2.0), ols_spec(), "rd", running="score", cutoff=0.0)
    jump = next(p for p in out["steps"][0]["result"]["params"] if p["name"] == "_d")
    assert jump["coef"] == pytest.approx(2.0, abs=0.2)


def test_rd_reports_bandwidth_sensitivity():
    out = effects.run(rd_data(), ols_spec(), "rd", running="score", cutoff=0.0)
    assert len(out["sensitivity"]) >= 3
    assert all(s["n"] > 0 for s in out["sensitivity"])
    assert any("带宽" in f for f in out["facts"])


def test_rd_rejects_fixed_effects():
    """处理状态在个体内不变，个体固定效应会把它整体吸收，跳跃系数估不出来。"""
    df = rd_data()
    df["firm"] = [f"F{i % 40:03d}" for i in range(len(df))]
    df["year"] = 2020
    with pytest.raises(effects.EstimationError):
        effects.run(df, fe_spec(), "rd", running="score", cutoff=0.0)


def test_rd_needs_observations_on_both_sides():
    df = rd_data()
    with pytest.raises(effects.EstimationError):
        effects.run(df, ols_spec(), "rd", running="score", cutoff=5.0)


def test_rd_checks_covariate_continuity():
    out = effects.run(rd_data(), ols_spec(), "rd", running="score", cutoff=0.0, covars=["x"])
    assert out["continuity"], "给了协变量就要检查断点处是否连续"
    assert any("协变量连续性" in f for f in out["facts"])


def test_rd_code_runs(tmp_path, monkeypatch):
    import contextlib

    df = rd_data()
    out = effects.run(df, ols_spec(), "rd", running="score", cutoff=0.0)
    df.to_csv(tmp_path / "input.csv", index=False)
    monkeypatch.chdir(tmp_path)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(compile(out["code"], "analysis.py", "exec"), {"__name__": "__main__"})
    assert "_d" in buf.getvalue()


# ---------------------------------------------------------------- 档案与复现包
def _dataset() -> str:
    from finmetrics.dataio import load_dataframe, profile_dataframe, save_upload
    from finmetrics.sampledata import make_firm_panel

    raw = make_firm_panel().to_csv(index=False).encode("utf-8")
    did, stored = save_upload(raw, "ident_panel.csv")
    store.save_dataset(profile_dataframe(load_dataframe(stored), did, "ident_panel.csv"))
    return did


def _base_spec() -> ModelSpec:
    return ModelSpec(
        model="panel_fe", y="roa", x=["growth"], entity="firm_id", time="year",
        se="cluster", cluster="firm_id",
    )


@pytest.fixture()
def project():
    from finmetrics.inproc import execute_inproc

    did = _dataset()
    p = workspace.create("识别测试", "杠杆率是否影响企业成长", did)
    pid = p["project_id"]
    rec = execute_inproc(did, _base_spec())
    store.save_run(rec)
    workspace.attach_run(pid, rec.run_id)
    return {"pid": pid, "did": did, "base_run": rec.run_id}


def _effect(project, kind="interaction", **kw):
    from app.main import EffectIn, analysis_effect

    payload = EffectIn(
        dataset_id=project["did"], spec=_base_spec(), kind=kind, project_id=project["pid"], **kw
    )
    return analysis_effect(payload)


def test_effect_run_is_stored_with_its_own_code(project):
    out = _effect(project, by="firm_size")
    rec = store.get_run(out["run_id"])
    assert rec is not None
    assert rec["kind"] == "interaction"
    assert rec["title"]
    # 代码里有派生列的构造，按 spec 重新生成是拿不到这一行的
    assert "firm_size" in rec["code"] and "df[" in rec["code"]
    assert rec["effect"]["facts"]


def test_analysis_code_returns_stored_script(project):
    """按 spec 现生成的代码会漏掉交乘项，必须返回存下来的那份。"""
    from app.main import analysis_code

    out = _effect(project, by="firm_size")
    code = json.loads(analysis_code(out["run_id"]).body)["code"]
    assert "growth_x_firm_size" in code


def test_analysis_get_returns_iv_diagnostics(project):
    """2SLS 的第一阶段 F / Sargan / DWH 必须能重新读出来，不能只活在运行当下。"""
    from app.main import analysis_get

    out = _effect(project, kind="iv", endog=["growth"], instruments=["leverage"])
    body = analysis_get(out["run_id"])
    assert body["effect"]["diagnostics"], "诊断必须能从 result.json 读回"
    assert body["diagnostics"] == body["effect"]["diagnostics"]
    assert store.get_run(out["run_id"])["effect"]["diagnostics"]


def test_effect_body_falls_back_to_result_json(tmp_path, monkeypatch):
    """旧记录的 effect_json 没有 diagnostics，读取时回退到 result.json。"""
    from app import main

    monkeypatch.setattr(main, "RUNS_DIR", tmp_path)
    run_dir = tmp_path / "old-run"
    run_dir.mkdir()
    (run_dir / "result.json").write_text(
        json.dumps({"kind": "iv", "diagnostics": [{"key": "first_stage_f"}], "code": "print(1)"}),
        encoding="utf-8",
    )
    body = main._effect_body("old-run")
    assert body["diagnostics"][0]["key"] == "first_stage_f"
    assert "code" not in body


def test_analysis_get_keeps_failed_run_error():
    """失败运行离开页面后，原因也要查得到。"""
    from app.main import analysis_get
    from finmetrics.schema import RunRecord

    rec = RunRecord(run_id="failed-err", dataset_id="d", spec=_base_spec(), status="failed", error="KeyError: year")
    store.save_run(rec)
    assert analysis_get("failed-err")["error"] == "KeyError: year"


def test_last_run_ignores_effects(project):
    """项目主页的「模型/诊断」只能看基准估计，延伸分析不能顶掉它。"""
    _effect(project, by="firm_size")
    rec = workspace._last_run(store.get_project(project["pid"]))
    assert rec["run_id"] == project["base_run"]


def test_dossier_final_is_not_replaced_by_effects(project):
    """延伸分析不是「基准设定」：它不能顶掉档案里的最终设定。"""
    _effect(project, by="firm_size")
    d = workspace.dossier(project["pid"])
    assert d["final"]["run_id"] == project["base_run"]
    assert d["n_effects"] == 1
    assert d["effects"][0]["kind"] == "interaction"


def test_effect_shows_up_as_explain_not_run(project):
    """日志写成 explain：写进 run 会让人以为模型改过。"""
    _effect(project, by="firm_size")
    kinds = [e["kind"] for e in workspace.dossier(project["pid"])["timeline"]]
    assert kinds.count("explain") == 1
    assert kinds.count("run") == 1


def test_reproduce_package_includes_effect_script(project):
    from app.main import project_reproduce

    out = _effect(project, by="firm_size")
    z = zipfile.ZipFile(io.BytesIO(project_reproduce(project["pid"]).body))
    names = z.namelist()
    scripts = [n for n in names if n.startswith("analysis/")]
    assert len(scripts) == 2, "基准 + 延伸分析各一份"
    effect_script = next(s for s in scripts if out["run_id"] in s)
    code = z.read(effect_script).decode("utf-8")
    assert "growth_x_firm_size" in code
    # 数据路径要指到包内的 data/ 下，脚本才能直接跑
    assert "../data/" in code
    readme = z.read("README.md").decode("utf-8")
    assert "延伸分析" in readme
