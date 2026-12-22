"""生成期末 benchmark 用的合成数据。

全部是人工 DGP，不含任何真实商业数据或个人信息。
真实参数已知，因此标准答案可以用独立实现核对，而不是「再跑一遍同一个引擎」。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"
YEARS = list(range(2015, 2023))
INDUSTRIES = ["制造", "零售", "服务", "科技", "金融"]
YEAR_EFFECT = {
    2015: -0.02,
    2016: 0.00,
    2017: 0.01,
    2018: 0.02,
    2019: 0.03,
    2020: -0.04,
    2021: 0.01,
    2022: 0.02,
}


def make_panel(
    *,
    n_firms: int = 500,
    seed: int = 20261206,
    dynamic: bool = False,
    pretrend: bool = False,
    missing: bool = True,
    ar: float = 0.0,
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    alpha = rng.normal(0, 1.0, n_firms)
    size = rng.normal(10, 1.2, n_firms)
    soe = rng.binomial(1, 0.35, n_firms)
    industry_idx = rng.integers(0, len(INDUSTRIES), n_firms)
    treat = rng.binomial(1, 0.5, n_firms)
    shock = rng.normal(0, 0.12, (len(INDUSTRIES), len(YEARS)))

    rows = []
    for i in range(n_firms):
        prev_eps = 0.0  # AR(1) 残差状态，每个企业独立
        for t_idx, year in enumerate(YEARS):
            cf = 0.08 + 0.015 * (size[i] - 10) + 0.02 * alpha[i] + rng.normal(0, 0.03)
            q = 1.2 + 0.05 * (size[i] - 10) - 0.3 * cf + 0.2 * alpha[i] + rng.normal(0, 0.2)
            risk = rng.normal(0, 1)
            roa = 0.04 + 0.01 * (size[i] - 10) + 0.4 * cf + 0.15 * alpha[i] + rng.normal(0, 0.02)
            leverage = (
                0.35
                + 0.06 * (size[i] - 10)
                - 0.3 * roa
                + 0.1 * alpha[i]
                + 0.30 * shock[industry_idx[i], t_idx]
                + 0.08 * risk
                + rng.normal(0, 0.04)
            )
            investment = (
                0.6
                + 0.12 * cf
                + 0.03 * q
                - 0.02 * leverage
                + 0.4 * alpha[i]
                + YEAR_EFFECT[year]
                + 0.04 * risk
                + prev_eps
            )
            prev_eps = ar * prev_eps + rng.normal(0, 0.02)  # 下一期的 AR 分量
            post = 1 if year >= 2019 else 0
            policy = int(treat[i] * post)
            if dynamic:
                if treat[i] and year >= 2019:
                    investment += {0: 0.01, 1: 0.02, 2: 0.03, 3: 0.04}.get(year - 2019, 0.04)
            else:
                investment += 0.03 * policy
                roa += 0.005 * policy
            if pretrend and treat[i]:
                investment += 0.02 * (year - 2015)
            investment = max(float(investment), 0.01)

            peer_leverage = (
                0.3
                + 0.30 * shock[industry_idx[i], t_idx]
                + rng.normal(0, 0.02)
            )
            peer_leverage2 = (
                0.3
                + 0.20 * shock[industry_idx[i], t_idx]
                + rng.normal(0, 0.15)
            )
            rows.append(
                {
                    "firm_id": f"F{i:03d}",
                    "year": year,
                    "industry": INDUSTRIES[industry_idx[i]],
                    "soe": int(soe[i]),
                    "firm_size": round(float(size[i]), 6),
                    "log_size": round(float(np.log(size[i])), 6),
                    "cf": round(float(cf), 6),
                    "q": round(float(q), 6),
                    "roa": round(float(roa), 6),
                    "leverage": round(float(leverage), 6),
                    "investment": round(float(investment), 6),
                    "log_investment": round(float(np.log(investment)), 6),
                    "treat": int(treat[i]),
                    "post": post,
                    "policy": policy,
                    "cf_soe": round(float(cf * soe[i]), 6),
                    "peer_leverage": round(float(peer_leverage), 6),
                    "peer_leverage2": round(float(peer_leverage2), 6),
                    "weak_iv": round(float(rng.normal(0, 1)), 6),
                    "cf_measured": round(float(cf + rng.normal(0, 0.05)), 6),
                }
            )

    df = pd.DataFrame(rows)
    if missing:
        idx = rng.choice(df.index, size=max(1, int(len(df) * 0.01)), replace=False)
        df.loc[idx, "leverage"] = np.nan
        idx2 = rng.choice(df.index, size=max(1, int(len(df) * 0.005)), replace=False)
        df.loc[idx2, "q"] = np.nan
    return df


def make_cross_section(n: int = 800, seed: int = 20261202) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    x1 = rng.normal(0, 1, n)
    x1_measured = x1 + rng.normal(0, 0.3, n)
    x2 = 0.95 * x1 + rng.normal(0, 0.1, n)
    x3 = rng.normal(0, 1, n)
    log_size = rng.normal(5, 1, n)
    high_tech = rng.binomial(1, 0.4, n)
    x1_high = x1 * high_tech
    eps = (0.5 + 0.4 * np.abs(x1)) * rng.normal(0, 1, n)
    y = (
        1.0
        + 1.2 * x1
        - 0.7 * x2
        + 0.4 * x3
        + 0.25 * log_size
        + 0.2 * high_tech
        + 0.3 * x1_high
        + eps
    )
    log_y = (
        1.5
        + 0.6 * x1
        - 0.3 * x2
        + 0.1 * log_size
        + 0.2 * high_tech
        + (0.3 + 0.2 * np.abs(x1)) * rng.normal(0, 1, n)
    )

    female = rng.binomial(1, 0.45, n)
    educ = np.clip(rng.normal(14, 2.5, n), 6, 22)
    experience = rng.uniform(0, 30, n)
    log_wage = (
        2.0
        + 0.12 * educ
        + 0.08 * experience
        - 0.001 * experience**2
        + 0.05 * female
        + 0.03 * female * educ
        + rng.normal(0, 0.1, n)
    )
    return pd.DataFrame(
        {
            "firm_id": [f"C{i:04d}" for i in range(n)],
            "x1": np.round(x1, 6),
            "x1_measured": np.round(x1_measured, 6),
            "x2": np.round(x2, 6),
            "x3": np.round(x3, 6),
            "log_size": np.round(log_size, 6),
            "high_tech": high_tech,
            "x1_high": np.round(x1_high, 6),
            "y": np.round(y, 6),
            "log_y": np.round(log_y, 6),
            "female": female,
            "educ": np.round(educ, 6),
            "experience": np.round(experience, 6),
            "female_educ": np.round(female * educ, 6),
            "log_wage": np.round(log_wage, 6),
        }
    )


def make_rd(n: int = 1500, seed: int = 20261203, bunching: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    score = rng.uniform(-1, 1, n)
    manipulated = np.zeros(n, dtype=bool)
    if bunching:
        idx = rng.choice(n, size=bunching, replace=False)
        score[idx] = rng.uniform(0.003, 0.05, bunching)
        manipulated[idx] = True
    d = (score >= 0).astype(int)
    covariate = 0.5 + 0.2 * score + rng.normal(0, 0.2, n)
    y = 0.5 + 0.4 * score + 0.15 * d + 0.12 * d * score + rng.normal(0, 0.15, n)
    # 操纵进处理组的个体系统性更差：跳跃估计被拉低，这才是堆积的后果
    y[manipulated] -= 0.35
    return pd.DataFrame(
        {
            "unit_id": [f"R{i:04d}" for i in range(n)],
            "score": np.round(score, 6),
            "treated": d,
            "covariate": np.round(covariate, 6),
            "y": np.round(y, 6),
        }
    )


def make_staggered(n_firms: int = 250, seed: int = 20261204) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    alpha = rng.normal(0, 1, n_firms)
    size = rng.normal(10, 1.2, n_firms)
    adopt = rng.choice([2017, 2018, 2019, 2020, 9999], size=n_firms, p=[0.2, 0.2, 0.25, 0.2, 0.15])
    rows = []
    for i in range(n_firms):
        for year in YEARS:
            cf = 0.08 + 0.015 * (size[i] - 10) + 0.02 * alpha[i] + rng.normal(0, 0.03)
            q = 1.2 + 0.05 * (size[i] - 10) - 0.3 * cf + 0.2 * alpha[i] + rng.normal(0, 0.2)
            post = int(year >= adopt[i])
            effect = 0.02 + 0.008 * (year - adopt[i]) if post else 0.0
            investment = (
                0.2
                + 0.1 * cf
                + 0.03 * q
                + 0.4 * alpha[i]
                + YEAR_EFFECT[year]
                + effect
                + rng.normal(0, 0.03)
            )
            rows.append(
                {
                    "firm_id": f"S{i:03d}",
                    "year": year,
                    "cf": round(float(cf), 6),
                    "q": round(float(q), 6),
                    "investment": round(float(max(investment, 0.01)), 6),
                    "treat": int(adopt[i] != 9999),
                    "post": post,
                    "adopt_year": int(adopt[i]),
                }
            )
    return pd.DataFrame(rows)


def make_truncated(n: int = 2000, seed: int = 20261205) -> pd.DataFrame:
    """截断样本：y* 只有大于阈值才被观测（选择在结果变量上）。

    用来考「样本截断 → OLS 斜率向零衰减」的判断。
    真实斜率 1.5 已知，截断样本上的 OLS 斜率会明显小于 1.5。
    """
    rng = np.random.default_rng(seed)
    x1 = rng.normal(0, 1, n)
    x2 = rng.normal(0, 1, n)
    y_star = 1.0 + 1.5 * x1 - 0.6 * x2 + rng.normal(0, 1, n)
    keep = y_star > 1.2
    return pd.DataFrame(
        {
            "unit_id": [f"T{i:04d}" for i in range(int(keep.sum()))],
            "x1": np.round(x1[keep], 6),
            "x2": np.round(x2[keep], 6),
            "y": np.round(y_star[keep], 6),
        }
    )


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    panel = make_panel()
    panel.to_csv(DATA_DIR / "panel.csv", index=False)
    make_panel(dynamic=True).to_csv(DATA_DIR / "event.csv", index=False)
    make_panel(pretrend=True).to_csv(DATA_DIR / "panel_pretrend.csv", index=False)

    dup = pd.concat([panel, panel.sample(25, random_state=7)], ignore_index=True)
    dup.to_csv(DATA_DIR / "panel_dup.csv", index=False)

    outlier = panel.copy()
    idx = outlier["investment"].nlargest(12).index
    outlier.loc[idx, "investment"] = outlier.loc[idx, "investment"] * 8
    outlier.to_csv(DATA_DIR / "panel_outlier.csv", index=False)

    make_cross_section().to_csv(DATA_DIR / "cross_section.csv", index=False)
    make_rd().to_csv(DATA_DIR / "rd.csv", index=False)
    make_rd(bunching=60).to_csv(DATA_DIR / "rd_bunching.csv", index=False)
    make_staggered().to_csv(DATA_DIR / "staggered.csv", index=False)

    master = panel[["firm_id", "industry", "soe", "firm_size"]].drop_duplicates("firm_id")
    master.to_csv(DATA_DIR / "firm_master.csv", index=False)
    fin = panel[~panel["firm_id"].isin(sorted(panel["firm_id"].unique())[-20:])]
    fin[["firm_id", "year", "roa", "leverage", "investment"]].to_csv(
        DATA_DIR / "firm_fin.csv", index=False
    )

    # ---- 100 题扩展数据 ----
    make_panel(ar=0.55).to_csv(DATA_DIR / "panel_ar.csv", index=False)

    make_truncated().to_csv(DATA_DIR / "truncated.csv", index=False)

    did_missing = panel[~((panel["treat"] == 1) & (panel["post"] == 0))]
    did_missing.to_csv(DATA_DIR / "did_missing_cell.csv", index=False)

    print(f"数据已写入 {DATA_DIR}")
    for path in sorted(DATA_DIR.glob("*.csv")):
        print(f"  {path.name}: {len(pd.read_csv(path))} 行")


if __name__ == "__main__":
    main()
