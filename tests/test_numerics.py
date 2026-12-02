"""数值正确性回归测试。

这是整个项目唯一不可妥协的部分：
系数、标准误、检验统计量必须与独立实现（numpy 闭式解 / 组内变换）一致。
任何改动数据清洗或模型封装的动作，都必须先让这些测试通过。
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from finmetrics.dataio import guess_panel, profile_dataframe
from finmetrics.registry import EstimationError, estimate
from finmetrics.sampledata import make_cross_section, make_firm_panel
from finmetrics.schema import ModelSpec

RTOL = 1e-8


def _ols_closed_form(y: np.ndarray, X: np.ndarray, df_resid: int | None = None) -> tuple[np.ndarray, np.ndarray]:
    """手写 OLS：返回 (系数, 经典协方差)。

    df_resid 可显式指定：组内变换后自由度是 n - N - k（个体均值被吸收），
    而不是 n - k。
    """
    XtX_inv = np.linalg.inv(X.T @ X)
    beta = XtX_inv @ X.T @ y
    resid = y - X @ beta
    n, k = X.shape
    dof = df_resid if df_resid is not None else n - k
    sigma2 = float(resid @ resid) / dof
    return beta, sigma2 * XtX_inv


def _cluster_cov(X: np.ndarray, resid: np.ndarray, groups: np.ndarray) -> np.ndarray:
    """手写聚类稳健协方差（与 statsmodels 默认小样本修正一致）。"""
    XtX_inv = np.linalg.inv(X.T @ X)
    meat = np.zeros((X.shape[1], X.shape[1]))
    uniq = pd.unique(groups)
    for g in uniq:
        mask = groups == g
        s = X[mask].T @ resid[mask]
        meat += np.outer(s, s)
    n, k = X.shape
    G = len(uniq)
    adj = (G / (G - 1)) * ((n - 1) / (n - k))
    return adj * XtX_inv @ meat @ XtX_inv


# ---------------------------------------------------------------- 横截面 OLS
def test_ols_matches_closed_form():
    df = make_cross_section()
    spec = ModelSpec(model="ols", y="return_annual", x=["momentum", "size_log"], se="nonrobust")
    res = estimate(df, spec)

    sub = df.dropna(subset=["return_annual", "momentum", "size_log"])
    y = sub["return_annual"].to_numpy(float)
    X = np.column_stack([np.ones(len(sub)), sub["momentum"].to_numpy(float), sub["size_log"].to_numpy(float)])
    beta, cov = _ols_closed_form(y, X)

    got = {p.name: p.coef for p in res.params}
    assert got["const"] == pytest.approx(beta[0], rel=RTOL, abs=1e-12)
    assert got["momentum"] == pytest.approx(beta[1], rel=RTOL, abs=1e-12)
    assert got["size_log"] == pytest.approx(beta[2], rel=RTOL, abs=1e-12)

    for i, name in enumerate(["const", "momentum", "size_log"]):
        se = [p for p in res.params if p.name == name][0].se
        assert se == pytest.approx(float(np.sqrt(cov[i, i])), rel=1e-6)


def test_ols_cluster_se_matches_manual():
    df = make_cross_section()
    spec = ModelSpec(model="ols", y="return_annual", x=["momentum", "size_log"], se="cluster", cluster="rating")
    res = estimate(df, spec)

    sub = df.dropna(subset=["return_annual", "momentum", "size_log"])
    y = sub["return_annual"].to_numpy(float)
    X = np.column_stack([np.ones(len(sub)), sub["momentum"].to_numpy(float), sub["size_log"].to_numpy(float)])
    beta, _ = _ols_closed_form(y, X)
    resid = y - X @ beta
    cov = _cluster_cov(X, resid, sub["rating"].to_numpy())

    for i, name in enumerate(["const", "momentum", "size_log"]):
        se = [p for p in res.params if p.name == name][0].se
        assert se == pytest.approx(float(np.sqrt(cov[i, i])), rel=1e-6)


def test_robust_se_changes_se_not_coef():
    df = make_cross_section()
    base = estimate(df, ModelSpec(model="ols", y="return_annual", x=["momentum", "size_log"], se="nonrobust"))
    rob = estimate(df, ModelSpec(model="ols", y="return_annual", x=["momentum", "size_log"], se="robust"))
    for a, b in zip(base.params, rob.params):
        assert a.coef == pytest.approx(b.coef, rel=RTOL)
        assert a.se != pytest.approx(b.se, rel=1e-6)


# ---------------------------------------------------------------- 面板
def _within(df: pd.DataFrame, cols: list[str], entity: str) -> pd.DataFrame:
    return df[cols].groupby(df[entity]).transform(lambda s: s - s.mean())


def test_panel_pooled_includes_constant_and_matches_manual():
    """回归测试：linearmodels 不会自动加常数项，漏掉会让系数完全错掉。"""
    df = make_firm_panel()
    spec = ModelSpec(model="panel_pooled", y="roa", x=["growth", "leverage"], entity="firm_id", time="year")
    res = estimate(df, spec)
    names = [p.name for p in res.params]
    assert "const" in names, "面板模型必须包含常数项，否则系数有偏"

    sub = df.dropna(subset=["roa", "growth", "leverage"])
    y = sub["roa"].to_numpy(float)
    X = np.column_stack([np.ones(len(sub)), sub["growth"].to_numpy(float), sub["leverage"].to_numpy(float)])
    beta, _ = _ols_closed_form(y, X)

    got = {p.name: p.coef for p in res.params}
    assert got["growth"] == pytest.approx(beta[1], rel=1e-7)
    assert got["leverage"] == pytest.approx(beta[2], rel=1e-7)


def test_panel_fe_matches_within_transformation():
    df = make_firm_panel()
    spec = ModelSpec(model="panel_fe", y="roa", x=["growth", "leverage"], entity="firm_id", time="year")
    res = estimate(df, spec)

    sub = df.dropna(subset=["roa", "growth", "leverage"]).copy()
    w = _within(sub, ["roa", "growth", "leverage"], "firm_id")
    X = w[["growth", "leverage"]].to_numpy(float)
    y = w["roa"].to_numpy(float)
    n_entities = sub["firm_id"].nunique()
    beta, cov = _ols_closed_form(y, X, df_resid=len(sub) - n_entities - X.shape[1])

    got = {p.name: p.coef for p in res.params}
    assert got["growth"] == pytest.approx(beta[0], rel=1e-7, abs=1e-9)
    assert got["leverage"] == pytest.approx(beta[1], rel=1e-7, abs=1e-9)

    se = {p.name: p.se for p in res.params}
    assert se["growth"] == pytest.approx(float(np.sqrt(cov[0, 0])), rel=1e-5)
    assert se["leverage"] == pytest.approx(float(np.sqrt(cov[1, 1])), rel=1e-5)


def test_fe_recovers_true_parameter_and_pooled_is_biased():
    """教学案例的核心：同一份数据，Pooled 有偏、FE 接近真值。"""
    df = make_firm_panel()
    fe = estimate(df, ModelSpec(model="panel_fe", y="roa", x=["growth", "leverage"], entity="firm_id", time="year"))
    pooled = estimate(
        df, ModelSpec(model="panel_pooled", y="roa", x=["growth", "leverage"], entity="firm_id", time="year")
    )
    fe_growth = [p for p in fe.params if p.name == "growth"][0].coef
    pooled_growth = [p for p in pooled.params if p.name == "growth"][0].coef
    assert fe_growth == pytest.approx(1.5, abs=0.05)
    assert abs(pooled_growth - 1.5) > 0.3


def test_panel_re_between_pooled_and_fe():
    df = make_firm_panel()
    fe = estimate(df, ModelSpec(model="panel_fe", y="roa", x=["growth", "leverage"], entity="firm_id", time="year"))
    re_ = estimate(df, ModelSpec(model="panel_re", y="roa", x=["growth", "leverage"], entity="firm_id", time="year"))
    pooled = estimate(
        df, ModelSpec(model="panel_pooled", y="roa", x=["growth", "leverage"], entity="firm_id", time="year")
    )
    g = lambda r: [p for p in r.params if p.name == "growth"][0].coef
    assert min(g(fe), g(pooled)) <= g(re_) <= max(g(fe), g(pooled))


def test_mundlak_detects_endogeneity():
    df = make_firm_panel()
    res = estimate(df, ModelSpec(model="panel_fe", y="roa", x=["growth", "leverage"], entity="firm_id", time="year"))
    mund = [d for d in res.diagnostics if d.key == "mundlak"]
    assert mund, "面板模型必须做 Mundlak 检验"
    assert mund[0].pvalue is not None and mund[0].pvalue < 0.01, "构造的数据里个体效应与 x 相关，应当拒绝正交性"


def test_time_invariant_regressor_is_absorbed():
    df = make_firm_panel()
    res = estimate(
        df,
        ModelSpec(model="panel_fe", y="roa", x=["growth", "firm_size"], entity="firm_id", time="year"),
    )
    names = [p.name for p in res.params]
    assert "firm_size" not in names
    assert any(d.key == "absorbed" for d in res.diagnostics)


def test_duplicate_panel_index_raises():
    df = make_firm_panel()
    dup = pd.concat([df, df.head(3)], ignore_index=True)
    with pytest.raises(EstimationError, match="重复"):
        estimate(dup, ModelSpec(model="panel_fe", y="roa", x=["growth"], entity="firm_id", time="year"))


def test_non_numeric_regressor_raises():
    df = make_firm_panel()
    with pytest.raises(EstimationError, match="数值"):
        estimate(df, ModelSpec(model="ols", y="roa", x=["industry"]))


# ---------------------------------------------------------------- 数据体检
def test_guess_panel_picks_id_not_continuous_variable():
    """回归测试：firm_size 是浮点连续变量，不能当成个体标识。"""
    df = make_firm_panel()
    guess = guess_panel(df)
    assert guess is not None
    assert guess.entity_col == "firm_id"
    assert guess.time_col == "year"
    assert guess.n_entities == 60
    assert guess.n_periods == 8


def test_profile_reports_missing_and_panel():
    df = make_firm_panel()
    prof = profile_dataframe(df, "ds1", "firm_panel.csv")
    assert prof.panel is not None and prof.panel.entity_col == "firm_id"
    lev = [c for c in prof.columns if c.name == "leverage"][0]
    assert lev.missing > 0


def test_cross_section_is_not_panel():
    df = make_cross_section()
    assert guess_panel(df) is None
