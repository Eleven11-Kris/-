"""教学用示例数据生成器。

数据是人工生成的，因此真实参数已知 —— 这既方便学生对照，
也让"估计是否正确"可以被严格检验（见 tests/test_numerics.py）。
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "data" / "samples"

# 真实参数（面板 DGP）
PANEL_TRUE = {"beta_x1": 1.5, "beta_x2": -0.8, "n_firms": 60, "n_years": 8, "seed": 20260101}
# 真实参数（横截面 DGP）
CS_TRUE = {"const": 2.0, "beta_x1": 1.5, "beta_x2": -0.8, "n": 300, "seed": 777}


def make_firm_panel(
    n_firms: int = PANEL_TRUE["n_firms"], n_years: int = PANEL_TRUE["n_years"], seed: int = PANEL_TRUE["seed"]
) -> pd.DataFrame:
    """公司-年度面板：个体效应与 x1 相关，因此 OLS 有偏、FE 无偏。"""
    rng = np.random.default_rng(seed)
    firms = [f"F{i:03d}" for i in range(n_firms)]
    years = list(range(2016, 2016 + n_years))

    alpha = rng.normal(0, 1.0, n_firms)  # 不可观测的个体效应
    size = rng.normal(10, 1.2, n_firms)  # 不随时间变化，FE 会被吸收

    rows = []
    for i, firm in enumerate(firms):
        for year in years:
            # x1 与个体效应相关：制造遗漏变量偏误
            x1 = 0.7 * alpha[i] + rng.normal(0, 1.0)
            leverage = np.clip(rng.normal(0.45, 0.25), 0.05, 1.3)
            eps = rng.normal(0, 0.8)
            roa = 2.0 + PANEL_TRUE["beta_x1"] * x1 + PANEL_TRUE["beta_x2"] * leverage + 0.9 * alpha[i] + eps
            rows.append(
                {
                    "firm_id": firm,
                    "year": year,
                    "roa": round(float(roa), 6),
                    "growth": round(float(x1), 6),
                    "leverage": round(float(leverage), 6),
                    "firm_size": round(float(size[i]), 6),
                    "industry": ["银行", "证券", "保险"][i % 3],
                }
            )
    df = pd.DataFrame(rows)
    # 人为制造少量缺失与重复，用于检验数据体检
    df.loc[df.sample(frac=0.01, random_state=seed).index, "leverage"] = np.nan
    return df


def make_cross_section(n: int = CS_TRUE["n"], seed: int = CS_TRUE["seed"]) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    x1 = rng.normal(0, 1, n)
    x2 = rng.normal(0, 1, n)
    e = rng.normal(0, 1, n)
    y = CS_TRUE["const"] + CS_TRUE["beta_x1"] * x1 + CS_TRUE["beta_x2"] * x2 + e
    return pd.DataFrame(
        {
            "firm_id": [f"C{i:04d}" for i in range(n)],
            "return_annual": np.round(y, 6),
            "momentum": np.round(x1, 6),
            "size_log": np.round(x2, 6),
            "rating": rng.choice(["AAA", "AA", "A", "BBB"], n),
        }
    )


def make_hetero_series(n: int = 240, seed: int = 99) -> pd.DataFrame:
    """时间序列：带异方差与自相关，用来演示标准误为什么要稳健化。"""
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2006-01-31", periods=n, freq="ME")
    x = rng.normal(0, 1, n)
    e = np.zeros(n)
    for t in range(1, n):
        e[t] = 0.6 * e[t - 1] + rng.normal(0, 0.5 + 0.4 * abs(x[t]))
    y = 0.5 + 1.2 * x + e
    return pd.DataFrame({"date": dates, "excess_return": np.round(y, 6), "factor_exposure": np.round(x, 6)})


def ensure_samples() -> dict[str, Path]:
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    files = {
        "firm_panel": SAMPLE_DIR / "firm_panel.csv",
        "cross_section": SAMPLE_DIR / "cross_section.csv",
        "hetero_series": SAMPLE_DIR / "hetero_series.csv",
    }
    if not files["firm_panel"].exists():
        make_firm_panel().to_csv(files["firm_panel"], index=False, encoding="utf-8-sig")
    if not files["cross_section"].exists():
        make_cross_section().to_csv(files["cross_section"], index=False, encoding="utf-8-sig")
    if not files["hetero_series"].exists():
        make_hetero_series().to_csv(files["hetero_series"], index=False, encoding="utf-8-sig")
    return files


if __name__ == "__main__":
    for k, v in ensure_samples().items():
        print(k, v)
