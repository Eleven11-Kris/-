"""指标构建：四则运算、滚动窗口、分组残差。

守的风险：
  安全   → 公式是学生输入的，直接 eval 等于把本机交出去
  泄露   → 滚动窗口含当期，指标里混进未来信息，回归结果全废
  样本   → 滚动和分组都会吃样本，不报告损失学生会以为结果可比
  覆盖   → 派生列必须落成新数据集，不能改原始数据
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from finmetrics import derive
from finmetrics.derive import DeriveSpec


def _panel(n: int = 20, t: int = 6) -> pd.DataFrame:
    rng = np.random.default_rng(7)
    rows = []
    for i in range(n):
        for k in range(t):
            rows.append(
                {"firm": f"F{i:03d}", "year": 2018 + k, "roa": rng.normal(2, 1),
                 "lev": rng.uniform(0.2, 0.8), "size": rng.normal(10, 1)}
            )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- 四则运算
def test_expr_computes_elementwise():
    df = _panel()
    out, rep = derive.run(df, DeriveSpec(kind="expr", expr="roa / lev", name="r"))
    assert out["r"].iloc[0] == pytest.approx(df["roa"].iloc[0] / df["lev"].iloc[0])
    assert rep["valid"] == len(df) - int(df["roa"].isna().sum())


@pytest.mark.parametrize("bad", [
    "__import__('os').system('echo hi')",
    "roa.__class__",
    "open('x')",
    "no_such_col + 1",
    "roa if lev > 0 else 0",
])
def test_expr_rejects_anything_outside_arithmetic(bad):
    """公式来自学生输入，只允许列名与四则运算——其余一律在解析阶段拦掉。"""
    with pytest.raises(derive.DeriveError):
        derive.run(_panel(), DeriveSpec(kind="expr", expr=bad))


def test_expr_allows_whitelisted_functions():
    out, _ = derive.run(_panel(), DeriveSpec(kind="expr", expr="log(abs(roa) + 1)", name="lr"))
    assert out["lr"].notna().all()


def test_expr_refuses_to_overwrite_existing_column():
    with pytest.raises(derive.DeriveError, match="已经存在"):
        derive.run(_panel(), DeriveSpec(kind="expr", expr="roa * 2", name="roa"))


# ---------------------------------------------------------------- 清洗 / 哑变量
def test_clean_strips_percent_commas_and_placeholders():
    df = pd.DataFrame({"a": ["12.3%", "1,234.5", "—", "5"]})
    out, rep = derive.run(df, DeriveSpec(kind="clean", source="a"))
    assert out["a_num"].iloc[0] == pytest.approx(12.3), "百分号只去掉，不除以 100"
    assert out["a_num"].iloc[1] == pytest.approx(1234.5)
    assert np.isnan(out["a_num"].iloc[2])
    assert rep["percent"] is True
    assert rep["placeholders"] == 1


def test_dummy_uses_most_frequent_as_reference():
    df = pd.DataFrame({"ind": ["A", "A", "B", "C", None]})
    out, rep = derive.run(df, DeriveSpec(kind="dummy", source="ind"))
    assert rep["names"] == ["ind_dummy_B", "ind_dummy_C"]
    assert out["ind_dummy_B"].tolist()[:4] == [0.0, 0.0, 1.0, 0.0]
    assert np.isnan(out["ind_dummy_B"].iloc[4]), "缺失不能当成某一类"


def test_dummy_can_target_one_level():
    df = pd.DataFrame({"ind": ["A", "B", "C"]})
    out, rep = derive.run(df, DeriveSpec(kind="dummy", source="ind", level="C"))
    assert rep["names"] == ["ind_dummy_C"]
    assert out["ind_dummy_C"].tolist() == [0.0, 0.0, 1.0]


def test_dummy_refuses_too_many_levels():
    df = pd.DataFrame({"ind": list("ABCDEF")})
    with pytest.raises(derive.DeriveError, match="超过上限"):
        derive.run(df, DeriveSpec(kind="dummy", source="ind", max_levels=3))


# ---------------------------------------------------------------- 滚动
def test_rolling_is_per_entity_and_respects_lag():
    df = _panel()
    out, rep = derive.run(
        df, DeriveSpec(kind="rolling", source="roa", window=3, lag=1, entity="firm", time="year")
    )
    g = out[out["firm"] == "F000"].sort_values("year").reset_index(drop=True)
    # lag=1：第一期一定没有值（没有历史）
    assert pd.isna(g.loc[0, "roa_mean3_lag1"])
    # 第二期的「过去 3 期均值」就是第一期本身
    assert g.loc[1, "roa_mean3_lag1"] == pytest.approx(g.loc[0, "roa"])
    # 不能跨个体串行：lag=1 之后，第 3 期的窗口是第 0/1/2 期（不含当期）
    assert g.loc[3, "roa_mean3_lag1"] == pytest.approx(g.loc[0:2, "roa"].mean())


def test_rolling_reports_how_many_rows_it_eats():
    df = _panel(n=20, t=6)
    _, rep = derive.run(df, DeriveSpec(kind="rolling", source="roa", window=3, lag=1, entity="firm", time="year"))
    assert rep["missing"] == 20, "每个个体第一期没有历史，正好 20 行"
    assert rep["missing_rate"] == pytest.approx(20 / 120, abs=1e-4)


def test_rolling_without_lag_warns_about_lookahead():
    """含当期的窗口是前视偏差，必须在报告里点出来，不能沉默。"""
    _, rep = derive.run(_panel(), DeriveSpec(kind="rolling", source="roa", window=3, lag=0, entity="firm", time="year"))
    assert any("前视偏差" in n for n in rep["notes"])


def test_rolling_rejects_negative_lag_and_bad_func():
    with pytest.raises(derive.DeriveError):
        derive.run(_panel(), DeriveSpec(kind="rolling", source="roa", lag=-1))
    with pytest.raises(derive.DeriveError):
        derive.run(_panel(), DeriveSpec(kind="rolling", source="roa", func="median"))


# ---------------------------------------------------------------- 残差
def test_residual_recovers_known_noise():
    rng = np.random.default_rng(3)
    n = 240
    d = pd.DataFrame({"x": rng.normal(size=n), "grp": ["a", "b"] * (n // 2)})
    d["y"] = 2.0 * d["x"] + rng.normal(0, 0.1, n)
    out, rep = derive.run(d, DeriveSpec(kind="residual", source="y", controls=["x"], by=["grp"], min_obs=10))
    resid = out["y_resid"].dropna()
    assert rep["groups_used"] == 2
    assert resid.mean() == pytest.approx(0.0, abs=0.02)
    assert resid.abs().max() < 0.5, "残差应该只剩噪声"


def test_residual_skips_groups_that_are_too_small():
    """每组都不够观测时要明确说「估不出来」，而不是甩一列 NaN 出去。"""
    df = pd.DataFrame({"y": [1.0, 2, 3, 4, 5, 6], "x": [1.0, 2, 3, 4, 5, 6], "g": ["a", "a", "a", "b", "b", "b"]})
    with pytest.raises(derive.DeriveError, match="最少"):
        derive.run(df, DeriveSpec(kind="residual", source="y", controls=["x"], by=["g"], min_obs=5))


def test_residual_warns_when_not_grouped():
    """不分年度分行业估，正常水平会混在一起——Jones 类指标最容易错在这里。"""
    df = _panel()
    df["y"] = df["roa"] * 2 + np.random.default_rng(1).normal(0, 0.1, len(df))
    _, rep = derive.run(df, DeriveSpec(kind="residual", source="y", controls=["roa"], min_obs=5))
    assert any("没有分年度" in n for n in rep["notes"])


# ---------------------------------------------------------------- 接口
def test_derive_preview_does_not_persist_then_save_creates_dataset():
    from finmetrics.dataio import load_dataframe, profile_dataframe, save_upload
    from learning import store

    from app.main import DeriveIn, dataset_derive

    raw = _panel().to_csv(index=False).encode("utf-8")
    did, stored = save_upload(raw, "derive_panel.csv")
    store.save_dataset(profile_dataframe(load_dataframe(stored), did, "derive_panel.csv"))
    spec = DeriveSpec(kind="expr", expr="roa / lev", name="roa_per_lev")

    preview = dataset_derive(did, DeriveIn(spec=spec, save=False))
    assert preview["dataset_id"] == ""
    assert preview["report"]["valid"] > 0

    saved = dataset_derive(did, DeriveIn(spec=spec, save=True))
    assert saved["dataset_id"], "确认后必须落成新数据集"
    row = next(r for r in store.list_datasets() if r["dataset_id"] == saved["dataset_id"])
    assert row["kind"] == "derived"
    assert row["meta"]["derive"]["name"] == "roa_per_lev"

    # 原始数据不能被改：源数据集里仍然没有这一列
    assert "roa_per_lev" not in load_dataframe(stored).columns


def test_derive_preview_lists_all_dummy_columns():
    """哑变量一次生成多列，预览必须把每一列都摆出来，不能只显示第一列。"""
    from finmetrics.dataio import load_dataframe, profile_dataframe, save_upload
    from learning import store

    from app.main import DeriveIn, dataset_derive

    df = pd.DataFrame({"ind": ["A", "A", "B", "C"] * 3, "y": list(range(12))})
    did, stored = save_upload(df.to_csv(index=False).encode("utf-8"), "dummy_api.csv")
    store.save_dataset(profile_dataframe(load_dataframe(stored), did, "dummy_api.csv"))

    preview = dataset_derive(did, DeriveIn(spec=DeriveSpec(kind="dummy", source="ind"), save=False))
    assert preview["preview"]["columns"] == ["ind_dummy_B", "ind_dummy_C"]
    assert all(len(row) == 2 for row in preview["preview"]["rows"])
