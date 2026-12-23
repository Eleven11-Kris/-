"""诊断：数据层面与模型层面。

诊断结果只描述"发生了什么"，不替用户下结论。
判定语气统一为 info / ok / warn / bad，供教学层决定怎么讲。
"""

from __future__ import annotations

import warnings as _warnings

import numpy as np
import pandas as pd
from scipy import stats

from .schema import DiagnosticItem

try:  # statsmodels 为硬依赖，但保持导入失败时给出清晰信息
    import statsmodels.api as sm
    from statsmodels.stats.diagnostic import het_breuschpagan
    from statsmodels.stats.outliers_influence import variance_inflation_factor
    from statsmodels.stats.stattools import durbin_watson, jarque_bera
except Exception as exc:  # pragma: no cover
    raise ImportError("需要 statsmodels，请先 pip install statsmodels") from exc


def vif_table(X: pd.DataFrame) -> list[DiagnosticItem]:
    """方差膨胀因子。只对 2 个以上解释变量有意义。"""
    if X.shape[1] < 2:
        return []
    Xc = sm.add_constant(X.astype(float), has_constant="add")
    out: list[DiagnosticItem] = []
    for i, col in enumerate(Xc.columns):
        if col == "const":
            continue
        try:
            v = float(variance_inflation_factor(Xc.to_numpy(), i))
        except Exception:
            continue
        if not np.isfinite(v):
            continue
        if v >= 10:
            verdict, msg = "bad", f"{col} 的 VIF={v:.1f}，与其他解释变量高度共线，系数会不稳定。"
        elif v >= 5:
            verdict, msg = "warn", f"{col} 的 VIF={v:.1f}，存在中度共线，需留意系数符号。"
        else:
            verdict, msg = "ok", f"{col} 的 VIF={v:.2f}，共线性可接受。"
        fix = (
            "先判断共线从哪来：交互项/多项式造成的先中心化，不要直接删变量。"
            if v >= 5
            else ""
        )
        out.append(
            DiagnosticItem(
                key=f"vif_{col}", label=f"VIF · {col}", value=round(v, 3), verdict=verdict, message=msg, fix=fix
            )
        )
    return out


def residual_diagnostics(resid: np.ndarray, exog: np.ndarray, n_params: int) -> list[DiagnosticItem]:
    out: list[DiagnosticItem] = []
    resid = np.asarray(resid, dtype=float)
    if resid.size < 8:
        return out

    try:
        lm, lm_p, f_val, f_p = het_breuschpagan(resid, exog)
        verdict = "warn" if lm_p < 0.05 else "ok"
        msg = (
            f"Breusch-Pagan 检验 p={lm_p:.4f}，存在异方差迹象；系数仍无偏，但常规标准误不可靠，建议用稳健标准误。"
            if lm_p < 0.05
            else f"Breusch-Pagan 检验 p={lm_p:.4f}，未检出明显异方差。"
        )
        out.append(
            DiagnosticItem(
                key="heteroskedasticity",
                label="异方差 · Breusch-Pagan",
                statistic=round(float(lm), 4),
                pvalue=round(float(lm_p), 6),
                verdict=verdict,
                message=msg,
                fix="系数不用动，把标准误换成稳健（HC1/HC3）即可。" if verdict == "warn" else "",
            )
        )
    except Exception:
        pass

    try:
        jb, jb_p, skew, kurt = jarque_bera(resid)
        verdict = "warn" if jb_p < 0.05 else "ok"
        msg = (
            f"Jarque-Bera p={jb_p:.4f}，残差偏离正态（偏度 {skew:.2f}，峰度 {kurt:.2f}）；大样本下影响有限，小样本需谨慎。"
            if jb_p < 0.05
            else f"Jarque-Bera p={jb_p:.4f}，残差接近正态。"
        )
        out.append(
            DiagnosticItem(
                key="normality",
                label="残差正态性 · Jarque-Bera",
                statistic=round(float(jb), 4),
                pvalue=round(float(jb_p), 6),
                verdict=verdict,
                message=msg,
                fix="大样本下可忽略；小样本或要做精确推断时，用稳健标准误或自助法。" if verdict == "warn" else "",
            )
        )
    except Exception:
        pass

    try:
        dw = float(durbin_watson(resid))
        if dw < 1.5 or dw > 2.5:
            verdict = "warn"
            msg = f"DW={dw:.2f}，残差存在自相关迹象；面板/时序数据应改用聚类标准误。"
        else:
            verdict = "ok"
            msg = f"DW={dw:.2f}，未检出明显一阶自相关。"
        out.append(
            DiagnosticItem(
                key="autocorr",
                label="自相关 · Durbin-Watson",
                value=round(dw, 4),
                verdict=verdict,
                message=msg,
                fix="改用聚类标准误，按误差相关的最小层级聚类（通常是个体）。" if verdict == "warn" else "",
            )
        )
    except Exception:
        pass

    try:
        cond = float(np.linalg.cond(exog))
        verdict = "bad" if cond > 1e10 else ("warn" if cond > 1e6 else "ok")
        out.append(
            DiagnosticItem(
                key="condition",
                label="条件数",
                value=round(cond, 2),
                verdict=verdict,
                message=f"设计矩阵条件数 {cond:.3g}"
                + ("，接近奇异，模型可能无法稳定估计。" if cond > 1e6 else "，数值稳定。"),
                fix="检查是否有重复列或同一变量的不同单位版本，去掉其中一个。" if cond > 1e6 else "",
            )
        )
    except Exception:
        pass

    return out


def data_checks(df: pd.DataFrame, cols: list[str]) -> list[DiagnosticItem]:
    """建模前的数据检查，只看将要进入模型的那几列。"""
    out: list[DiagnosticItem] = []
    sub = df[cols]
    n = len(sub)
    miss = int(sub.isna().any(axis=1).sum())
    if miss:
        out.append(
            DiagnosticItem(
                key="missing_rows",
                label="缺失导致的样本损失",
                value=float(miss),
                verdict="warn" if miss / max(n, 1) > 0.1 else "info",
                message=f"{miss}/{n} 行（{miss / max(n, 1):.1%}）因变量缺失会被整行剔除。"
                "如果缺失不是随机的，估计结果会有选择性偏差。",
                fix="先看缺失是否与因变量相关；非随机缺失会让估计有偏，而不只是损失效率。",
            )
        )
    for c in cols:
        s = sub[c]
        if pd.api.types.is_numeric_dtype(s) and s.notna().sum() > 3:
            z = (s - s.mean()) / (s.std() or 1)
            n_out = int((z.abs() > 4).sum())
            if n_out:
                out.append(
                    DiagnosticItem(
                        key=f"outlier_{c}",
                        label=f"极端值 · {c}",
                        value=float(n_out),
                        verdict="warn",
                        message=f"{c} 有 {n_out} 个观测超过 4 个标准差，金融数据常见（极端行情），"
                        "不要直接删除，先判断是不是数据错误。",
                        fix="确认不是录入错误就保留，并在稳健性里做缩尾对照。",
                    )
                )
    return out


def wald_joint(params, cov, names: list[str]) -> tuple[float, int, float]:
    """联合 Wald 检验：所有指定系数同时为零。"""
    b = np.asarray(params[names], dtype=float)
    V = np.asarray(cov.loc[names, names], dtype=float)
    stat = float(b.T @ np.linalg.pinv(V) @ b)
    df = len(names)
    p = float(1 - stats.chi2.cdf(max(stat, 0.0), df))
    return stat, df, p


def hausman(fe, re_) -> DiagnosticItem:
    """FE vs RE 的 Hausman 检验。

    H0：个体效应与解释变量不相关（RE 一致且更有效）。
    注意 V_fe - V_re 在有限样本下常常非正定，此时统计量可能为负、检验失去意义，
    这里会显式识别这种情况，而不是硬给一个 p 值。
    """
    common = [p for p in fe.params.index if p in re_.params.index and p != "const"]
    if not common:
        return DiagnosticItem(key="hausman", label="Hausman 检验", verdict="info", message="没有可比系数，跳过 Hausman。")
    b_diff = (fe.params[common] - re_.params[common]).to_numpy()
    v_diff = fe.cov.loc[common, common].to_numpy() - re_.cov.loc[common, common].to_numpy()
    eig_min = float(np.linalg.eigvalsh((v_diff + v_diff.T) / 2).min())
    if eig_min < -1e-8:
        return DiagnosticItem(
            key="hausman",
            label="Hausman 检验（FE vs RE）",
            verdict="info",
            message=(
                "V_FE − V_RE 非正定（RE 的方差没有小于 FE），Hausman 统计量会变成负数，此时检验不可用。"
                "这是有限样本下的常见现象，请以 Mundlak 检验为准。"
            ),
            fix="不要引用这次 Hausman 的统计量，改用 Mundlak 的结论。",
        )
    stat = float(b_diff.T @ np.linalg.pinv(v_diff) @ b_diff)
    df = len(common)
    p = float(1 - stats.chi2.cdf(max(stat, 0.0), df))
    if p < 0.05:
        verdict = "warn"
        msg = f"Hausman χ²={stat:.3f}（df={df}，p={p:.4f}），拒绝 RE 的正交性假设，应优先用固定效应。"
    else:
        verdict = "ok"
        msg = f"Hausman χ²={stat:.3f}（df={df}，p={p:.4f}），不能拒绝 RE 假设，RE 更有效。"
    return DiagnosticItem(
        key="hausman",
        label="Hausman 检验（FE vs RE）",
        statistic=round(stat, 4),
        pvalue=round(p, 6),
        verdict=verdict,
        message=msg,
        fix="改用固定效应。" if p < 0.05 else "RE 更有效；核心变量不随时间变化时优先选 RE。",
    )


def suppressed_warnings() -> list[str]:
    with _warnings.catch_warnings(record=True) as caught:
        _warnings.simplefilter("always")
        return [str(w.message) for w in caught]
