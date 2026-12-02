"""描述统计：分组比较、分布形状、异常值定位。

守的风险：
  检验   → 两组用 t、多组用方差分析，别把三组硬拆成两两比较
  口径   → 异常值按 1.5 IQR 算，和箱线图必须一致，否则图上一眼看出对不上
  默认值 → 个体键和时间键不该进描述统计，它们的「均值」没有意义
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from scipy import stats as st

from finmetrics import describe


def _df(n: int = 120) -> pd.DataFrame:
    rng = np.random.default_rng(5)
    return pd.DataFrame(
        {
            "firm": [f"F{i % 20:03d}" for i in range(n)],
            "year": [2018 + i % 6 for i in range(n)],
            "y": rng.normal(10, 2, n),
            "x": rng.normal(0, 1, n),
            "grp": ["a", "b"] * (n // 2),
        }
    )


def test_profile_matches_pandas():
    df = _df()
    row = next(r for r in describe.profile(df, ["y"]) if r["name"] == "y")
    s = df["y"]
    assert row["n"] == s.size
    assert row["mean"] == pytest.approx(round(float(s.mean()), 4))
    assert row["sd"] == pytest.approx(round(float(s.std(ddof=1)), 4))
    assert row["p50"] == pytest.approx(round(float(s.median()), 4))


def test_two_groups_use_welch_t():
    """两组用 Welch t（不假设等方差），p 值必须和 scipy 一致。"""
    df = _df()
    out = describe.compare(df, ["y"], "grp")
    a, b = df[df.grp == "a"]["y"], df[df.grp == "b"]["y"]
    want = float(st.ttest_ind(a, b, equal_var=False).pvalue)
    got = next(r for r in out["rows"] if r["name"] == "y")["p"]
    assert out["test"] == "Welch t 检验"
    assert got == pytest.approx(round(want, 4), abs=1e-4)


def test_three_groups_use_anova():
    """三组以上不能拆成两两 t 检验，要用单因素方差分析。"""
    df = _df()
    out = describe.compare(df, ["y"], "year", mode="tertile")
    assert len(out["levels"]) == 3
    assert out["test"] == "单因素方差分析"
    samples = [df.loc[m]["y"] for _, m in describe._levels(df["year"], "tertile")]
    want = float(st.f_oneway(*samples).pvalue)
    got = next(r for r in out["rows"] if r["name"] == "y")["p"]
    assert got == pytest.approx(round(want, 4), abs=1e-4)


def test_box_outliers_match_iqr_rule():
    """箱线图的异常值计数必须等于 1.5 IQR 之外的观测数，否则图和表对不上。"""
    df = _df()
    df.loc[df.index[:5], "y"] = [100, -100, 120, -120, 90]
    b = next(x for x in describe.box(df, ["y"]) if x["name"] == "y")
    s = df["y"]
    q1, q3 = s.quantile(0.25), s.quantile(0.75)
    iqr = q3 - q1
    want = int(((s < q1 - 1.5 * iqr) | (s > q3 + 1.5 * iqr)).sum())
    assert b["outliers"] == want
    # 须线要收在异常值之内，不能把极端值画成须线端点
    assert b["min"] > s.min() and b["max"] < s.max()


def test_hist_matches_numpy():
    df = _df()
    h = describe.hist(df, "y", bins=10)
    counts, edges = np.histogram(df["y"].to_numpy(), bins=10)
    assert h["counts"] == [int(c) for c in counts]
    assert h["edges"][0] == pytest.approx(round(float(edges[0]), 4))
    assert len(h["edges"]) == 11


def test_compare_skips_the_grouping_variable_itself():
    """拿 y 分组时，不能再用 y 去比 y。"""
    df = _df()
    out = describe.compare(df, ["y", "x"], "grp")
    assert all(r["name"] != "grp" for r in out["rows"])


def test_histograms_for_every_variable_are_returned():
    """前端点箱线图切换直方图，不能每点一次再往返一次。"""
    df = _df()
    out = describe.run(df, ["y", "x"])
    assert set(out["hists"]) == {"y", "x"}
    assert out["hist"]["name"] == "y"


# ---------------------------------------------------------------- 接口
def test_api_excludes_keys_from_default_variables():
    """个体键和时间键的「均值」没有意义，不该出现在描述统计里。"""
    from finmetrics.dataio import load_dataframe, profile_dataframe, save_upload
    from finmetrics.sampledata import make_firm_panel
    from learning import store

    from app.main import DescribeIn, dataset_describe

    raw = make_firm_panel().to_csv(index=False).encode("utf-8")
    did, stored = save_upload(raw, "describe_panel.csv")
    store.save_dataset(profile_dataframe(load_dataframe(stored), did, "describe_panel.csv"))

    out = dataset_describe(did, DescribeIn())
    names = [r["name"] for r in out["overall"]]
    assert "firm_id" not in names and "year" not in names
    assert "roa" in names and "growth" in names
