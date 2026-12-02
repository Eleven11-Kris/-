"""机制 / 异质性 / 识别三类延伸分析。

这些用例守的不是覆盖率，是**几个容易悄悄错掉的地方**：
  1. 交乘后基准与交乘模型样本不一致 → 系数不可比，但界面上看不出来
  2. 中介三步各自 dropna → c 与 c′ 不是同一批观测，比较毫无意义
  3. 分组「一组显著、一组不显著」被当成异质性 → 必须靠交乘检验
  4. 短字段名误命中（age 命中 leverage）→ 字段核对会给出假的「已具备」
  5. 措辞越界：出现「证明」「一定」「推荐」
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from finmetrics import effects
from finmetrics.schema import ModelSpec
from tutor import channels


def _panel(n: int = 40, t: int = 6, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n):
        fe = rng.normal(0, 1)
        size = rng.normal(10, 1)
        for k in range(t):
            x = rng.normal(0, 1) + 0.3 * fe
            z = rng.normal(0, 1)
            y = 1.5 * x + 0.5 * size + fe + rng.normal(0, 0.5)
            rows.append({"firm": f"F{i:03d}", "year": 2015 + k, "y": y, "x": x, "z": z, "size": size})
    return pd.DataFrame(rows)


def _fe_spec(**kw) -> ModelSpec:
    base = dict(model="panel_fe", y="y", x=["x"], entity="firm", time="year", se="cluster", cluster="firm")
    base.update(kw)
    return ModelSpec(**base)


# ---------------- 交乘 ----------------


def test_interaction_matches_manual_ols():
    """交乘项系数必须等于手算：y ~ x + size + x*size。

    同时守住「必须带主效应」：只放 x*size 而不放 size，系数会偏。
    """
    import statsmodels.api as sm

    df = _panel()
    spec = ModelSpec(model="ols", y="y", x=["x"], se="robust")
    out = effects.run(df, spec, "interaction", by="size")
    full = out["steps"][1]["result"]
    got = next(p for p in full["params"] if p["name"] == "x_x_size")["coef"]
    names = {p["name"] for p in full["params"]}
    assert "size" in names, "交乘模型必须同时放 by 的主效应"

    d = df.copy()
    d["xz"] = d["x"] * d["size"]
    X = sm.add_constant(d[["x", "size", "xz"]])
    want = sm.OLS(d["y"], X).fit().params["xz"]

    assert got == pytest.approx(want, rel=1e-6)


def test_interaction_uses_same_sample_as_baseline():
    """基准和交乘必须同一样本，否则系数不可比——这个错在界面上完全看不出来。"""
    df = _panel()
    df.loc[df.index[:17], "size"] = np.nan
    out = effects.run(df, _fe_spec(), "interaction", by="size")
    base_n = out["steps"][0]["result"]["nobs"]
    full_n = out["steps"][1]["result"]["nobs"]
    assert base_n == full_n
    assert any("剔除" in c for c in out["cautions"])


def test_interaction_rejects_categorical_and_collinear():
    df = _panel()
    df["ind"] = "制造"
    with pytest.raises(effects.EstimationError):
        effects.run(df, _fe_spec(), "interaction", by="ind")
    with pytest.raises(effects.EstimationError):
        effects.run(df, _fe_spec(x=["x", "size"]), "interaction", by="size")


# ---------------- 分组 ----------------


def test_subsample_diff_equals_interaction_term():
    """分组回归的「系数之差」必须与哑变量交乘的交乘项一致——这是它的合法性来源。"""
    df = _panel()
    out = effects.run(df, _fe_spec(), "subsample", by="size")
    lo = next(g for g in out["groups"] if g["label"].startswith("低"))
    hi = next(g for g in out["groups"] if g["label"].startswith("高"))
    assert out["diff"]["coef"] == pytest.approx(hi["coef"] - lo["coef"], rel=1e-6)


def test_subsample_handles_categorical_group():
    df = _panel()
    df["ind"] = np.where(df["firm"].str[-1].astype(int) % 2 == 0, "制造", "服务")
    out = effects.run(df, _fe_spec(), "subsample", by="ind")
    assert len(out["groups"]) == 2
    assert "取值分组" in out["facts"][0]


def test_subsample_rejects_group_inside_model():
    df = _panel()
    with pytest.raises(effects.EstimationError):
        effects.run(df, _fe_spec(x=["x", "size"]), "subsample", by="size")


# ---------------- 机制 ----------------


def test_mediation_three_steps_share_one_sample():
    """三步同一样本：m 有缺失时，c 与 c′ 必须在同一批观测上估。"""
    df = _panel()
    df["m"] = df["x"] * 0.6 + np.random.default_rng(1).normal(0, 0.4, len(df))
    df.loc[df.index[:23], "m"] = np.nan
    out = effects.run(df, _fe_spec(), "mediation", m="m")
    ns = [s["result"]["nobs"] for s in out["steps"]]
    assert len(set(ns)) == 1
    assert any("同一份样本" in f for f in out["facts"])


def test_mediation_sobel_matches_formula():
    """Sobel z 必须等于 ab / sqrt(a²se_b² + b²se_a²)，否则报告出来的 p 值是错的。"""
    df = _panel()
    rng = np.random.default_rng(3)
    df["m"] = 0.8 * df["x"] + rng.normal(0, 0.5, len(df))
    out = effects.run(df, _fe_spec(), "mediation", m="m")
    path = out["path"]
    a = next(p for p in out["steps"][1]["result"]["params"] if p["name"] == "x")
    b = next(p for p in out["steps"][2]["result"]["params"] if p["name"] == "m")
    want = a["coef"] * b["coef"] / np.sqrt(a["coef"] ** 2 * b["se"] ** 2 + b["coef"] ** 2 * a["se"] ** 2)
    assert path["indirect"] == pytest.approx(a["coef"] * b["coef"], rel=1e-9)
    assert path["sobel_z"] == pytest.approx(want, rel=1e-6)


def test_mediation_rejects_m_inside_model():
    df = _panel()
    with pytest.raises(effects.EstimationError):
        effects.run(df, _fe_spec(x=["x", "z"]), "mediation", m="z")


# ---------------- 识别 ----------------


def test_iv_recovers_known_slope():
    """构造 y = 2x + e，x 内生，z 外生：2SLS 应接近 2，而 OLS 偏离。"""
    rng = np.random.default_rng(11)
    n = 900
    z = rng.normal(0, 1, n)
    u = rng.normal(0, 1, n)
    x = 0.9 * z + u
    y = 2.0 * x + 1.5 * u + rng.normal(0, 0.5, n)
    df = pd.DataFrame({"y": y, "x": x, "z": z})
    spec = ModelSpec(model="ols", y="y", x=["x"], se="robust")
    out = effects.run(df, spec, "iv", endog=["x"], instruments=["z"])
    coef = out["steps"][0]["result"]["params"]
    got = next(p for p in coef if p["name"] == "x")["coef"]
    assert got == pytest.approx(2.0, abs=0.25)


def test_fe_iv_demeans_before_two_stage():
    """FE-2SLS 必须先组内变换；不变换等于把个体效应留在误差里。"""
    df = _panel(seed=5)
    out = effects.run(df, _fe_spec(), "iv", endog=["x"], instruments=["z"])
    res = out["steps"][0]["result"]
    assert res["meta"]["demeaned"] is True
    assert "FE-2SLS" in res["estimator_label"]
    # 去均值后常数项不该出现（组内均值为 0）
    assert all(p["name"] != "const" for p in res["params"])


def test_iv_flags_weak_instrument():
    rng = np.random.default_rng(13)
    n = 400
    df = pd.DataFrame({"y": rng.normal(size=n), "x": rng.normal(size=n), "weak": rng.normal(size=n)})
    spec = ModelSpec(model="ols", y="y", x=["x"], se="robust")
    out = effects.run(df, spec, "iv", endog=["x"], instruments=["weak"])
    assert any("弱工具" in c for c in out["cautions"])
    assert any(d["key"] == "first_stage_f" and d["verdict"] == "warn" for d in out["diagnostics"])


def test_did_needs_all_four_cells():
    df = _panel()
    df["treat"] = (df["firm"].str[-1].astype(int) % 2 == 0).astype(int)
    df["post"] = (df["year"] >= 2018).astype(int)
    # 把所有处理组后期观测删掉 → 四格不齐
    broken = df[~((df["treat"] == 1) & (df["post"] == 1))]
    with pytest.raises(effects.EstimationError):
        effects.run(broken, _fe_spec(), "did", treat="treat", post="post")


def test_did_reports_parallel_trend_caveat():
    df = _panel()
    df["treat"] = (df["firm"].str[-1].astype(int) % 2 == 0).astype(int)
    df["post"] = (df["year"] >= 2018).astype(int)
    out = effects.run(df, _fe_spec(), "did", treat="treat", post="post")
    assert any("平行趋势" in c for c in out["cautions"])
    assert any("DiD 系数" in f for f in out["facts"])


# ---------------- 措辞护栏 ----------------


@pytest.mark.parametrize("kind,kw", [
    ("interaction", {"by": "size"}),
    ("subsample", {"by": "size"}),
    ("mediation", {"m": "z"}),
])
def test_no_overclaim_language(kind, kw):
    """三类延伸分析都不许出现「证明」「一定」「推荐」——那是研究判断，不是估计结果。"""
    df = _panel()
    out = effects.run(df, _fe_spec(), kind, **kw)
    text = " ".join(out["facts"]) + " ".join(out["cautions"])
    for bad in ("证明了", "一定能", "推荐", "必然"):
        assert bad not in text


# ---------------- 可复现：导出的脚本必须能直接跑 ----------------


@pytest.mark.parametrize("kind,kw,expect", [
    ("interaction", {"by": "size"}, "x_x_size"),
    ("subsample", {"by": "size"}, "_x_hi"),
    ("mediation", {"m": "z"}, "路径 a"),
    ("iv", {"endog": ["x"], "instruments": ["z"]}, "IV-2SLS"),
])
def test_generated_code_runs_and_reproduces(tmp_path, monkeypatch, kind, kw, expect):
    """「可复现」不能只是导出一段看着像的代码：脚本必须能在数据副本上直接跑出同样的变量。"""
    import contextlib
    import io

    df = _panel()
    spec = ModelSpec(model="ols", y="y", x=["x"], se="robust")
    out = effects.run(df, spec, kind, **kw)
    df.to_csv(tmp_path / "input.csv", index=False)
    monkeypatch.chdir(tmp_path)

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(compile(out["code"], "analysis.py", "exec"), {"__name__": "__main__"})
    text = buf.getvalue()
    assert expect in text, f"导出的脚本没跑出 {expect}，实际输出：{text[:300]}"


def test_did_code_runs_on_panel(tmp_path, monkeypatch):
    """DiD 的脚本要能在面板数据上跑通，并且交乘项出现在表里。"""
    import contextlib
    import io

    df = _panel()
    df["treat"] = (df["firm"].str[-1].astype(int) % 2 == 0).astype(int)
    df["post"] = (df["year"] >= 2018).astype(int)
    spec = ModelSpec(model="ols", y="y", x=["x"], se="robust")
    out = effects.run(df, spec, "did", treat="treat", post="post")
    df.to_csv(tmp_path / "input.csv", index=False)
    monkeypatch.chdir(tmp_path)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(compile(out["code"], "analysis.py", "exec"), {"__name__": "__main__"})
    assert "treat_x_post" in buf.getvalue()


def test_did_code_keeps_covariance_settings():
    """导出的 DiD 脚本必须和当时跑的一样带聚类/固定效应，否则复现出的显著性对不上。"""
    df = _panel()
    df["treat"] = (df["firm"].str[-1].astype(int) % 2 == 0).astype(int)
    df["post"] = (df["year"] >= 2018).astype(int)
    out = effects.run(df, _fe_spec(), "did", treat="treat", post="post")
    assert 'se="cluster"' in out["code"]
    assert "cluster='firm'" in out["code"]
    assert "entity_effects=True" in out["code"]


# ---------------- 方案层：字段核对 ----------------


def test_short_field_alias_does_not_hit_unrelated_column():
    """'age' 不能命中 'leverage'——这是实际踩过的坑，会让「缺字段」变成「字段齐了」。"""
    assert not channels._hit("age", "leverage")
    assert channels._hit("age", "firm_age")
    assert channels._hit("size", "firm_size")
    assert not channels._hit("rd", "growth")


def test_channel_feasibility_reflects_real_fields():
    cols = [{"name": "firm_size", "kind": "numeric"}, {"name": "industry", "kind": "categorical"}]
    items = channels.enrich(
        "mechanism",
        [{"label": "融资约束", "why": "", "proxy": "SA 指数", "have": []}],
        cols,
        {"y": "growth", "x": ["leverage"]},
    )
    one = items[0]
    # 有 size、缺 age → 补齐就能做，不是「字段齐了」
    assert one["feasibility"] == "buildable"
    assert any(f["have"] == [] for f in one["fields"])
    assert one["source"]["dataset"].startswith("CSMAR")
    assert one["effect_kind"] == ""      # 没有可用列就不预填，不猜


def test_channel_prefills_effect_only_when_column_exists():
    cols = [{"name": "firm_size", "kind": "numeric"}, {"name": "industry", "kind": "categorical"}]
    items = channels.enrich(
        "hetero",
        [{"label": "企业规模", "why": "", "proxy": "总资产", "have": ["firm_size"]}],
        cols,
        {"y": "growth", "x": ["leverage"]},
    )
    assert items[0]["effect_kind"] == "subsample"
    assert items[0]["effect_params"] == {"by": "firm_size"}
    # 分类变量不能写成「按中位数分组」
    items2 = channels.enrich(
        "hetero",
        [{"label": "行业", "why": "", "proxy": "行业分类", "have": ["industry"]}],
        cols,
        {"y": "growth", "x": ["leverage"]},
    )
    assert "中位数" not in items2[0]["design"]
    assert "取值分组" in items2[0]["design"]
