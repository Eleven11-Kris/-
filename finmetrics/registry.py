"""计量工具注册中心。

设计要点（对应方案第 7.3 节，但把契约落到实处）：
- 每个模型是一个"工具"，有统一输入（ModelSpec）与统一输出（EstimateResult）；
- 统计逻辑不写进 prompt，语言模型只负责解释结构化结果；
- 每次估计都记录包版本、样本筛选规则、缺失处理方式，保证可复现。
"""

from __future__ import annotations

import platform
import time
import warnings as _w
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd
import statsmodels
import statsmodels.api as sm
from scipy import stats

from .diagnostics import data_checks, hausman, residual_diagnostics, vif_table, wald_joint
from .report import coef_table_markdown, stars
from .schema import Coef, DiagnosticItem, EstimateResult, ModelSpec

try:
    import linearmodels
    from linearmodels.panel import PanelOLS, PooledOLS, RandomEffects
except Exception as exc:  # pragma: no cover
    raise ImportError("需要 linearmodels，请先 pip install linearmodels") from exc


@dataclass(frozen=True)
class ToolInfo:
    key: str
    label: str
    requires_panel: bool
    description: str
    assumptions: list[str] = field(default_factory=list)
    use_when: list[str] = field(default_factory=list)
    watch_out: list[str] = field(default_factory=list)


TOOLS: dict[str, ToolInfo] = {
    "ols": ToolInfo(
        key="ols",
        label="OLS 多元回归",
        requires_panel=False,
        description="普通最小二乘，估计条件均值关系。",
        assumptions=[
            "线性于参数：y = Xβ + ε",
            "误差与解释变量不相关（外生性）",
            "同方差且误差无自相关（否则标准误不可靠，但系数仍无偏）",
            "解释变量无完全共线",
        ],
        use_when=["横截面数据", "解释变量外生、只想描述条件相关", "作为面板模型的基准"],
        watch_out=["时序数据的残差几乎必然自相关，标准误必须聚类", "金融收益率有厚尾，小样本下 t 检验偏乐观"],
    ),
    "panel_pooled": ToolInfo(
        key="panel_pooled",
        label="面板混合回归（Pooled OLS）",
        requires_panel=True,
        description="忽略个体差异，把所有观测混在一起做 OLS。",
        assumptions=["不存在不可观测的个体异质性（否则遗漏变量偏误）"],
        use_when=["作为对照基准", "检验个体效应是否显著之前的起点"],
        watch_out=["几乎总被 FE 检验拒绝，不要把它当作最终结论"],
    ),
    "panel_fe": ToolInfo(
        key="panel_fe",
        label="面板固定效应（FE）",
        requires_panel=True,
        description="通过组内变换吸收不随时间变化的个体特征。",
        assumptions=[
            "个体效应可以与解释变量任意相关（这是 FE 的优势）",
            "严格外生性：E[ε_it | X_i1..X_iT, α_i] = 0",
            "不随时间变化的变量会被吸收，无法估计",
        ],
        use_when=["存在不可观测的个体异质性（公司特征、地区文化）", "想控制那些不随时间变化的混淆因素"],
        watch_out=[
            "FE 解决的是不随时间变化的遗漏变量，不解决随时间变化的内生性",
            "被吸收变量不会出现在结果里，别以为是程序出错",
            "短面板 + 强持续性的被解释变量会有 Nickell 偏误",
        ],
    ),
    "panel_re": ToolInfo(
        key="panel_re",
        label="面板随机效应（RE）",
        requires_panel=True,
        description="把个体效应当作随机成分，用 GLS 估计。",
        assumptions=[
            "个体效应与所有解释变量不相关（强假设，通常需要 Hausman 支持）",
            "个体效应服从给定分布",
        ],
        use_when=["Hausman 检验不能拒绝 RE", "需要估计不随时间变化的变量（如行业、地区）"],
        watch_out=["RE 的 orthogonality 假设一旦不成立，估计有偏且一致性问题严重"],
    ),
}

PANEL_MODELS = {"panel_pooled", "panel_fe", "panel_re"}


class EstimationError(RuntimeError):
    pass


def available_tools() -> list[dict]:
    return [
        {
            "key": t.key,
            "label": t.label,
            "requires_panel": t.requires_panel,
            "description": t.description,
            "assumptions": t.assumptions,
            "use_when": t.use_when,
            "watch_out": t.watch_out,
        }
        for t in TOOLS.values()
    ]


def _require_numeric(frame: pd.DataFrame, cols: list[str]) -> None:
    bad = [c for c in cols if not pd.api.types.is_numeric_dtype(frame[c])]
    if bad:
        raise EstimationError(
            f"这些列不是数值型，不能直接进模型：{bad}。"
            "如果它们是分类变量（行业、评级），需要先做虚拟变量或改用分组分析。"
        )


def _build_frame(df: pd.DataFrame, spec: ModelSpec) -> tuple[pd.DataFrame, dict]:
    used = [spec.y] + list(spec.x)
    for extra in (spec.entity, spec.time, spec.cluster):
        if extra and extra not in used:
            used.append(extra)
    missing = [c for c in used if c not in df.columns]
    if missing:
        raise EstimationError(f"数据集中找不到这些列：{missing}")

    frame = df[used].copy()
    n0 = len(frame)
    if spec.drop_na:
        frame = frame.dropna()
    n1 = len(frame)
    if n1 < 5:
        raise EstimationError(f"可用样本只有 {n1} 条，无法估计。请检查缺失值与变量选择。")

    sample_filter = {
        "原始观测数": n0,
        "进入模型观测数": n1,
        "因缺失剔除": n0 - n1,
        "缺失处理": "整行剔除（listwise）" if spec.drop_na else "不处理",
    }
    return frame, sample_filter


def _coefs(names, params, bse, tvals, pvals, lo, hi) -> list[Coef]:
    out: list[Coef] = []
    for i, name in enumerate(names):
        p = float(pvals[i])
        out.append(
            Coef(
                name=str(name),
                coef=float(params[i]),
                se=float(bse[i]),
                tstat=float(tvals[i]),
                pvalue=p,
                ci_low=float(lo[i]),
                ci_high=float(hi[i]),
                stars=stars(p),
            )
        )
    return out


def _meta(spec: ModelSpec, extra: dict) -> dict:
    return {
        "estimator": spec.model,
        "se": spec.se,
        "cluster": spec.cluster,
        "python": platform.python_version(),
        "statsmodels": statsmodels.__version__,
        "linearmodels": linearmodels.__version__,
        "pandas": pd.__version__,
        "numpy": np.__version__,
        "seed": None,
        "entity_effects": spec.entity_effects if spec.model == "panel_fe" else None,
        "time_effects": spec.time_effects if spec.model == "panel_fe" else None,
        **extra,
    }


def _fit_ols(frame: pd.DataFrame, spec: ModelSpec) -> tuple[object, list[str], list[DiagnosticItem], dict]:
    _require_numeric(frame, [spec.y] + list(spec.x))
    y = frame[spec.y].astype(float)
    X = sm.add_constant(frame[list(spec.x)].astype(float), has_constant="add")

    model = sm.OLS(y, X)
    if spec.se == "cluster":
        if not spec.cluster:
            raise EstimationError("聚类稳健标准误需要指定 cluster 变量（通常是个体或时间）。")
        fit = model.fit(cov_type="cluster", cov_kwds={"groups": frame[spec.cluster].to_numpy()})
    elif spec.se == "robust":
        fit = model.fit(cov_type="HC1")
    else:
        fit = model.fit()

    names = list(X.columns)
    ci = fit.conf_int()
    params = _coefs(
        names,
        fit.params.to_numpy(),
        fit.bse.to_numpy(),
        fit.tvalues.to_numpy(),
        fit.pvalues.to_numpy(),
        ci[0].to_numpy(),
        ci[1].to_numpy(),
    )
    diags = data_checks(frame, [spec.y] + list(spec.x))
    diags += residual_diagnostics(fit.resid.to_numpy(), X.to_numpy(), X.shape[1])
    diags += vif_table(frame[list(spec.x)].astype(float))

    extra = {
        "r2": float(fit.rsquared),
        "r2_adj": float(fit.rsquared_adj),
        "f_stat": float(fit.fvalue) if np.isfinite(fit.fvalue) else None,
        "f_pvalue": float(fit.f_pvalue) if np.isfinite(fit.f_pvalue) else None,
        "df_resid": float(fit.df_resid),
    }
    return params, diags, extra


def _panel_index(frame: pd.DataFrame, spec: ModelSpec) -> pd.DataFrame:
    if not spec.entity or not spec.time:
        raise EstimationError("面板模型必须同时指定个体（entity）与时间（time）列。")
    for c in (spec.entity, spec.time):
        if c not in frame.columns:
            raise EstimationError(f"面板索引列不存在：{c}")
    out = frame.set_index([spec.entity, spec.time]).sort_index()
    if out.index.has_duplicates:
        dup = int(out.index.duplicated().sum())
        raise EstimationError(
            f"个体-时间组合有 {dup} 个重复观测，面板索引必须唯一。"
            "请先确认数据粒度（是否有多条记录对应同一公司同一年）。"
        )
    return out


def _panel_cov(spec: ModelSpec, frame: pd.DataFrame, panel_df: pd.DataFrame) -> tuple[str, dict]:
    if spec.se == "robust":
        return "robust", {}
    if spec.se == "cluster":
        if not spec.cluster:
            return "clustered", {"cluster_entity": True}
        if spec.cluster == spec.entity:
            return "clustered", {"cluster_entity": True}
        if spec.cluster == spec.time:
            return "clustered", {"cluster_time": True}
        return "clustered", {"clusters": panel_df[[spec.cluster]]}
    return "unadjusted", {}


def _fit_panel_raw(panel_df: pd.DataFrame, spec: ModelSpec, model_key: str):
    # 索引列不在列里：绕过预检查直接调用时也要给一句人话，而不是 KeyError。
    for c in (spec.entity, spec.time):
        if c and c in spec.x:
            raise EstimationError(
                f"「{c}」是面板索引列，不能同时作为解释变量；时间趋势请用时间固定效应。"
            )
    y = panel_df[spec.y].astype(float)
    # 关键：linearmodels 不会自动加常数项，必须显式加，否则 Pooled/RE 的系数是错的
    X = sm.add_constant(panel_df[list(spec.x)].astype(float), has_constant="add")
    cov_type, cov_kw = _panel_cov(spec, panel_df.reset_index(), panel_df)
    if model_key == "panel_pooled":
        res = PooledOLS(y, X).fit(cov_type=cov_type, **cov_kw)
    elif model_key == "panel_fe":
        # drop_absorbed=True：不随时间变化的变量会被固定效应吸收，
        # 这是 FE 的正常行为，应自动剔除而不是直接报错。
        res = PanelOLS(
            y,
            X,
            entity_effects=spec.entity_effects,
            time_effects=spec.time_effects,
            drop_absorbed=True,
        ).fit(cov_type=cov_type, **cov_kw)
    elif model_key == "panel_re":
        res = RandomEffects(y, X).fit(cov_type=cov_type, **cov_kw)
    else:  # pragma: no cover
        raise EstimationError(f"未知面板模型 {model_key}")
    return res


def _mundlak_test(panel_df: pd.DataFrame, spec: ModelSpec) -> DiagnosticItem | None:
    """Mundlak / 相关随机效应检验：FE 与 RE 之争的稳健版本。

    做法：在 RE 模型里加入每个解释变量的组内均值，联合检验这些均值项是否为零。
    如果均值项联合显著，说明个体效应与解释变量相关，RE 不成立，应使用 FE。
    相比 Hausman，它不依赖 V_FE - V_RE 的正定性，有限样本下更可靠。
    """
    x_cols = list(spec.x)
    if not x_cols:
        return None
    y = panel_df[spec.y].astype(float)
    X = panel_df[x_cols].astype(float)
    means = X.groupby(level=0).transform("mean")
    varying = [c for c in x_cols if float((X[c] - means[c]).abs().max()) > 1e-10]
    if not varying:
        return DiagnosticItem(
            key="mundlak",
            label="内生性检验（Mundlak）",
            verdict="info",
            message="所有解释变量都不随时间变化，无法区分 FE 与 RE，检验不适用。",
            fix="这类变量只能靠 RE 或组间估计量；用 FE 会把它整体吸收。",
        )
    bar = means[varying].rename(columns={c: f"{c}_bar" for c in varying})
    Z = pd.concat([sm.add_constant(X, has_constant="add"), bar], axis=1)
    res = RandomEffects(y, Z).fit()
    names = [f"{c}_bar" for c in varying]
    stat, df, p = wald_joint(res.params, res.cov, names)
    if p < 0.05:
        verdict = "warn"
        msg = (
            f"χ²={stat:.3f}（df={df}，p={p:.4f}）：组内均值项联合显著，"
            "说明个体效应与解释变量相关，随机效应的正交性假设不成立，应使用固定效应。"
        )
    else:
        verdict = "ok"
        msg = (
            f"χ²={stat:.3f}（df={df}，p={p:.4f}）：不能拒绝正交性，"
            "随机效应可用；若需要估计不随时间变化的变量，RE 是更合适的选择。"
        )
    return DiagnosticItem(
        key="mundlak",
        label="内生性检验（Mundlak 相关随机效应）",
        statistic=round(stat, 4),
        pvalue=round(p, 6),
        verdict=verdict,
        message=msg,
        fix=(
            "保持固定效应；随机效应的正交性假设不成立，不要用 RE 报结果。"
            if p < 0.05
            else "RE 可用；如果需要估计不随时间变化的变量，选 RE 并报告这个检验。"
        ),
    )


def _fit_panel(frame: pd.DataFrame, spec: ModelSpec) -> tuple[list[Coef], list[DiagnosticItem], dict]:
    _require_numeric(frame, [spec.y] + list(spec.x))
    panel_df = _panel_index(frame, spec)
    res = _fit_panel_raw(panel_df, spec, spec.model)

    names = list(res.params.index)
    params_arr = res.params.to_numpy(dtype=float)
    se_arr = res.std_errors.to_numpy(dtype=float)
    t_arr = res.tstats.to_numpy(dtype=float)
    p_arr = res.pvalues.to_numpy(dtype=float)
    z = stats.norm.ppf(0.975)
    params = _coefs(names, params_arr, se_arr, t_arr, p_arr, params_arr - z * se_arr, params_arr + z * se_arr)

    diags = data_checks(frame, [spec.y] + list(spec.x))
    try:
        exog = sm.add_constant(panel_df[list(spec.x)].astype(float), has_constant="add").to_numpy()
        diags += residual_diagnostics(np.asarray(res.resids).ravel(), exog, exog.shape[1])
    except Exception:
        pass
    diags += vif_table(panel_df[list(spec.x)].astype(float))

    extra: dict = {
        "r2": float(getattr(res, "rsquared", np.nan)) if getattr(res, "rsquared", None) is not None else None,
        "r2_within": (
            float(res.rsquared_within)
            if spec.model in {"panel_fe", "panel_re"} and getattr(res, "rsquared_within", None) is not None
            else None
        ),
        "r2_between": (
            float(res.rsquared_between)
            if spec.model in {"panel_fe", "panel_re"} and getattr(res, "rsquared_between", None) is not None
            else None
        ),
        "r2_overall": float(res.rsquared_overall) if getattr(res, "rsquared_overall", None) is not None else None,
        "n_entities": int(panel_df.index.get_level_values(0).nunique()),
        "n_periods": int(panel_df.index.get_level_values(1).nunique()),
    }
    try:
        f = res.f_statistic
        extra["f_stat"] = float(f.stat)
        extra["f_pvalue"] = float(f.pval)
    except Exception:
        pass

    if spec.model == "panel_fe":
        try:
            fp = res.f_pooled
            extra["f_pooled"] = float(fp.stat)
            extra["f_pooled_p"] = float(fp.pval)
            diags.append(
                DiagnosticItem(
                    key="f_pooled",
                    label="个体效应联合检验（F）",
                    statistic=round(float(fp.stat), 4),
                    pvalue=round(float(fp.pval), 6),
                    verdict="ok" if float(fp.pval) < 0.05 else "warn",
                    message=(
                        f"p={float(fp.pval):.4f}，个体效应显著，用 FE 而不是 Pooled OLS 是合理的。"
                        if float(fp.pval) < 0.05
                        else f"p={float(fp.pval):.4f}，个体效应不显著，FE 未必比 Pooled 更合适。"
                    ),
                    fix=(
                        "保持固定效应，并在文中报告这个检验。"
                        if float(fp.pval) < 0.05
                        else "Pooled 也可以；如果要换，说明为什么仍然需要 FE。"
                    ),
                )
            )
        except Exception:
            pass

    # 被吸收的变量提示
    absorbed = [c for c in spec.x if c not in set(names)]
    if absorbed:
        diags.append(
            DiagnosticItem(
                key="absorbed",
                label="被固定效应吸收的变量",
                verdict="warn",
                message=f"{absorbed} 不随时间变化，已被个体固定效应吸收，无法估计其系数。这是 FE 的正常行为，不是报错。",
                fix="从解释变量里去掉它；如果要估计它的系数，改用 Pooled 或 RE，并说明代价。",
            )
        )

    # 内生性检验：Mundlak 为主（有限样本更稳健），Hausman 作参考
    if spec.model in {"panel_fe", "panel_re"} and len(spec.x) > 0:
        try:
            m = _mundlak_test(panel_df, spec)
            if m is not None:
                diags.append(m)
        except Exception:
            pass
        try:
            base = spec.model_copy(update={"se": "nonrobust", "cluster": None})
            fe_res = _fit_panel_raw(panel_df, base.model_copy(update={"model": "panel_fe"}), "panel_fe")
            re_res = _fit_panel_raw(panel_df, base.model_copy(update={"model": "panel_re"}), "panel_re")
            diags.append(hausman(fe_res, re_res))
        except Exception:
            pass

    return params, diags, extra


def estimate(df: pd.DataFrame, spec: ModelSpec) -> EstimateResult:
    """统一入口：任何模型都必须从这里出结果。"""
    t0 = time.perf_counter()
    if spec.model in PANEL_MODELS and not spec.entity:
        raise EstimationError("面板模型需要指定个体列（entity）。")

    frame, sample_filter = _build_frame(df, spec)
    notes: list[str] = []
    with _w.catch_warnings(record=True) as caught:
        _w.simplefilter("always")
        if spec.model == "ols":
            params, diags, extra = _fit_ols(frame, spec)
        else:
            params, diags, extra = _fit_panel(frame, spec)
        notes = [str(x.message) for x in caught if "Warning" in str(type(x.message)) or str(x.message)]

    formula = f"{spec.y} ~ " + " + ".join(spec.x)
    if spec.model == "panel_fe":
        fe_terms = []
        if spec.entity_effects:
            fe_terms.append(f"个体 FE({spec.entity})")
        if spec.time_effects:
            fe_terms.append(f"时间 FE({spec.time})")
        if fe_terms:
            formula += " | " + " + ".join(fe_terms)

    label = TOOLS[spec.model].label
    if spec.model == "panel_fe" and spec.time_effects and spec.entity_effects:
        label = "双向固定效应（个体 + 时间）"
    elif spec.model == "panel_fe" and spec.time_effects and not spec.entity_effects:
        label = "时间固定效应"
    if spec.se == "robust":
        label += "，稳健标准误(HC1)"
    elif spec.se == "cluster":
        label += f"，聚类标准误({spec.cluster or spec.entity})"

    res = EstimateResult(
        model=spec.model,
        estimator_label=spec.label or label,
        formula=formula,
        nobs=int(len(frame)),
        n_entities=extra.get("n_entities"),
        n_periods=extra.get("n_periods"),
        df_resid=extra.get("df_resid"),
        params=params,
        r2=extra.get("r2"),
        r2_adj=extra.get("r2_adj"),
        r2_within=extra.get("r2_within"),
        r2_between=extra.get("r2_between"),
        r2_overall=extra.get("r2_overall"),
        f_stat=extra.get("f_stat"),
        f_pvalue=extra.get("f_pvalue"),
        diagnostics=diags,
        warnings=[n for n in dict.fromkeys(notes) if n][:6],
        sample_filter=sample_filter,
        meta=_meta(spec, {k: v for k, v in extra.items() if k not in {"r2", "r2_adj", "f_stat", "f_pvalue", "df_resid"}}),
    )
    res.meta["duration_ms"] = int((time.perf_counter() - t0) * 1000)
    res.table_markdown = coef_table_markdown(res)
    return res
