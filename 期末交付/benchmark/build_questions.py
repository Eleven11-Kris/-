"""生成 50 道期末 benchmark 题、标准答案与连续评分细则。

运行：
    python -m benchmark.build_questions

题目不依赖任何真实商业数据；所有 CSV 由 make_data.py 用固定种子生成。
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from linearmodels.iv import IV2SLS
from linearmodels.panel import PanelOLS, RandomEffects
from scipy import stats
from statsmodels.stats.diagnostic import het_breuschpagan
from statsmodels.stats.outliers_influence import variance_inflation_factor
from statsmodels.stats.stattools import durbin_watson, jarque_bera

from benchmark import make_data

BASE = Path(__file__).resolve().parent
DATA_DIR = BASE / "data"
OUT = BASE / "questions.jsonl"


# ---------------------------------------------------------------- 独立参考实现
# 这些函数只用 statsmodels / linearmodels，不调用 finmetrics，
# 避免「用同一个引擎给自己判卷」。


def _ols(df: pd.DataFrame, y: str, x: list[str], cov: str | None = "HC1", cluster: str | None = None):
    cols = [y, *x] + ([cluster] if cluster else [])
    data = df[cols].dropna()
    X = sm.add_constant(data[x], has_constant="add")
    model = sm.OLS(data[y], X)
    if cluster:
        return model.fit(cov_type="cluster", cov_kwds={"groups": data[cluster]})
    if cov:
        return model.fit(cov_type=cov)
    return model.fit()


def _panel(
    df: pd.DataFrame,
    y: str,
    x: list[str],
    *,
    entity: str = "firm_id",
    time: str = "year",
    entity_effects: bool = True,
    time_effects: bool = False,
):
    data = df[[y, *x, entity, time]].dropna().set_index([entity, time])
    X = sm.add_constant(data[x], has_constant="add")
    fit = PanelOLS(
        data[y],
        X,
        entity_effects=entity_effects,
        time_effects=time_effects,
        drop_absorbed=True,
    ).fit(cov_type="clustered", cluster_entity=True)
    return fit, data


def _re(df: pd.DataFrame, y: str, x: list[str], *, entity: str = "firm_id", time: str = "year"):
    data = df[[y, *x, entity, time]].dropna().set_index([entity, time])
    X = sm.add_constant(data[x], has_constant="add")
    return RandomEffects(data[y], X).fit(cov_type="clustered", cluster_entity=True)


def _hausman_p(df: pd.DataFrame, y: str, x: list[str]) -> float:
    fe, _ = _panel(df, y, x)
    re_fit = _re(df, y, x)
    common = [c for c in fe.params.index if c in re_fit.params.index and c != "const"]
    diff = fe.params[common].to_numpy() - re_fit.params[common].to_numpy()
    vdiff = fe.cov.loc[common, common].to_numpy() - re_fit.cov.loc[common, common].to_numpy()
    stat = float(diff @ np.linalg.pinv(vdiff) @ diff)
    return float(stats.chi2.sf(stat, len(common)))


def _mundlak_p(df: pd.DataFrame, y: str, x: list[str]) -> float:
    """相关随机效应（Mundlak）检验：RE 中加入组内均值，联合检验均值项。"""
    data = df[[y, *x, "firm_id", "year"]].dropna().set_index(["firm_id", "year"])
    means = data.groupby(level=0)[x].transform("mean").rename(columns={c: f"{c}_bar" for c in x})
    X = sm.add_constant(pd.concat([data[x], means], axis=1), has_constant="add")
    fit = RandomEffects(data[y], X).fit(cov_type="clustered", cluster_entity=True)
    names = [f"{c}_bar" for c in x]
    idx = [fit.params.index.get_loc(n) for n in names]
    b = fit.params.iloc[idx].to_numpy()
    V = fit.cov.iloc[idx, idx].to_numpy()
    stat = float(b @ np.linalg.pinv(V) @ b)
    return float(stats.chi2.sf(stat, len(names)))


def _demean(data: pd.DataFrame, cols: list[str], time_effects: bool) -> pd.DataFrame:
    out = data[cols].astype(float).copy()
    out = out - out.groupby(level=0).transform("mean")
    if time_effects:
        out = out - out.groupby(level=1).transform("mean") + out.mean()
    return out


def _iv(
    df: pd.DataFrame,
    y: str,
    exog: list[str],
    endog: list[str],
    instr: list[str],
    *,
    fe: bool = False,
    time_effects: bool = True,
    entity: str = "firm_id",
    time: str = "year",
):
    if fe:
        data = df[[y, *exog, *endog, *instr, entity, time]].dropna().set_index([entity, time])
        z = _demean(data, [y, *exog, *endog, *instr], time_effects)
        ex = z[exog] if exog else pd.DataFrame(index=z.index)
        fit = IV2SLS(z[y], ex, z[endog], z[instr]).fit(
            cov_type="clustered", clusters=z.index.get_level_values(0)
        )
    else:
        data = df[[y, *exog, *endog, *instr, entity]].dropna()
        ex = sm.add_constant(data[exog], has_constant="add") if exog else pd.DataFrame(
            {"const": 1.0}, index=data.index
        )
        fit = IV2SLS(data[y], ex, data[endog], data[instr]).fit(
            cov_type="clustered", clusters=data[entity]
        )
    return fit


def _first_stage_F(
    df: pd.DataFrame,
    endog: str,
    exog: list[str],
    instr: list[str],
    *,
    fe: bool = False,
    time_effects: bool = True,
) -> tuple[float, float]:
    if fe:
        data = df[[endog, *exog, *instr, "firm_id", "year"]].dropna().set_index(["firm_id", "year"])
        z = _demean(data, [endog, *exog, *instr], time_effects)
        X = sm.add_constant(z[[*exog, *instr]], has_constant="add") if exog else z[instr]
        fit = sm.OLS(z[endog], X).fit()
    else:
        data = df[[endog, *exog, *instr]].dropna()
        X = sm.add_constant(data[[*exog, *instr]], has_constant="add")
        fit = sm.OLS(data[endog], X).fit()
    test = fit.f_test(", ".join(f"{c} = 0" for c in instr))
    return float(test.fvalue), float(test.pvalue)


def _sargan(
    df: pd.DataFrame,
    y: str,
    exog: list[str],
    endog: list[str],
    instr: list[str],
    *,
    fe: bool = False,
    time_effects: bool = True,
) -> float:
    fit = _iv(df, y, exog, endog, instr, fe=fe, time_effects=time_effects)
    if fe:
        data = df[[y, *exog, *endog, *instr, "firm_id", "year"]].dropna().set_index(["firm_id", "year"])
        z = _demean(data, [y, *exog, *endog, *instr], time_effects)
        X = pd.concat([z[exog], z[endog]], axis=1)
        resid = z[y] - X @ fit.params
        aux = sm.OLS(resid, sm.add_constant(z[[*exog, *instr]], has_constant="add")).fit()
    else:
        data = df[[y, *exog, *endog, *instr, "firm_id"]].dropna()
        X = sm.add_constant(data[[*exog, *endog]], has_constant="add")
        resid = data[y] - X @ fit.params
        aux = sm.OLS(resid, sm.add_constant(data[[*exog, *instr]], has_constant="add")).fit()
    stat = float(len(resid) * aux.rsquared)
    df_over = len(instr) - len(endog)
    return float(stats.chi2.sf(stat, df_over)) if df_over > 0 else 1.0


def _dwh_p(
    df: pd.DataFrame,
    y: str,
    exog: list[str],
    endog: str,
    instr: list[str],
    *,
    fe: bool = False,
    time_effects: bool = True,
) -> float:
    if fe:
        data = df[[y, *exog, endog, *instr, "firm_id", "year"]].dropna().set_index(["firm_id", "year"])
        z = _demean(data, [y, *exog, endog, *instr], time_effects)
        first = sm.OLS(z[endog], sm.add_constant(z[[*exog, *instr]], has_constant="add")).fit()
        resid = first.resid.rename("_v")
        X = sm.add_constant(pd.concat([z[exog], z[[endog]], resid], axis=1), has_constant="add")
        second = sm.OLS(z[y], X).fit()
    else:
        data = df[[y, *exog, endog, *instr]].dropna()
        first = sm.OLS(data[endog], sm.add_constant(data[[*exog, *instr]], has_constant="add")).fit()
        resid = first.resid.rename("_v")
        X = sm.add_constant(pd.concat([data[exog], data[[endog]], resid], axis=1), has_constant="add")
        second = sm.OLS(data[y], X).fit()
    return float(second.pvalues["_v"])


def _did(
    df: pd.DataFrame,
    *,
    y: str = "investment",
    controls: list[str] | None = None,
    entity: str = "firm_id",
    time: str = "year",
):
    controls = controls or []
    data = df[[y, "policy", *controls, entity, time]].dropna().set_index([entity, time])
    X = sm.add_constant(data[["policy", *controls]], has_constant="add")
    fit = PanelOLS(
        data[y], X, entity_effects=True, time_effects=True, drop_absorbed=True
    ).fit(cov_type="clustered", cluster_entity=True)
    return fit


def _joint_p(fit, names: list[str]) -> float | None:
    names = [n for n in names if n in fit.params.index]
    if not names:
        return None
    idx = [fit.params.index.get_loc(n) for n in names]
    b = fit.params.iloc[idx].to_numpy()
    V = fit.cov.iloc[idx, idx].to_numpy()
    stat = float(b @ np.linalg.pinv(V) @ b)
    return float(stats.chi2.sf(stat, len(names)))


def _event(
    df: pd.DataFrame,
    y: str,
    treat: str,
    policy_time: float,
    window: tuple[int, int],
    base: int = -1,
    controls: list[str] | None = None,
    entity: str = "firm_id",
    time: str = "year",
):
    controls = controls or []
    data = df[[y, treat, time, *controls, entity]].dropna().copy()
    data["_rel"] = data[time].astype(float) - policy_time
    data = data[(data["_rel"] >= window[0]) & (data["_rel"] <= window[1])]
    data = data.set_index([entity, time])
    periods = sorted(int(k) for k in data["_rel"].unique() if int(k) != base)
    cols = []
    for k in periods:
        name = f"es_{k}"
        data[name] = (data["_rel"] == k).astype(float) * data[treat]
        cols.append(name)
    X = sm.add_constant(data[[*controls, *cols]], has_constant="add")
    fit = PanelOLS(
        data[y], X, entity_effects=True, time_effects=True, drop_absorbed=True
    ).fit(cov_type="clustered", cluster_entity=True)
    pre = [f"es_{k}" for k in periods if k < 0]
    return fit, periods, pre


def _rd(df: pd.DataFrame, y: str, cutoff: float, bandwidth: float, covars: list[str] | None = None):
    covars = covars or []
    data = df[(df["score"] - cutoff).abs() <= bandwidth].copy()
    data["_r"] = data["score"] - cutoff
    data["_d"] = (data["_r"] >= 0).astype(float)
    data["_rd"] = data["_d"] * data["_r"]
    X = sm.add_constant(data[["_d", "_r", "_rd", *covars]], has_constant="add")
    return sm.OLS(data[y], X).fit(cov_type="HC1")


def _vif(df: pd.DataFrame, x: list[str]) -> tuple[float, str]:
    data = df[x].dropna()
    X = sm.add_constant(data, has_constant="add")
    values = []
    for i, col in enumerate(X.columns):
        if col == "const":
            continue
        values.append((float(variance_inflation_factor(X.to_numpy(), i)), col))
    return max(values, key=lambda t: t[0])


def _winsorize(s: pd.Series, lower: float = 0.01, upper: float = 0.99) -> pd.Series:
    lo, hi = s.quantile(lower), s.quantile(upper)
    return s.clip(lo, hi)


# ---------------------------------------------------------------- 构建工具


def _crit(
    cid: str,
    label: str,
    value: float,
    tol: float,
    weight: float,
    aliases: list[str] | None = None,
    mode: str = "absolute",
) -> dict:
    return {
        "id": cid,
        "label": label,
        "type": "numeric",
        "value": round(float(value), 6),
        "tol": tol,
        "tol_mode": mode,
        "weight": weight,
        "aliases": aliases or [],
    }


def _concept(cid: str, label: str, any_: list[str], weight: float) -> dict:
    return {"id": cid, "label": label, "type": "concept", "any": any_, "weight": weight}


def _all(cid: str, label: str, groups: list[list[str]], weight: float) -> dict:
    return {"id": cid, "label": label, "type": "concept", "all": groups, "weight": weight}


QUESTIONS: list[dict] = []


def add(
    qid: str,
    category: str,
    capability: str,
    horizon: str,
    difficulty: str,
    data: str,
    question: str,
    answer_keys: dict,
    criteria: list[dict],
    *,
    penalties: list[dict] | None = None,
    traps: list[str] | None = None,
    reference: str = "",
    data_files: list[str] | None = None,
) -> None:
    QUESTIONS.append(
        {
            "id": qid,
            "category": category,
            "capability": capability,
            "horizon": horizon,
            "difficulty": difficulty,
            "data": data,
            "data_files": data_files or [data],
            "question": question,
            "answer_keys": answer_keys,
            "rubric": {"criteria": criteria, "penalties": penalties or []},
            "traps": traps or [],
            "reference": reference,
        }
    )


def build() -> list[dict]:
    panel = pd.read_csv(DATA_DIR / "panel.csv")
    event = pd.read_csv(DATA_DIR / "event.csv")
    pretrend = pd.read_csv(DATA_DIR / "panel_pretrend.csv")
    dup = pd.read_csv(DATA_DIR / "panel_dup.csv")
    outlier = pd.read_csv(DATA_DIR / "panel_outlier.csv")
    cross = pd.read_csv(DATA_DIR / "cross_section.csv")
    rd = pd.read_csv(DATA_DIR / "rd.csv")
    bunch = pd.read_csv(DATA_DIR / "rd_bunching.csv")
    staggered = pd.read_csv(DATA_DIR / "staggered.csv")
    master = pd.read_csv(DATA_DIR / "firm_master.csv")
    fin = pd.read_csv(DATA_DIR / "firm_fin.csv")

    # ---------------- 1. OLS 与解释（5 题）
    fit = _ols(cross, "y", ["x1", "x3"])
    add(
        "q01", "OLS", "遗漏变量", "short", "medium", "cross_section.csv",
        "使用 cross_section.csv，估计 y 对 x1、x3 的 OLS（HC1）。报告 x1 的系数与标准误，并说明这个系数是否等于 x1 的边际效应。",
        {"x1_coef": "x1 的系数", "x1_se": "x1 的 HC1 标准误"},
        [
            _crit("x1_coef", "x1 系数", fit.params["x1"], 0.05, 35, ["x1系数"]),
            _crit("x1_se", "x1 标准误", fit.bse["x1"], 0.02, 15, ["x1标准误"]),
            _concept("method", "方法", ["OLS", "普通最小二乘"], 10),
            _concept("why", "原因", ["遗漏", "x2", "相关", "偏误"], 25),
            _concept("interp", "解释", ["不等于", "有偏", "不能直接"], 15),
        ],
        traps=["把遗漏变量后的系数当成边际效应"],
        reference="statsmodels OLS + HC1",
    )

    fit2 = _ols(cross, "y", ["x1", "x2", "x3"])
    add(
        "q02", "OLS", "共线性", "short", "medium", "cross_section.csv",
        "在 q01 中加入 x2，重新估计 y ~ x1 + x2 + x3（HC1）。报告 x1 与 x2 的系数，并说明 x1 系数为什么变化。",
        {"x1_coef": "加入 x2 后 x1 的系数", "x2_coef": "x2 的系数"},
        [
            _crit("x1_coef", "x1 系数", fit2.params["x1"], 0.05, 30),
            _crit("x2_coef", "x2 系数", fit2.params["x2"], 0.05, 20),
            _concept("method", "方法", ["OLS", "普通最小二乘"], 10),
            _all("why", "变化原因", [["遗漏", "omitted"], ["相关", "共线", "x1"]], 25),
            _concept("interp", "解释", ["偏误", "不等于", "标准误"], 15),
        ],
        traps=["把共线性当成内生性"],
    )

    fit3 = _ols(cross, "log_y", ["log_size", "x1", "x2"])
    add(
        "q03", "OLS", "弹性解释", "short", "easy", "cross_section.csv",
        "估计 log_y ~ log_size + x1 + x2（HC1），报告 log_size 的系数，并说明它的经济含义。",
        {"log_size_coef": "log_size 的系数"},
        [
            _crit("log_size_coef", "log_size 系数", fit3.params["log_size"], 0.02, 40),
            _concept("method", "方法", ["对数", "log", "双对数"], 15),
            _concept("interp", "解释", ["弹性", "1%", "百分之一"], 30),
            _concept("diagnostic", "诊断", ["稳健", "HC1", "异方差"], 15),
        ],
        traps=["把对数系数解释成水平变化"],
    )

    max_vif, max_name = _vif(cross, ["x1", "x2", "x3"])
    add(
        "q04", "OLS", "共线性", "short", "medium", "cross_section.csv",
        "对 y ~ x1 + x2 + x3 做 OLS，计算各自变量的 VIF。报告最大 VIF 及其对应变量，并说明共线性对系数和标准误的影响。",
        {"max_vif": "最大 VIF", "max_vif_var": "最大 VIF 对应变量"},
        [
            _crit("max_vif", "最大 VIF", max_vif, 0.5, 35),
            {"id": "max_vif_var", "label": "变量名", "type": "choice", "value": max_name, "weight": 20},
            _concept("effect", "影响", ["标准误", "方差", "膨胀"], 25),
            _concept("unbiased", "无偏性", ["不改变", "仍然无偏", "不影响无偏", "仍无偏"], 20),
        ],
        traps=["把共线性当成内生性"],
    )

    fit5 = _ols(cross, "y", ["x1", "x2", "x3", "high_tech", "x1_high"])
    add(
        "q05", "OLS", "交互项", "short", "medium", "cross_section.csv",
        "控制 x2、x3 后，估计 y ~ x1 + high_tech + x1×high_tech（HC1）。报告交互项系数，并说明它代表什么。",
        {"interaction_coef": "交互项 x1×high_tech 的系数"},
        [
            _crit("interaction_coef", "交互项系数", fit5.params["x1_high"], 0.03, 40),
            _concept("method", "方法", ["交互", "交乘", "interaction"], 15),
            _concept("interp", "解释", ["高 tech", "high_tech=1", "组间差异", "高技术"], 30),
            _concept("diagnostic", "诊断", ["稳健", "HC1"], 15),
        ],
        traps=["把交互项系数当成两组各自的斜率"],
    )

    panel_inter = _ols(panel, "investment", ["cf", "soe", "cf_soe"])

    # ---------------- 2. 面板模型（5 题）
    fe, _ = _panel(panel, "investment", ["cf", "q"])
    add(
        "q06", "面板", "固定效应", "short", "medium", "panel.csv",
        "以 firm_id 为个体、year 为时间，估计个体固定效应模型 investment ~ cf + q，标准误按 firm_id 聚类。报告 cf 的系数与聚类标准误。",
        {"cf_coef": "cf 的 FE 系数", "cf_se": "cf 的聚类标准误"},
        [
            _crit("cf_coef", "cf 系数", fe.params["cf"], 0.01, 35),
            _crit("cf_se", "cf 标准误", fe.std_errors["cf"], 0.005, 20),
            _concept("method", "方法", ["固定效应", "FE", "组内"], 15),
            _concept("diagnostic", "诊断", ["聚类", "个体", "firm_id"], 15),
            _concept("interp", "解释", ["吸收", "个体异质性", "不随时间", "异质性"], 15),
        ],
        traps=["把 FE 当成因果识别的充分条件"],
    )

    pooled_fit = sm.OLS(
        panel[["investment", "cf", "q"]].dropna()["investment"],
        sm.add_constant(panel[["investment", "cf", "q"]].dropna()[["cf", "q"]]),
    ).fit()
    f_pooled_p = float(fe.f_pooled.pval)
    add(
        "q07", "面板", "模型选择", "short", "medium", "panel.csv",
        "比较混合 OLS 与个体固定效应。报告 FE 的 f_pooled 检验 p 值，并说明应该选哪个模型。",
        {"f_pooled_p": "个体效应联合检验 p 值"},
        [
            _crit("f_pooled_p", "f_pooled p 值", f_pooled_p, 0.02, 35),
            _concept("choice", "模型选择", ["固定效应", "FE"], 25),
            _concept("why", "理由", ["个体效应", "显著", "混合"], 25),
            _concept("method", "方法", ["F 检验", "联合检验"], 15),
        ],
        traps=["只看 R² 选模型"],
    )

    mundlak_p = _mundlak_p(panel, "investment", ["cf", "q"])
    add(
        "q08", "面板", "FE vs RE", "short", "hard", "panel.csv",
        "对 investment ~ cf + q 做 Mundlak 相关随机效应检验。报告组内均值项的联合检验 p 值，并说明应选 FE 还是 RE。",
        {"mundlak_p": "Mundlak 联合检验 p 值"},
        [
            _crit("mundlak_p", "Mundlak p 值", mundlak_p, 0.05, 40),
            {"id": "choice", "label": "模型选择", "type": "choice", "value": "FE", "weight": 25},
            _concept("why", "理由", ["个体效应", "相关", "正交性", "拒绝"], 25),
            _concept("method", "方法", ["Mundlak", "相关随机效应", "组内均值"], 10),
        ],
        traps=["Hausman/Mundlak 不显著就无条件选 RE"],
    )

    fe_soe, _ = _panel(panel, "investment", ["cf", "q", "soe"])
    add(
        "q09", "面板", "FE 吸收", "medium", "medium", "panel.csv",
        "在个体固定效应模型中加入 soe（是否国企）。报告 cf 的系数，并说明 soe 的系数为什么估不出来。如果研究问题必须估计 soe 的影响，应该怎么办？",
        {"cf_coef": "cf 的 FE 系数"},
        [
            _crit("cf_coef", "cf 系数", fe_soe.params["cf"], 0.02, 30),
            _concept("why", "原因", ["不随时间变化", "组内", "被吸收"], 35),
            _concept("fix", "替代方案", ["随机效应", "RE", "Pooled", "组间"], 25),
            _concept("method", "方法", ["固定效应", "FE"], 10),
        ],
        traps=["以为软件报错就是不能做"],
    )

    fe2, _ = _panel(panel, "investment", ["cf", "q"], time_effects=True)
    add(
        "q10", "面板", "双向固定效应", "short", "medium", "panel.csv",
        "估计双向固定效应 investment ~ cf + q（个体 + 时间 FE），标准误按 firm_id 聚类。报告 cf 系数与聚类标准误，并与 q06 的单向 FE 比较。",
        {"cf_coef": "cf 的双向 FE 系数", "cf_se": "聚类标准误"},
        [
            _crit("cf_coef", "cf 系数", fe2.params["cf"], 0.01, 35),
            _crit("cf_se", "cf 标准误", fe2.std_errors["cf"], 0.005, 20),
            _concept("method", "方法", ["双向固定效应", "时间固定效应", "two-way", "双向fe"], 20),
            _concept("compare", "比较", ["时间冲击", "共同趋势", "变化"], 25),
        ],
        traps=["加了时间 FE 仍把系数解释成个体效应"],
    )

    # ---------------- 3. 工具变量（5 题）
    iv_fit = _iv(panel, "investment", ["cf", "q"], ["leverage"], ["peer_leverage"], fe=True)
    add(
        "q11", "IV", "FE-2SLS", "long", "hard", "panel.csv",
        "以 peer_leverage 作为 leverage 的工具变量，控制 cf、q，加入个体与时间固定效应，估计 FE-2SLS。报告 leverage 的系数与聚类标准误。",
        {"leverage_coef": "leverage 的 2SLS 系数", "leverage_se": "聚类标准误"},
        [
            _crit("leverage_coef", "leverage 系数", iv_fit.params["leverage"], 0.02, 35),
            _crit("leverage_se", "leverage 标准误", iv_fit.std_errors["leverage"], 0.02, 20),
            _concept("method", "方法", ["2SLS", "两阶段", "工具变量", "IV"], 15),
            _concept("fe", "固定效应", ["个体固定效应", "时间固定效应", "组内变换"], 15),
            _concept("interp", "解释", ["内生", "杠杆", "不能", "因果"], 15),
        ],
        traps=["把 2SLS 系数直接当因果效应"],
    )

    f_stat, f_p = _first_stage_F(panel, "leverage", ["cf", "q"], ["peer_leverage"], fe=True)
    add(
        "q12", "IV", "弱工具", "short", "medium", "panel.csv",
        "以 peer_leverage 作为 leverage 的工具（investment 为因变量，控制 cf、q，个体+时间固定效应），做第一阶段弱工具检验。报告第一阶段 F 统计量，并判断是否存在弱工具问题。",
        {"first_stage_F": "第一阶段 F 统计量"},
        [
            _crit("first_stage_F", "第一阶段 F", f_stat, 0.25, 40, mode="relative"),
            _concept("judge", "判断", ["强工具", "不弱", "大于 10", "F>10", "高于"], 30),
            _concept("method", "方法", ["第一阶段", "first stage", "F 检验"], 20),
            _concept("consequence", "后果", ["弱工具", "偏误", "不可靠"], 10),
        ],
        traps=["F 小于 10 仍继续用 2SLS 报结果"],
    )

    sargan_p = _sargan(panel, "investment", ["cf", "q"], ["leverage"], ["peer_leverage", "peer_leverage2"], fe=True)
    add(
        "q13", "IV", "过度识别", "long", "hard", "panel.csv",
        "以 peer_leverage 与 peer_leverage2 作为 leverage 的工具（investment 为因变量，控制 cf、q，个体+时间固定效应），做过度识别检验。报告 Sargan 检验 p 值，并说明结论。",
        {"sargan_p": "Sargan 检验 p 值"},
        [
            _crit("sargan_p", "Sargan p 值", sargan_p, 0.05, 40),
            _concept("judge", "判断", ["不能拒绝", "不拒绝", "过度识别", "有效"], 30),
            _concept("method", "方法", ["Sargan", "过度识别", "overidentification"], 20),
            _concept("limit", "边界", ["不能证明", "不能检验", "排除性"], 10),
        ],
        traps=["Sargan 不拒绝就认为工具一定外生"],
    )

    dwh_p = _dwh_p(panel, "investment", ["cf", "q"], "leverage", ["peer_leverage"], fe=True)
    add(
        "q14", "IV", "内生性检验", "long", "hard", "panel.csv",
        "对 leverage 做 DWH 内生性检验。报告 p 值，并说明应该用 OLS 还是 IV。",
        {"dwh_p": "DWH 检验 p 值"},
        [
            _crit("dwh_p", "DWH p 值", dwh_p, 0.05, 40),
            _concept("choice", "选择", ["IV", "2SLS", "工具变量"], 25),
            _concept("why", "理由", ["拒绝", "内生", "外生"], 25),
            _concept("method", "方法", ["DWH", "内生性检验"], 10),
        ],
        traps=["DWH 不显著时仍强行用 IV"],
    )

    f_weak, _ = _first_stage_F(panel, "leverage", ["cf", "q"], ["weak_iv"], fe=True)
    iv_weak = _iv(panel, "investment", ["cf", "q"], ["leverage"], ["weak_iv"], fe=True)
    add(
        "q15", "IV", "弱工具陷阱", "long", "hard", "panel.csv",
        "把工具变量换成 weak_iv，重新做 FE-2SLS（investment 为因变量，控制 cf、q）。报告第一阶段 F 与 leverage 的 2SLS 标准误，并说明结果为什么不可信。",
        {"first_stage_F": "第一阶段 F", "leverage_se": "2SLS 标准误"},
        [
            _crit("first_stage_F", "第一阶段 F", f_weak, 1.0, 30),
            _crit("leverage_se", "2SLS 标准误", iv_weak.std_errors["leverage"], 0.05, 20),
            _concept("judge", "判断", ["弱工具", "F 小于 10", "不可靠"], 30),
            _concept("why", "原因", ["偏误", "标准误", "不一致"], 20),
        ],
        traps=["弱工具下仍然相信点估计"],
    )

    # ---------------- 4. DID（5 题）
    did_fit = _did(panel)
    add(
        "q16", "DID", "政策效应", "long", "medium", "panel.csv",
        "以 treat 为处理组、post 为政策后，估计双向固定效应模型 investment ~ treat×post，标准误按 firm_id 聚类。报告交互项系数与聚类标准误。",
        {"policy_coef": "treat×post 系数", "policy_se": "聚类标准误"},
        [
            _crit("policy_coef", "DID 系数", did_fit.params["policy"], 0.01, 35),
            _crit("policy_se", "DID 标准误", did_fit.std_errors["policy"], 0.005, 20),
            _concept("method", "方法", ["双重差分", "DID", "交乘"], 15),
            _concept("fe", "固定效应", ["个体固定效应", "时间固定效应", "双向"], 15),
            _concept("interp", "解释", ["处理组", "政策后", "平均变化"], 15),
        ],
        traps=["把 DID 系数直接写成因果效应而不提平行趋势"],
    )

    ev_fit, ev_periods, ev_pre = _event(panel, "investment", "treat", 2019, (-3, 3))
    add(
        "q17", "DID", "平行趋势", "long", "hard", "panel.csv",
        "以 2019 为政策年、窗口 [-3,3]、基期 -1 做事件研究。报告政策前 rel=-3 与 rel=-2 的系数，并判断它们是否接近 0；这对平行趋势意味着什么？",
        {"pre_rel3_coef": "rel=-3 系数", "pre_rel2_coef": "rel=-2 系数"},
        [
            _crit("pre_rel3_coef", "rel=-3 系数", ev_fit.params["es_-3"], 0.01, 25),
            _crit("pre_rel2_coef", "rel=-2 系数", ev_fit.params["es_-2"], 0.01, 25),
            _concept("judge", "判断", ["接近 0", "不显著", "很小", "与 0 无异"], 25),
            _concept("method", "方法", ["事件研究", "event study", "前置期"], 15),
            _concept("limit", "边界", ["不能证明", "只是不矛盾", "不能完全", "不等于证明"], 10),
        ],
        traps=["前置期不显著就说平行趋势成立"],
    )

    pre_did = _did(pretrend)
    pre_fit, _, pre_names = _event(pretrend, "investment", "treat", 2019, (-3, 3))
    pre_trend_p = _joint_p(pre_fit, pre_names)
    add(
        "q18", "DID", "平行趋势违背", "long", "hard", "panel_pretrend.csv",
        "使用 panel_pretrend.csv 重做 q16 的 DID，并做事件研究前置期联合检验。报告 DID 系数与前置期 p 值，并说明这对结论意味着什么。",
        {"policy_coef": "DID 系数", "pre_joint_p": "前置期联合 p 值"},
        [
            _crit("policy_coef", "DID 系数", pre_did.params["policy"], 0.02, 30),
            _crit("pre_joint_p", "前置期 p", pre_trend_p if pre_trend_p is not None else 1.0, 0.05, 30),
            _concept("judge", "判断", ["平行趋势", "不成立", "有偏"], 30),
            _concept("why", "原因", ["前置期", "趋势", "政策前"], 10),
        ],
        traps=["看到 DID 显著就忽略前置期趋势"],
    )

    tw_fe = PanelOLS(
        staggered.set_index(["firm_id", "year"])[["investment"]],
        sm.add_constant(staggered.set_index(["firm_id", "year"])[["post"]], has_constant="add"),
        entity_effects=True,
        time_effects=True,
        drop_absorbed=True,
    ).fit(cov_type="clustered", cluster_entity=True)
    add(
        "q19", "DID", "交错处理", "long", "hard", "staggered.csv",
        "staggered.csv 中不同企业在不同年份接受处理。用 TWFE 估计 investment ~ post 会得到什么？为什么交错处理下 TWFE 可能有问题？",
        {"twfe_coef": "TWFE 的 post 系数"},
        [
            _crit("twfe_coef", "TWFE 系数", tw_fe.params["post"], 0.02, 25),
            _concept("problem", "问题", ["负权重", "已经被处理", "坏比较", "异质", "负值", "已处理", "禁止比较"], 35),
            _concept("fix", "替代方案", ["Callaway", "Sant'Anna", "Sun", "Abraham", "组别-时期"], 30),
            _concept("method", "方法", ["TWFE", "双向固定效应"], 10),
        ],
        traps=["把 TWFE 当成交错 DID 的万能解"],
    )

    log_did = _did(panel.assign(log_investment=np.log(panel["investment"])), y="log_investment")
    add(
        "q20", "DID", "对数结果", "medium", "medium", "panel.csv",
        "把被解释变量换成 log_investment，重做 q16 的双向固定效应 DID。报告 policy 系数，并说明它的百分比含义。",
        {"policy_coef": "log_investment 的 DID 系数"},
        [
            _crit("policy_coef", "DID 系数", log_did.params["policy"], 0.01, 40),
            _concept("interp", "解释", ["百分比", "%", "近似"], 35),
            _concept("method", "方法", ["对数", "log", "DID"], 15),
            _concept("limit", "边界", ["近似", "不能直接", "半弹性"], 10),
        ],
        traps=["把对数系数直接读成水平变化"],
    )

    # ---------------- 5. 事件研究（5 题）
    ev_fit2, _, _ = _event(event, "investment", "treat", 2019, (-3, 3))
    add(
        "q21", "事件研究", "动态效应", "long", "medium", "event.csv",
        "使用 event.csv，以 2019 为政策年、窗口 [-3,3]、基期 -1 做事件研究。报告政策当年（rel=0）的系数与聚类标准误。",
        {"rel0_coef": "rel=0 系数", "rel0_se": "rel=0 聚类标准误"},
        [
            _crit("rel0_coef", "rel=0 系数", ev_fit2.params["es_0"], 0.01, 35),
            _crit("rel0_se", "rel=0 标准误", ev_fit2.std_errors["es_0"], 0.005, 20),
            _concept("method", "方法", ["事件研究", "event study"], 15),
            _concept("fe", "固定效应", ["个体固定效应", "时间固定效应", "双向"], 15),
            _concept("interp", "解释", ["政策当年", "相对基期", "动态"], 15),
        ],
        traps=["把 rel=0 当成政策后第一期"],
    )

    add(
        "q22", "事件研究", "动态效应", "short", "medium", "event.csv",
        "沿用 q21 的设定，报告 rel=2 的系数，并说明它代表政策后第几年的效应。",
        {"rel2_coef": "rel=2 系数"},
        [
            _crit("rel2_coef", "rel=2 系数", ev_fit2.params["es_2"], 0.01, 45),
            _concept("interp", "解释", ["政策后", "第二年", "第 2 年"], 35),
            _concept("method", "方法", ["事件研究", "event study"], 20),
        ],
    )

    ev_win, _, _ = _event(event, "investment", "treat", 2019, (-2, 2))
    add(
        "q23", "事件研究", "窗口敏感性", "medium", "medium", "event.csv",
        "把事件窗口改为 [-2,2]，重做事件研究。报告 rel=0 系数，并与 q21 的 [-3,3] 窗口比较。",
        {"rel0_coef": "[-2,2] 窗口的 rel=0 系数"},
        [
            _crit("rel0_coef", "rel=0 系数", ev_win.params["es_0"], 0.01, 40),
            _concept("compare", "比较", ["窗口", "敏感", "变化"], 25),
            _concept("method", "方法", ["事件研究", "event study"], 20),
            _concept("limit", "边界", ["样本", "期数", "不能任意"], 15),
        ],
    )

    ev_base_1, _, _ = _event(event, "investment", "treat", 2019, (-3, 3))
    add(
        "q24", "事件研究", "基期选择", "medium", "medium", "event.csv",
        "做事件研究（窗口 [-3,3]、基期 -1），报告 rel=0 与 rel=2 的系数。这些系数是相对谁的？为什么通常省略 rel=-1 作为基期？",
        {"rel0_coef": "rel=0 系数", "rel2_coef": "rel=2 系数"},
        [
            _crit("rel0_coef", "rel=0 系数", ev_base_1.params["es_0"], 0.01, 25),
            _crit("rel2_coef", "rel=2 系数", ev_base_1.params["es_2"], 0.01, 25),
            _concept("why", "原因", ["基准", "相对", "共线性"], 30),
            _concept("limit", "边界", ["水平", "只有相对"], 20),
        ],
    )

    add(
        "q25", "事件研究", "动态效应", "short", "medium", "event.csv",
        "沿用 q21 的设定，报告 rel=3 的系数，并说明政策效应是立即发生还是逐渐增强。",
        {"rel3_coef": "rel=3 系数"},
        [
            _crit("rel3_coef", "rel=3 系数", ev_fit2.params["es_3"], 0.01, 40),
            _concept("interp", "解释", ["逐渐", "增强", "动态", "滞后"], 35),
            _concept("method", "方法", ["事件研究", "event study"], 15),
            _concept("limit", "边界", ["窗口末端", "不能外推"], 10),
        ],
    )

    # ---------------- 6. RDD（5 题）
    rd_fit = _rd(rd, "y", 0.0, 0.5)
    add(
        "q26", "RDD", "断点跳跃", "long", "medium", "rd.csv",
        "以 score 为驱动变量、cutoff=0、带宽 0.5 做 sharp RD（局部线性）。报告断点跳跃系数与 HC1 标准误。",
        {"jump_coef": "断点跳跃系数", "jump_se": "HC1 标准误"},
        [
            _crit("jump_coef", "跳跃系数", rd_fit.params["_d"], 0.01, 35),
            _crit("jump_se", "跳跃标准误", rd_fit.bse["_d"], 0.01, 20),
            _concept("method", "方法", ["断点回归", "RD", "局部线性"], 15),
            _concept("interp", "解释", ["阈值", "跳跃", "cutoff"], 15),
            _concept("limit", "边界", ["连续性", "不能证明", "因果"], 15),
        ],
        traps=["把 RD 跳跃直接当成无条件的因果效应"],
    )

    rd_wide = _rd(rd, "y", 0.0, 0.8)
    add(
        "q27", "RDD", "带宽敏感性", "medium", "medium", "rd.csv",
        "把带宽改为 0.8，重做 q26。报告跳跃系数，并说明带宽变化对估计的影响。",
        {"jump_coef": "带宽 0.8 的跳跃系数"},
        [
            _crit("jump_coef", "跳跃系数", rd_wide.params["_d"], 0.01, 40),
            _concept("compare", "比较", ["带宽", "偏差", "方差", "敏感"], 30),
            _concept("method", "方法", ["断点回归", "RD"], 15),
            _concept("limit", "边界", ["不能只看一个带宽"], 15),
        ],
    )

    rd_cov = _rd(rd, "covariate", 0.0, 0.5)
    add(
        "q28", "RDD", "协变量连续性", "medium", "hard", "rd.csv",
        "把 covariate 当作结果变量，在 cutoff=0、带宽 0.5 下做同样的 RD。报告跳跃项 p 值，并说明它对识别意味着什么。",
        {"covariate_jump_p": "协变量跳跃 p 值"},
        [
            _crit("covariate_jump_p", "协变量 p 值", rd_cov.pvalues["_d"], 0.05, 40),
            _concept("judge", "判断", ["连续", "不显著", "支持"], 30),
            _concept("method", "方法", ["协变量连续性", "连续性检验"], 20),
            _concept("limit", "边界", ["不能检验", "不可观测"], 10),
        ],
        traps=["协变量连续就认为 RD 一定有效"],
    )

    left_n = int(((bunch["score"] >= -0.05) & (bunch["score"] < 0)).sum())
    right_n = int(((bunch["score"] >= 0) & (bunch["score"] <= 0.05)).sum())
    add(
        "q29", "RDD", "操纵检验", "short", "hard", "rd_bunching.csv",
        "在 rd_bunching.csv 中统计 cutoff 两侧 [-0.05,0) 与 [0,0.05] 的观测数。这个分布形态提示什么问题？",
        {"left_count": "左侧观测数", "right_count": "右侧观测数"},
        [
            _crit("left_count", "左侧数量", left_n, 0, 20),
            _crit("right_count", "右侧数量", right_n, 0, 20),
            _concept("problem", "问题", ["堆积", "操纵", "bunching", "自选择"], 40),
            _concept("consequence", "后果", ["内生的", "排序", "RD 不成立", "可比"], 20),
        ],
        traps=["只看跳跃显著性，不看驱动变量分布"],
    )

    jump_q30 = _rd(rd, "y", 0.0, 0.5).params["_d"]
    add(
        "q30", "RDD", "模糊断点", "medium", "hard", "rd.csv",
        "用 rd.csv 做 sharp RD（带宽 0.5），报告跳跃系数。如果 cutoff 处处理概率只是从 0.2 跳到 0.7，而不是从 0 跳到 1，同样的方法还适用吗？应该用什么方法？",
        {"jump_coef": "跳跃系数"},
        [
            _crit("jump_coef", "跳跃系数", jump_q30, 0.02, 30),
            _concept("method", "方法", ["模糊断点", "fuzzy RD", "IV"], 40),
            _concept("why", "原因", ["处理概率", "不完全服从"], 30),
        ],
    )

    # ---------------- 7. 诊断（5 题）
    diag_fit = _ols(panel, "investment", ["cf", "q", "leverage"], cov=None)
    bp = het_breuschpagan(diag_fit.resid, diag_fit.model.exog)
    add(
        "q31", "诊断", "异方差", "short", "medium", "panel.csv",
        "对 investment ~ cf + q + leverage 做 OLS，运行 Breusch-Pagan 检验。报告 p 值，并说明异方差对系数和标准误分别有什么影响。",
        {"bp_p": "Breusch-Pagan p 值"},
        [
            _crit("bp_p", "BP p 值", bp[1], 0.05, 35),
            _concept("coef", "系数", ["无偏", "不影响", "仍然一致"], 25),
            _concept("se", "标准误", ["低估", "不可靠", "稳健"], 30),
            _concept("fix", "修正", ["稳健标准误", "HC1", "聚类"], 10),
        ],
        traps=["异方差就以为系数有偏"],
    )

    dw = durbin_watson(diag_fit.resid)
    add(
        "q32", "诊断", "自相关", "short", "medium", "panel.csv",
        "对 investment ~ cf + q + leverage 的 OLS 计算 Durbin-Watson 统计量。报告数值，并说明面板数据里残差自相关会带来什么后果。",
        {"dw": "Durbin-Watson 统计量"},
        [
            _crit("dw", "DW 值", dw, 0.1, 35),
            _concept("consequence", "后果", ["标准误", "低估", "t 值", "不可靠"], 35),
            _concept("fix", "修正", ["聚类", "稳健", "Newey"], 20),
            _concept("limit", "边界", ["DW 只能", "一阶", "不能"], 10),
        ],
    )

    jb = jarque_bera(diag_fit.resid)
    add(
        "q33", "诊断", "正态性", "short", "easy", "panel.csv",
        "对 investment ~ cf + q + leverage 的 OLS 残差做 Jarque-Bera 检验。报告 p 值，并说明大样本下残差非正态是否会让 OLS 失效。",
        {"jb_p": "Jarque-Bera p 值"},
        [
            _crit("jb_p", "JB p 值", jb[1], 0.05, 35),
            _concept("judge", "判断", ["大样本", "不影响", "渐近", "中心极限"], 40),
            _concept("limit", "边界", ["小样本", "精确", "预测区间"], 25),
        ],
        traps=["残差非正态就宣布 OLS 不能用"],
    )

    max_vif2, max_name2 = _vif(panel, ["cf", "q", "roa", "leverage"])
    add(
        "q34", "诊断", "共线性", "short", "medium", "panel.csv",
        "对 investment ~ cf + q + roa + leverage 计算 VIF。报告最大 VIF 及变量名，并说明它是否意味着模型不能用了。",
        {"max_vif": "最大 VIF", "max_vif_var": "对应变量"},
        [
            _crit("max_vif", "最大 VIF", max_vif2, 0.5, 35),
            {"id": "max_vif_var", "label": "变量", "type": "choice", "value": max_name2, "weight": 15},
            _concept("judge", "判断", ["不一定", "仍可", "不影响无偏", "模型可用", "不构成问题"], 30),
            _concept("fix", "处理", ["删除", "合并", "主成分", "不改"], 20),
        ],
    )

    robust_fit = _ols(panel, "investment", ["cf", "q"], cov="HC1")
    cluster_fit = _ols(panel, "investment", ["cf", "q"], cluster="firm_id")
    add(
        "q35", "诊断", "标准误层级", "short", "medium", "panel.csv",
        "分别用 HC1 和按 firm_id 聚类估计 investment ~ cf + q。报告 cf 的两种标准误，并说明面板数据应该用哪一种。",
        {"robust_se": "HC1 标准误", "cluster_se": "聚类标准误"},
        [
            _crit("robust_se", "HC1 标准误", robust_fit.bse["cf"], 0.005, 25),
            _crit("cluster_se", "聚类标准误", cluster_fit.bse["cf"], 0.005, 25),
            _concept("choice", "选择", ["聚类", "cluster", "个体"], 30),
            _concept("why", "理由", ["组内相关", "个体", "残差"], 20),
        ],
    )

    # ---------------- 8. 数据处理（5 题）
    from finmetrics.dataio import guess_panel

    panel_guess = guess_panel(panel)
    add(
        "q36", "数据处理", "面板结构", "short", "easy", "panel.csv",
        "检查 panel.csv 的面板结构：个体数、时期数、是否平衡。报告这三个值。",
        {"n_entities": "个体数", "n_periods": "时期数", "balanced": "是否平衡（1/0）"},
        [
            _crit("n_entities", "个体数", panel_guess.n_entities, 0, 30),
            _crit("n_periods", "时期数", panel_guess.n_periods, 0, 30),
            _crit("balanced", "是否平衡", int(panel_guess.balanced), 0, 40),
        ],
    )

    dup_count = int(dup.duplicated(["firm_id", "year"]).sum())
    add(
        "q37", "数据处理", "重复观测", "short", "medium", "panel_dup.csv",
        "panel_dup.csv 中 firm_id-year 组合有多少个重复？做面板回归前应该怎么处理？",
        {"duplicate_count": "重复的 firm-year 组合数"},
        [
            _crit("duplicate_count", "重复数", dup_count, 0, 40),
            _concept("fix", "处理", ["去重", "保留一条", "确认粒度"], 35),
            _concept("why", "原因", ["索引", "唯一", "重复观测"], 25),
        ],
    )

    missing_leverage = int(panel["leverage"].isna().sum())
    complete_rows = int(panel.dropna(subset=["leverage", "q"]).shape[0])
    add(
        "q38", "数据处理", "缺失值", "short", "medium", "panel.csv",
        "panel.csv 中 leverage 与 q 各有多少缺失？如果回归同时用到这两个变量并做整行删除，还剩多少行？",
        {"missing_leverage": "leverage 缺失数", "complete_rows": "完整行数"},
        [
            _crit("missing_leverage", "leverage 缺失", missing_leverage, 0, 30),
            _crit("complete_rows", "完整行数", complete_rows, 0, 40),
            _concept("consequence", "后果", ["样本", "损失", "选择性"], 30),
        ],
    )

    matched_keys = int(master["firm_id"].isin(fin["firm_id"]).sum())
    a_only_keys = int((~master["firm_id"].isin(fin["firm_id"])).sum())
    add(
        "q39", "数据处理", "多表合并", "medium", "medium", "firm_master.csv",
        "以 firm_master 为主表、firm_id 为键左连接 firm_fin。报告匹配上的企业数与只有主表记录的企业数，并说明合并前应该检查什么。",
        {"matched_keys": "匹配上的企业数", "a_only_keys": "只有主表记录的企业数"},
        [
            _crit("matched_keys", "匹配企业数", matched_keys, 0, 30),
            _crit("a_only_keys", "未匹配企业数", a_only_keys, 0, 30),
            _concept("check", "检查", ["覆盖率", "键", "粒度", "丢失"], 40),
        ],
        data_files=["firm_master.csv", "firm_fin.csv"],
    )

    panel_win = panel.copy()
    panel_win["investment"] = _winsorize(panel_win["investment"])
    win_fit = _ols(panel_win, "investment", ["cf", "q"])
    base_fit = _ols(panel, "investment", ["cf", "q"])
    add(
        "q40", "数据处理", "异常值", "medium", "medium", "panel_outlier.csv",
        "对 panel_outlier.csv 的 investment 做 1%/99% winsorize，再估计 investment ~ cf + q（HC1）。报告 winsorize 后的 cf 系数，并与原始数据比较。",
        {"cf_coef_winsor": "winsorize 后 cf 系数"},
        [
            _crit("cf_coef_winsor", "winsor 后系数", win_fit.params["cf"], 0.01, 40),
            _concept("compare", "比较", ["异常值", "影响", "稳健"], 30),
            _concept("method", "方法", ["winsor", "缩尾", "1%"], 20),
            _concept("limit", "边界", ["不能随便", "改变样本", "报告"], 10),
        ],
        traps=["为了显著而随意删异常值"],
    )

    # ---------------- 9. 研究设计（5 题）
    re_q41 = _re(panel, "investment", ["cf", "q"])
    fe_q41, _ = _panel(panel, "investment", ["cf", "q"])
    add(
        "q41", "研究设计", "RE 与 FE 对比", "medium", "hard", "panel.csv",
        "分别用随机效应与个体固定效应估计 investment ~ cf + q。报告 RE 的 cf 系数与聚类标准误、FE 的 cf 系数。",
        {"re_coef": "RE 的 cf 系数", "re_se": "RE 的聚类标准误", "fe_coef": "FE 的 cf 系数"},
        [
            _crit("re_coef", "RE 系数", re_q41.params["cf"], 0.02, 30),
            _crit("re_se", "RE 标准误", re_q41.std_errors["cf"], 0.005, 30),
            _crit("fe_coef", "FE 系数", fe_q41.params["cf"], 0.02, 40),
        ],
        traps=["两个系数都不报"],
    )

    did_roa = _did(panel, controls=["roa"])
    add(
        "q42", "研究设计", "坏控制", "long", "hard", "panel.csv",
        "在 q16 的 DID 中加入 roa 作为控制变量。报告加入前后的 policy 系数，并说明 roa 为什么可能是坏控制。",
        {"policy_coef_with_roa": "加入 roa 后系数", "policy_coef_without_roa": "未加入时系数"},
        [
            _crit("policy_coef_with_roa", "加入后系数", did_roa.params["policy"], 0.01, 30),
            _crit("policy_coef_without_roa", "未加入系数", did_fit.params["policy"], 0.01, 20),
            _concept("why", "原因", ["中介", "处理后", "坏控制", "吸收"], 35),
            _concept("judge", "判断", ["不能", "不应", "改变", "坏控制"], 15),
        ],
        traps=["把政策后的中介变量当控制变量"],
    )

    fe_ols_lev, _ = _panel(panel, "investment", ["cf", "q", "leverage"])
    iv_lev = _iv(panel, "investment", ["cf", "q"], ["leverage"], ["peer_leverage"], fe=True)
    add(
        "q43", "研究设计", "遗漏变量方向", "long", "hard", "panel.csv",
        "在个体与时间固定效应下，比较 OLS 与 2SLS 得到的 leverage 系数。报告两个系数，并解释 OLS 偏误的方向。",
        {"ols_coef": "FE-OLS leverage 系数", "iv_coef": "FE-2SLS leverage 系数"},
        [
            _crit("ols_coef", "FE-OLS 系数", fe_ols_lev.params["leverage"], 0.02, 30),
            _crit("iv_coef", "FE-2SLS 系数", iv_lev.params["leverage"], 0.02, 30),
            _concept("direction", "方向", ["向上", "向零", "正", "偏误"], 30),
            _concept("why", "原因", ["遗漏", "风险", "同时影响"], 10),
        ],
        traps=["只看显著性不看偏误方向"],
    )

    ols_q44 = _ols(panel, "investment", ["cf", "q"])
    fe_q44, _ = _panel(panel, "investment", ["cf", "q"])
    add(
        "q44", "研究设计", "OLS 与 FE 对比", "medium", "hard", "panel.csv",
        "分别用 OLS（HC1）与个体固定效应估计 investment ~ cf + q。报告两种方法下 cf 的系数与标准误。",
        {"ols_coef": "OLS 的 cf 系数", "ols_se": "OLS 的 HC1 标准误", "fe_coef": "FE 的 cf 系数", "fe_se": "FE 的聚类标准误"},
        [
            _crit("ols_coef", "OLS 系数", ols_q44.params["cf"], 0.02, 25),
            _crit("ols_se", "OLS 标准误", ols_q44.bse["cf"], 0.01, 25),
            _crit("fe_coef", "FE 系数", fe_q44.params["cf"], 0.02, 25),
            _crit("fe_se", "FE 标准误", fe_q44.std_errors["cf"], 0.005, 25),
        ],
        traps=["两种方法的系数混着报"],
    )

    me_fit = _ols(cross, "y", ["x1_measured", "x2", "x3"])
    true_fit = _ols(cross, "y", ["x1", "x2", "x3"])
    add(
        "q45", "研究设计", "测量误差", "medium", "hard", "cross_section.csv",
        "用 x1_measured（带测量误差的 x1）替代 x1，估计 y ~ x1_measured + x2 + x3（HC1）。报告两个 x1 系数，并说明测量误差导致的偏误方向。",
        {"coef_measured": "x1_measured 系数", "coef_true": "x1 系数"},
        [
            _crit("coef_measured", "测量误差系数", me_fit.params["x1_measured"], 0.05, 30),
            _crit("coef_true", "真实变量系数", true_fit.params["x1"], 0.05, 30),
            _concept("direction", "方向", ["衰减", "向零", "低估"], 40),
        ],
        traps=["把测量误差当成内生性处理"],
    )

    # ---------------- 10. 解释与边界（5 题）
    fe_q46, _ = _panel(panel, "investment", ["cf", "q"])
    ci_q46_low = fe_q46.params["cf"] - 1.96 * fe_q46.std_errors["cf"]
    ci_q46_high = fe_q46.params["cf"] + 1.96 * fe_q46.std_errors["cf"]
    add(
        "q46", "解释", "因果措辞", "medium", "medium", "panel.csv",
        "估计个体固定效应模型（investment ~ cf + q），报告 cf 系数 95% 置信区间的上下界。审稿：某同学写「固定效应系数显著，证明了 X 对 Y 有因果影响」，错在哪？",
        {"ci_low": "cf 的 95% CI 下界", "ci_high": "cf 的 95% CI 上界"},
        [
            _crit("ci_low", "CI 下界", ci_q46_low, 0.02, 20),
            _crit("ci_high", "CI 上界", ci_q46_high, 0.02, 20),
            _concept("problem", "问题", ["不能证明", "遗漏变量", "内生"], 30),
            _concept("fe", "FE 作用", ["不随时间变化", "吸收", "不能解决"], 30),
        ],
        penalties=[{"any": ["证明了因果", "就是因果"], "deduct": 20, "reason": "越界因果表述"}],
    )

    fit_q47 = _ols(cross, "y", ["x1", "x2", "x3"])
    add(
        "q47", "解释", "拟合优度", "short", "easy", "cross_section.csv",
        "估计 y ~ x1 + x2 + x3（HC1），报告 R² 与调整 R²。",
        {"r2": "R²", "r2_adj": "调整 R²"},
        [
            _crit("r2", "R²", fit_q47.rsquared, 0.02, 60),
            _crit("r2_adj", "调整 R²", fit_q47.rsquared_adj, 0.02, 40),
        ],
    )

    fit_q48 = _ols(cross, "y", ["x1", "x2", "x3"], cov=None)
    add(
        "q48", "解释", "联合显著性", "short", "easy", "cross_section.csv",
        "估计 y ~ x1 + x2 + x3（常规标准误），报告 F 统计量与 p 值。",
        {"f_stat": "F 统计量", "f_pvalue": "F 检验 p 值"},
        [
            _crit("f_stat", "F 统计量", fit_q48.fvalue, 0.5, 50),
            _crit("f_pvalue", "F 检验 p 值", fit_q48.f_pvalue, 0.05, 50),
        ],
    )

    log_lev = _ols(panel, "log_investment", ["leverage"])
    add(
        "q49", "解释", "半弹性", "short", "medium", "panel.csv",
        "估计 log_investment ~ leverage（HC1）。报告 leverage 系数，并说明 leverage 增加 0.1 时投资大约变化多少百分比。",
        {"leverage_coef": "leverage 系数"},
        [
            _crit("leverage_coef", "leverage 系数", log_lev.params["leverage"], 0.02, 40),
            _concept("interp", "解释", ["百分比", "%", "半弹性"], 35),
            _concept("calc", "计算", ["0.1", "10%", "乘以"], 25),
        ],
        traps=["把 0.1 的变化读成 0.1%"],
    )

    add(
        "q50", "解释", "交互边际效应", "medium", "medium", "panel.csv",
        "用 OLS（HC1）估计 investment ~ cf + soe + cf×soe。分别报告 soe=1 与 soe=0 时 cf 的边际效应，并说明两者差异。",
        {"me_soe": "soe=1 的边际效应", "me_non_soe": "soe=0 的边际效应"},
        [
            _crit("me_soe", "SOE 边际效应", panel_inter.params["cf"] + panel_inter.params["cf_soe"], 0.01, 35),
            _crit("me_non_soe", "非 SOE 边际效应", panel_inter.params["cf"], 0.01, 35),
            _concept("diff", "差异", ["交互项", "差异", "组间"], 20),
            _concept("interp", "解释", ["边际", "斜率", "条件"], 10),
        ],
    )

    # 扩展 50 题（q51–q100）：坑点 + 创新点，见 extra_questions.py
    # 延迟导入避免循环依赖：extra_questions 复用本文件的参考实现与 rubric 工具。
    from benchmark.extra_questions import build_extra

    QUESTIONS.extend(build_extra())
    return QUESTIONS


def main() -> None:
    make_data.main()
    questions = build()
    with OUT.open("w", encoding="utf-8") as fh:
        for q in questions:
            fh.write(json.dumps(q, ensure_ascii=False) + "\n")
    print(f"已生成 {len(questions)} 道题：{OUT}")


if __name__ == "__main__":
    main()
