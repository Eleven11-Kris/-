"""机制 / 异质性 / 识别三类延伸分析的估计层。

与 registry.estimate() 的分工：
- registry 只管「一个设定 → 一个结果」，不认识「机制」这种概念；
- 这一层负责把一个研究问题翻译成若干个设定，再把结果拼成一句能读懂的话。

三条自我约束（和 tutor 层一致）：
- 只陈述估计出来的事实，不写「这条渠道成立」「证明了因果」；
- 每一步都复用 estimate()，不另写一套估计，否则数字会和基准对不上；
- 派生列（交乘项、分组哑变量）连同表达式一起落盘，保证换台机器能重跑。

术语上刻意区分：
  「与中介机制一致」≠「中介机制成立」；「工具变量估计量」≠「因果效应」。
"""

from __future__ import annotations

import json
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from .registry import EstimationError, estimate
from .report import stars
from .schema import Coef, DiagnosticItem, EstimateResult, ModelSpec, RunRecord

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RUNS_DIR = Path(os.environ.get("FIN_RUNS_DIR", PROJECT_ROOT / "data" / "runs"))

KINDS = ("interaction", "subsample", "mediation", "iv", "did", "event", "rd")


# ---------------- 公共小工具 ----------------


def _core(spec: ModelSpec) -> str:
    """核心解释变量：约定 x 的第一个。论文页与数据页都按这个约定走。"""
    if not spec.x:
        raise EstimationError("还没有解释变量，先设定 x。")
    return spec.x[0]


def _need(df: pd.DataFrame, cols: list[str]) -> None:
    missing = [c for c in cols if c and c not in df.columns]
    if missing:
        raise EstimationError(f"数据里找不到这些列：{missing}")


def _coef(res: EstimateResult, name: str) -> Coef | None:
    return next((c for c in res.params if c.name == name), None)


def _num(x) -> str:
    """数字统一成三位小数；p 值单独走 _p()。"""
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "—"
    return f"{x:.3f}"


def _p(x) -> str:
    """p 值统一成「p=0.032」/「p<0.001」，避免出现 p=<0.001 这种写法。"""
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "p=—"
    return "p<0.001" if x < 0.001 else f"p={x:.3f}"


def _sig(p: float | None, level: float = 0.05) -> bool:
    return p is not None and np.isfinite(p) and p < level


def _is_numeric(series: pd.Series) -> bool:
    return pd.api.types.is_numeric_dtype(series)


# ---------------- 1. 交乘：效应是否随某个变量变化 ----------------


def interaction(df: pd.DataFrame, spec: ModelSpec, by: str) -> dict:
    """在基准模型里加入「核心 x × by」。

    这是异质性与 DiD 的共同底层：交乘项显著，说明 x 的斜率随 by 变化；
    不显著，只能说明**没有检出**差异，不等于「效应一样」。
    """
    core = _core(spec)
    _need(df, [core, by])
    if by == core:
        raise EstimationError("交乘变量不能就是核心解释变量本身。")
    if by in spec.x:
        raise EstimationError(f"{by} 已经在解释变量里，再加交乘项会完全共线。请先从 x 里去掉它。")
    if not _is_numeric(df[by]):
        raise EstimationError(
            f"{by} 不是数值列，不能直接相乘。分类变量请先做 0/1 哑变量，"
            "或者用「分组回归」——它不要求数值型。"
        )

    term = f"{core}_x_{by}"
    work = df.copy()
    work[term] = work[core].astype(float) * work[by].astype(float)
    # 交乘项缺失（by 或 core 缺）的行必须在两个模型里一起去掉，
    # 否则基准和交乘模型的样本不同，系数没法比
    n0 = len(work)
    work = work.loc[work[term].notna()].copy()
    dropped = n0 - len(work)

    base = estimate(work, spec)
    # 交乘必须同时放进 by 的主效应：只放 x*by 会让 by 落进误差项，
    # 交乘项系数因此有偏——这是学生最常犯、也最难自己发现的一处。
    full_spec = spec.model_copy(update={"x": [*spec.x, by, term]})
    full = estimate(work, full_spec)

    inter = _coef(full, term)
    main = _coef(full, core)
    base_main = _coef(base, core)

    facts: list[str] = []
    if inter is None:
        facts.append(f"{term} 被模型丢掉了（可能被固定效应吸收或与其他变量共线），无法判断。")
    else:
        facts.append(
            f"交乘项 {term} 的系数为 {_num(inter.coef)}（{_p(inter.pvalue)}{inter.stars}）。"
        )
        if _sig(inter.pvalue):
            facts.append(
                f"在 5% 水平上，{core} 的斜率随 {by} 变化：{by} 每高一个单位，"
                f"{core} 对 {spec.y} 的斜率变化 {_num(inter.coef)}。"
            )
        else:
            facts.append(
                f"没有检出斜率差异（{_p(inter.pvalue)}）。这只说明这份数据里看不到差异，"
                "不能据此说「两组效应相同」。"
            )
        if main and base_main:
            facts.append(
                f"加入交乘项后 {core} 的主效应从 {_num(base_main.coef)} 变为 {_num(main.coef)}"
                f"（{_p(main.pvalue)}）——主效应现在读作「{by}=0 时的效应」。"
            )

    cautions = [
        "交乘项显著只说明斜率不同，不说明「哪一组更该被重视」——那是研究判断。",
        "模型里同时放了 by 的主效应；如果 by 本身不随时间变化，固定效应会把它吸收，表里只剩交乘项，这是正常的。",
        "连续变量做交乘时，主效应依赖 by 的零点；by 离 0 很远时主效应会失去解释意义，建议先中心化。",
    ]
    if dropped:
        cautions.append(f"有 {dropped} 行因为 {by} 或 {core} 缺失被剔除，基准模型也同步剔除了这些行。")

    return _payload(
        kind="interaction",
        title=f"{core} × {by} 的交乘",
        steps=[
            {"key": "base", "label": "基准模型（不含交乘）", "result": base, "note": ""},
            {"key": "full", "label": f"加入 {term}", "result": full, "note": ""},
        ],
        facts=facts,
        cautions=cautions,
        params={"by": by, "term": term},
        derived={term: f"{core} * {by}"},
        code=_code_interaction(core, by, term, spec),
    )


# ---------------- 2. 分组：同一模型分样本各跑一次 ----------------


def subsample(df: pd.DataFrame, spec: ModelSpec, by: str, cut: str = "median") -> dict:
    """按 by 把样本分成两组（或多组），各跑一次基准模型。

    分组回归和交乘回答的是同一个问题，但学生更容易读懂分组结果；
    代价是分组后样本变小、标准误变大，两组系数不能直接「看谁大」——
    所以这里额外用哑变量交乘做一次差异检验，把「看起来不同」和「统计上不同」分开。
    """
    core = _core(spec)
    _need(df, [core, by])
    if by in spec.x:
        raise EstimationError(f"{by} 已经在解释变量里，分组变量应当是模型外的维度。")

    groups, rule = _split_groups(df, by, cut)
    if len(groups) < 2:
        raise EstimationError(f"{by} 只有一个有效取值，分不出组。")

    steps: list[dict] = []
    rows: list[dict] = []
    for label, mask in groups:
        sub = df.loc[mask]
        if len(sub) < 8:
            steps.append({"key": label, "label": label, "result": None, "note": f"样本仅 {len(sub)} 条，未估计"})
            continue
        try:
            res = estimate(sub, spec)
        except EstimationError as exc:
            steps.append({"key": label, "label": label, "result": None, "note": str(exc)})
            continue
        c = _coef(res, core)
        steps.append({"key": label, "label": label, "result": res, "note": ""})
        rows.append(
            {
                "label": label,
                "n": res.nobs,
                "coef": c.coef if c else None,
                "se": c.se if c else None,
                "p": c.pvalue if c else None,
                "stars": c.stars if c else "",
            }
        )

    # 差异检验：用哑变量交乘，等价于检验两组系数相等（分组回归做不到这一点）
    diff = None
    if len(rows) == 2 and len(groups) == 2:
        hi_mask = groups[1][1]
        dummy = f"_{by}_hi"
        work = df.copy()
        work[dummy] = hi_mask.astype(float)
        term = f"{core}_x_{dummy}"
        work[term] = work[core].astype(float) * work[dummy]
        work = work.loc[work[term].notna() & work[dummy].notna()]
        try:
            test_spec = spec.model_copy(update={"x": [*spec.x, dummy, term]})
            test_res = estimate(work, test_spec)
            t = _coef(test_res, term)
            if t is not None:
                diff = {
                    "coef": t.coef,
                    "se": t.se,
                    "p": t.pvalue,
                    "stars": t.stars,
                    "term": term,
                    "result": test_res,
                }
        except EstimationError:
            diff = None

    facts: list[str] = [f"分组规则：{rule}"]
    for r in rows:
        facts.append(
            f"{r['label']}：N={r['n']}，{core} 的系数 {_num(r['coef'])}"
            f"（标准误 {_num(r['se'])}，{_p(r['p'])}{r['stars']}）。"
        )
    if diff is not None:
        if _sig(diff["p"]):
            facts.append(
                f"两组系数之差为 {_num(diff['coef'])}（{_p(diff['p'])}{diff['stars']}）："
                "在 5% 水平上可以认为两组效应不同。"
            )
        else:
            facts.append(
                f"两组系数之差为 {_num(diff['coef'])}（{_p(diff['p'])}）："
                "统计上分不出差异，两组数值大小不同不足以支持「异质性」的说法。"
            )
    elif len(rows) == 2:
        facts.append("差异检验没跑出来（样本或设定限制），两组系数不能直接比较大小。")

    cautions = [
        "分组后每组样本变少，标准误变大；「一组显著、另一组不显著」不等于「两组不同」，要看上面的差异检验。",
        "按某个变量分组会引入选择问题：分组变量若与结果相关，组间差异可能来自其他因素。",
    ]
    if len(groups) > 2:
        cautions.append("多于两组的比较只做了描述，没有做两两差异检验。")

    return _payload(
        kind="subsample",
        title=f"按 {by} 分组",
        steps=steps,
        facts=facts,
        cautions=cautions,
        params={"by": by, "cut": cut, "rule": rule},
        derived={},
        code=_code_subsample(core, by, spec),
        extra={"groups": rows, "diff": {k: v for k, v in (diff or {}).items() if k != "result"}},
    )


def _split_groups(df: pd.DataFrame, by: str, cut: str) -> tuple[list[tuple[str, pd.Series]], str]:
    s = df[by]
    if _is_numeric(s) and s.nunique() > 2:
        if cut == "tercile":
            q = s.quantile([1 / 3, 2 / 3]).tolist()
            masks = [(f"低（≤{q[0]:.2f}）", s <= q[0]), (f"中", (s > q[0]) & (s <= q[1])), (f"高（>{q[1]:.2f}）", s > q[1])]
            return [(lbl, m.fillna(False)) for lbl, m in masks], f"{by} 按三分位切三组"
        med = float(s.median())
        return (
            [(f"低（≤{med:.2f}）", (s <= med).fillna(False)), (f"高（>{med:.2f}）", (s > med).fillna(False))],
            f"{by} 按中位数 {med:.2f} 切两组",
        )
    counts = s.value_counts()
    counts = counts[counts >= max(5, int(0.05 * len(s)))]
    if len(counts) == 0:
        return [], f"{by} 的取值过于分散"
    top = counts.head(3)
    return [(str(v), (s == v).fillna(False)) for v in top.index], f"{by} 按取值分组（取样本量最大的 {len(top)} 组）"


# ---------------- 3. 机制：三步法 + Sobel ----------------


def mediation(df: pd.DataFrame, spec: ModelSpec, m: str) -> dict:
    """中介三步：y~x（总效应 c）、m~x（a）、y~x+m（c' 与 b）。

    只报「与中介机制一致 / 不一致」，不报「中介成立」。
    横截面数据里的三步法无法排除 M 与 Y 互为因果，所以 caution 是硬性的。
    """
    core = _core(spec)
    _need(df, [core, m])
    if m in spec.x:
        raise EstimationError(f"{m} 已经在解释变量里，不能同时当机制变量。")
    if m == spec.y:
        raise EstimationError("机制变量不能就是被解释变量。")

    # 三步必须在**同一份样本**上跑：否则 c、a、b、c′ 的样本不同，
    # 直接比较「c′ 比 c 小」就没有意义（Sobel 检验也要求同一样本）。
    cols = list(dict.fromkeys([spec.y, *spec.x, m, spec.entity, spec.time, spec.cluster]))
    cols = [c for c in cols if c]
    work = df[cols].copy()
    n0 = len(work)
    work = work.dropna()
    if len(work) < 10:
        raise EstimationError(f"三步共用的完整样本只有 {len(work)} 条，无法做中介分析。")

    s1 = estimate(work, spec)
    s2 = estimate(work, spec.model_copy(update={"y": m}))
    s3 = estimate(work, spec.model_copy(update={"x": [*spec.x, m]}))

    c, a = _coef(s1, core), _coef(s2, core)
    b, cp = _coef(s3, m), _coef(s3, core)

    facts: list[str] = []
    path: dict = {}
    dropped = n0 - len(work)
    if dropped:
        facts.append(
            f"三步统一用同一份样本（N={len(work)}）：{m} 或模型变量缺失的 {dropped} 行在三步里都剔除了，"
            "否则 c 与 c′ 不可比。"
        )
    if c and a and b and cp:
        indirect = a.coef * b.coef
        se_ab = float(np.sqrt(a.coef**2 * b.se**2 + b.coef**2 * a.se**2))
        z = indirect / se_ab if se_ab > 0 else float("nan")
        p_sobel = float(2 * (1 - stats.norm.cdf(abs(z)))) if np.isfinite(z) else None
        share = indirect / c.coef if abs(c.coef) > 1e-12 else None
        path = {
            "c": c.coef, "c_p": c.pvalue,
            "a": a.coef, "a_p": a.pvalue,
            "b": b.coef, "b_p": b.pvalue,
            "c_prime": cp.coef, "c_prime_p": cp.pvalue,
            "indirect": indirect, "sobel_z": z, "sobel_p": p_sobel, "share": share,
        }
        facts.append(f"总效应 c={_num(c.coef)}（{_p(c.pvalue)}）：{core} 与 {spec.y} 的关联。")
        facts.append(f"路径 a={_num(a.coef)}（{_p(a.pvalue)}）：{core} 与 {m} 的关联。")
        facts.append(
            f"路径 b={_num(b.coef)}（{_p(b.pvalue)}），控制 {m} 后 c'={_num(cp.coef)}"
            f"（{_p(cp.pvalue)}）。"
        )
        facts.append(f"间接效应 a×b={_num(indirect)}，Sobel z={_num(z)}（{_p(p_sobel)}）。")
        if _sig(p_sobel) and _sig(a.pvalue) and _sig(b.pvalue):
            if _sig(cp.pvalue):
                if share is not None and 0 < share <= 1:
                    facts.append(
                        f"三条路径方向一致：与「{m} 承担部分中介」的说法不矛盾，"
                        f"间接效应占总效应约 {share:.0%}。"
                    )
                else:
                    # 间接效应大于总效应或反号，是「遮掩效应」，报占比会误导
                    facts.append(
                        f"间接效应与总效应不同号或超过总效应（a×b={_num(indirect)}，c={_num(c.coef)}）："
                        "这属于遮掩/抑制效应，不能报「中介占比」，要分开解释两条路径。"
                    )
            else:
                facts.append(
                    f"控制 {m} 后 {core} 的系数不再显著（{_p(cp.pvalue)}）："
                    "与「完全中介」的表述不矛盾，但见下面的提醒。"
                )
        else:
            facts.append(
                "a、b 或 Sobel 检验没有同时通过，这份数据不支持把 "
                f"{m} 当作 {core} 影响 {spec.y} 的中介渠道。"
            )
        if abs(c.coef) < 1e-9:
            facts.append("总效应接近 0，中介占比没有意义，不要报百分比。")
    else:
        facts.append("某一环节的系数被吸收了（固定效应或共线），三步法不完整。")

    cautions = [
        "三步法检验的是「数据与这条路径不矛盾」，不是「这条路径成立」——它排除不了 M 与 Y 互为因果。",
        "横截面数据的中介分析尤其容易过度解读；面板数据至少要说明 M 与 Y 的时序先后。",
    ]
    if spec.model == "panel_fe":
        cautions.append(
            "固定效应下机制变量必须组内有变异，否则会被个体效应吸收；"
            "组内变异很小的变量，即使系数显著也不稳。"
        )

    return _payload(
        kind="mediation",
        title=f"机制：{core} → {m} → {spec.y}",
        steps=[
            {"key": "c", "label": f"第一步 {spec.y} ~ {core}（总效应）", "result": s1, "note": ""},
            {"key": "a", "label": f"第二步 {m} ~ {core}", "result": s2, "note": ""},
            {"key": "b", "label": f"第三步 {spec.y} ~ {core} + {m}", "result": s3, "note": ""},
        ],
        facts=facts,
        cautions=cautions,
        params={"m": m},
        derived={},
        code=_code_mediation(core, m, spec),
        extra={"path": path},
    )


# ---------------- 4. 识别：2SLS ----------------


def iv(df: pd.DataFrame, spec: ModelSpec, endog: list[str], instruments: list[str]) -> dict:
    """两阶段最小二乘。面板设定先做组内变换，再跑 2SLS（即 FE-2SLS）。

    工具变量最容易犯的错是「相关就拿来用」，所以诊断里必报：
    第一阶段 F（弱工具）、过度识别检验（工具比内生变量多时）、
    以及内生性检验（DWH）——如果检验不拒绝外生，2SLS 只是白丢效率。
    """
    if not endog:
        endog = [_core(spec)]
    if not instruments:
        raise EstimationError("至少需要一个工具变量。")
    _need(df, [*endog, *instruments])
    if set(endog) & set(instruments):
        raise EstimationError("同一个变量不能既是内生变量又是工具变量。")

    exog = [c for c in spec.x if c not in endog]
    cols = list(dict.fromkeys([spec.y, *exog, *endog, *instruments, spec.entity, spec.time, spec.cluster]))
    cols = [c for c in cols if c]
    _need(df, cols)
    work = df[cols].copy()
    n0 = len(work)
    work = work.dropna()
    dropped = n0 - len(work)
    if len(work) < 10:
        raise EstimationError(f"可用样本只有 {len(work)} 条，无法做 2SLS。")

    is_fe = spec.model == "panel_fe" and bool(spec.entity) and bool(spec.time)
    absorbed: list[str] = []
    demeaned = False
    if is_fe:
        if not spec.entity_effects and not spec.time_effects:
            raise EstimationError("固定效应模型至少要开个体或时间固定效应。")
        demean_cols = [spec.y, *exog, *endog, *instruments]
        work, absorbed = _demean(
            work,
            demean_cols,
            spec.entity if spec.entity_effects else None,
            spec.time if spec.time_effects else None,
        )
        demeaned = True
        add_const = False
    else:
        add_const = True

    from linearmodels.iv import IV2SLS

    y = work[spec.y].astype(float)
    exog_df = work[exog].astype(float) if exog else pd.DataFrame(index=work.index)
    if add_const:
        exog_df = exog_df.assign(const=1.0)
    endog_df = work[endog].astype(float)
    instr_df = work[instruments].astype(float)

    cov_type, cov_kw = "unadjusted", {}
    if spec.se in {"robust", "cluster"}:
        if spec.cluster and spec.cluster in work.columns:
            cov_type, cov_kw = "clustered", {"clusters": work[spec.cluster]}
        elif spec.entity and spec.entity in work.columns:
            cov_type, cov_kw = "clustered", {"clusters": work[spec.entity]}
        else:
            cov_type, cov_kw = "robust", {}

    try:
        fit = IV2SLS(y, exog_df, endog_df, instr_df).fit(cov_type=cov_type, **cov_kw)
    except Exception as exc:
        raise EstimationError(f"2SLS 估计失败：{exc}") from exc

    names = list(fit.params.index)
    pv = np.asarray(fit.pvalues, dtype=float)
    params = [
        Coef(
            name=str(n),
            coef=float(fit.params[n]),
            se=float(fit.std_errors[n]),
            tstat=float(fit.tstats[n]),
            pvalue=float(pv[i]),
            ci_low=float(fit.conf_int().loc[n, "lower"]),
            ci_high=float(fit.conf_int().loc[n, "upper"]),
            stars=stars(float(pv[i])),
        )
        for i, n in enumerate(names)
    ]

    diags: list[DiagnosticItem] = []
    facts: list[str] = []
    weak = False

    # 第一阶段 F：经验门槛 10（Stock-Yogo 的粗规则）
    try:
        fs = fit.first_stage.diagnostics
        for col in fs.index:
            fstat = float(fs.loc[col, "f.stat"])
            if fstat < 10:
                weak = True
            diags.append(
                DiagnosticItem(
                    key="first_stage_f",
                    label=f"第一阶段 F（{col}）",
                    statistic=round(fstat, 4),
                    verdict="ok" if fstat >= 10 else "warn",
                    message=(
                        f"F={fstat:.2f}，工具变量与内生变量相关性足够。"
                        if fstat >= 10
                        else f"F={fstat:.2f}，低于经验门槛 10：弱工具变量，2SLS 的系数与标准误都不可靠。"
                    ),
                    fix="" if fstat >= 10 else "换更强的工具变量，或报告弱工具稳健推断（如 Anderson-Rubin）。",
                )
            )
            facts.append(f"第一阶段 F={fstat:.2f}（{col}）。")
    except Exception:
        pass

    # 过度识别：工具数 > 内生变量数时才可检验
    if len(instruments) > len(endog):
        try:
            sargan = fit.sargan
            diags.append(
                DiagnosticItem(
                    key="sargan",
                    label="过度识别检验（Sargan）",
                    statistic=round(float(sargan.stat), 4),
                    pvalue=round(float(sargan.pval), 6),
                    verdict="ok" if float(sargan.pval) >= 0.05 else "warn",
                    message=(
                        "不能拒绝「工具变量外生」，与工具外生的假设不矛盾。"
                        if float(sargan.pval) >= 0.05
                        else "拒绝了工具变量外生的假设：至少有一个工具不满足排他性，结论不能用。"
                    ),
                )
            )
        except Exception:
            pass

    # 内生性检验：不拒绝外生时，2SLS 只是白丢效率
    try:
        dwh = fit.wooldridge_regression
        p_dwh = float(dwh.pval)
        diags.append(
            DiagnosticItem(
                key="endogeneity",
                label="内生性检验（DWH）",
                statistic=round(float(dwh.stat), 4),
                pvalue=round(p_dwh, 6),
                verdict="ok" if p_dwh < 0.05 else "warn",
                message=(
                    f"p={p_dwh:.4f}，拒绝外生：OLS 有内生性偏误，用 2SLS 有依据。"
                    if p_dwh < 0.05
                    else f"p={p_dwh:.4f}，没有检出内生性：OLS 已经一致，2SLS 只会让标准误变大。"
                ),
                fix="" if p_dwh < 0.05 else "如果坚持用 2SLS，要说明为什么仍然需要工具变量。",
            )
        )
        facts.append(f"内生性检验 {_p(p_dwh)}。")
    except Exception:
        pass

    core_coef = next((c for c in params if c.name == endog[0]), None)
    if core_coef:
        facts.insert(
            0,
            f"2SLS 估计：{endog[0]} 的系数 {_num(core_coef.coef)}"
            f"（标准误 {_num(core_coef.se)}，{_p(core_coef.pvalue)}{core_coef.stars}）。",
        )

    # 与 OLS/FE 并排：差额本身是信息，不是「哪个对」
    ols = None
    try:
        ols = estimate(df, spec)
        oc = _coef(ols, endog[0])
        if oc and core_coef:
            facts.append(
                f"{endog[0]} 的 OLS/FE 系数为 {_num(oc.coef)}（{_p(oc.pvalue)}），"
                f"与 2SLS 相差 {_num(core_coef.coef - oc.coef)}。"
            )
    except Exception:
        ols = None

    cautions = [
        "工具变量要成立，必须同时满足「与内生变量相关」和「与误差无关」；第二个条件无法用数据检验，只能靠制度与文献论证。",
        "2SLS 估的是「受工具变量影响的那部分变异」的效应（LATE），不等于全样本的平均效应。",
    ]
    if weak:
        cautions.append(
            "第一阶段 F 低于 10：弱工具下 2SLS 的系数、标准误、以及上面那个内生性检验都不可靠，"
            "先解决工具变量强度问题再谈结论。"
        )
    if absorbed:
        cautions.append(f"{absorbed} 不随时间变化，已被固定效应吸收，无法进入方程。")
    if dropped:
        cautions.append(f"有 {dropped} 行因缺失被剔除。")

    return _payload(
        kind="iv",
        title=f"2SLS：{endog[0]} 用 {('、'.join(instruments))} 作工具",
        steps=[
            {
                "key": "iv",
                "label": "2SLS 估计",
                "result": _as_result(spec, params, work, fit, demeaned),
                "note": "",
            }
        ],
        facts=facts,
        cautions=cautions,
        params={"endog": endog, "instruments": instruments, "exog": exog, "demeaned": demeaned},
        derived={},
        code=_code_iv(spec, exog, endog, instruments, demeaned),
        extra={"diagnostics": [d.model_dump() for d in diags]},
    )


def _demean(df: pd.DataFrame, cols: list[str], entity: str | None, time: str | None) -> tuple[pd.DataFrame, list[str]]:
    """组内变换：按个体（和/或时间）去均值，交替迭代到收敛。

    单向去均值一次就够；双向必须迭代，否则先去的那个维度会被后一个破坏。
    """
    out = df.copy()
    absorbed: list[str] = []
    if entity is None and time is None:
        return out, absorbed
    for c in cols:
        if entity:
            counts = out.groupby(entity)[c].nunique()
            if int(counts.max()) <= 1:
                absorbed.append(c)
    keep = [c for c in cols if c not in absorbed]
    if not keep:
        return out, absorbed

    vals = out[keep].astype(float)
    for _ in range(60):
        prev = vals.to_numpy().copy()
        if entity:
            vals = vals - vals.groupby(out[entity]).transform("mean")
        if time:
            vals = vals - vals.groupby(out[time]).transform("mean")
        if np.max(np.abs(vals.to_numpy() - prev)) < 1e-10:
            break
    out[keep] = vals
    return out, absorbed


def _as_result(spec: ModelSpec, params: list[Coef], work: pd.DataFrame, fit, demeaned: bool) -> EstimateResult:
    label = "两阶段最小二乘（2SLS）"
    if demeaned:
        label = "固定效应两阶段最小二乘（FE-2SLS：组内变换后做 2SLS）"
    instr_cols = getattr(getattr(fit.model, "instr", None), "columns", None)
    instr_text = "、".join(list(instr_cols)) if instr_cols is not None else ""
    formula = f"{spec.y} ~ " + " + ".join(spec.x)
    if instr_text:
        formula += " | 工具：" + instr_text
    f_stat = getattr(fit, "f_statistic", None)
    return EstimateResult(
        model="iv",
        estimator_label=label,
        formula=formula,
        nobs=int(len(work)),
        params=params,
        r2=float(fit.rsquared) if getattr(fit, "rsquared", None) is not None else None,
        f_stat=float(f_stat.stat) if f_stat is not None else None,
        f_pvalue=float(f_stat.pval) if f_stat is not None else None,
        sample_filter={"进入模型观测数": int(len(work))},
        meta={"estimator": "iv2sls", "demeaned": demeaned},
    )


# ---------------- 5. DiD：交乘的特例，但值得单独入口 ----------------


def did(df: pd.DataFrame, spec: ModelSpec, treat: str, post: str) -> dict:
    """双重差分：treat × post。

    单独做入口，是因为 DiD 有一组必须先检查的结构条件
    （四个格子都得有观测、treat/post 得是 0/1），
    而且它的 caution（平行趋势）不能用这个回归本身证明。
    """
    _need(df, [treat, post])
    t = _to_dummy(df[treat], treat)
    p = _to_dummy(df[post], post)
    work = df.copy()
    work["_treat"] = t
    work["_post"] = p
    term = "treat_x_post"
    work[term] = work["_treat"] * work["_post"]

    cells = work.groupby(["_treat", "_post"]).size()
    missing_cells = [
        ("处理组" if a == 1 else "对照组") + ("后期" if b == 1 else "前期")
        for a in (0, 1)
        for b in (0, 1)
        if (a, b) not in cells.index
    ]
    if missing_cells:
        raise EstimationError(f"这些格子没有观测：{missing_cells}。DiD 需要四格齐全。")

    xs = list(spec.x)
    for c, nm in (("_treat", "_treat"), ("_post", "_post")):
        if c not in xs:
            xs.append(c)
    full = spec.model_copy(update={"x": [*xs, term]})
    res = estimate(work, full)
    d = _coef(res, term)

    facts: list[str] = []
    if d:
        facts.append(
            f"DiD 系数 {_num(d.coef)}（标准误 {_num(d.se)}，{_p(d.pvalue)}{d.stars}）。"
        )
        if _sig(d.pvalue):
            facts.append("在 5% 水平上，处理组在政策前后的变化与对照组不同。")
        else:
            facts.append("没有检出处理组与对照组的变化差异。")

    means = work.groupby(["_treat", "_post"])[spec.y].mean()
    for a, b in ((0, 0), (0, 1), (1, 0), (1, 1)):
        facts.append(
            f"{'处理组' if a else '对照组'}{'后期' if b else '前期'}：{spec.y} 均值 {_num(float(means.loc[(a, b)]))}。"
        )

    cautions = [
        "平行趋势假设无法用这个回归检验：要画事件研究图，看政策前各期系数是否接近 0。",
        "处理组与对照组如果在政策前就走在不同趋势上，DiD 系数会把这部分差异算成政策效应。",
        "只有两期时，DiD 与「组别 × 时期」交乘完全等价；多期要说明用的是哪一种设定。",
    ]
    if spec.model == "panel_fe":
        cautions.append("固定效应下 _treat 被个体 FE 吸收、_post 被时间 FE 吸收（若开了时间 FE），表里只剩交乘项，这是正常的。")

    return _payload(
        kind="did",
        title=f"DiD：{treat} × {post}",
        steps=[{"key": "did", "label": "DiD 回归", "result": res, "note": ""}],
        facts=facts,
        cautions=cautions,
        params={"treat": treat, "post": post, "term": term},
        derived={term: "_treat * _post"},
        code=_code_did(spec, treat, post, term),
        extra={"cells": {f"{a}-{b}": int(v) for (a, b), v in cells.items()}},
    )


def _to_dummy(s: pd.Series, name: str) -> pd.Series:
    """把 treat/post 转成 0/1。已经是 0/1 就原样返回，否则取「最大值为处理组」。"""
    vals = pd.unique(s.dropna())
    if set(vals) <= {0, 1, 0.0, 1.0}:
        return s.astype(float)
    if len(vals) != 2:
        raise EstimationError(f"{name} 有 {len(vals)} 个取值，DiD 的处理/时期变量必须是两分类。")
    hi = max(vals)
    return (s == hi).astype(float)


# ---------------- 6. 事件研究：平行趋势到底成不成立 ----------------


def _r2_for(res: EstimateResult) -> float | None:
    """面板用组内 R²，横截面用普通 R²。嵌套模型比较必须在同一个 R² 口径下做。"""
    if res.model == "panel_fe" and res.r2_within is not None:
        return res.r2_within
    return res.r2


def _joint_f(full: EstimateResult, rest: EstimateResult, q: int) -> tuple[float, float] | None:
    """嵌套模型的 F 检验，用 R² 推：F = ((R²u-R²r)/q) / ((1-R²u)/(n-k))。

    不重跑底层回归、不去碰 registry 的内部对象——两个模型都用同一个 estimate()
    出来，样本和 within 变换一致，R² 才可比。
    """
    r2u, r2r = _r2_for(full), _r2_for(rest)
    if r2u is None or r2r is None or q <= 0:
        return None
    n, k = full.nobs, len(full.params)
    df2 = n - k
    if df2 <= 0:
        return None
    num = max(r2u - r2r, 0.0) / q
    den = max(1.0 - r2u, 1e-12) / df2
    if den <= 0:
        return None
    f = num / den
    return float(f), float(1 - stats.f.cdf(f, q, df2))


def event_study(
    df: pd.DataFrame,
    spec: ModelSpec,
    treat: str,
    policy_time: float,
    window: tuple[int, int] = (-4, 4),
    base: int = -1,
) -> dict:
    """事件研究：把「处理组 × 相对期」逐期放进模型，看政策前后的动态。

    它替代的是「平行趋势靠学生自己画图」这件事：
    前置期系数都接近 0，才谈得上平行趋势；政策后逐期看效果有没有延迟或衰减。

    基期固定为处理前一期（默认 -1）并不进入模型——所有系数都是「相对基期」的差。
    """
    _need(df, [treat])
    time_col = spec.time
    if not time_col:
        raise EstimationError("事件研究需要时间列：先在模型里设定面板的时间变量。")
    _need(df, [time_col])
    if not pd.api.types.is_numeric_dtype(df[time_col]):
        raise EstimationError(f"{time_col} 不是数值型年份，无法计算相对期。")

    t = _to_dummy(df[treat], treat)
    rel = df[time_col].astype(float) - float(policy_time)
    work = df.copy()
    work["_treat"] = t
    work["_rel"] = rel
    lo, hi = int(window[0]), int(window[1])
    work = work[(work["_rel"] >= lo) & (work["_rel"] <= hi)]
    if work.empty:
        raise EstimationError(f"窗口 [{lo}, {hi}] 里没有观测：政策时点或窗口设错了？")

    present = sorted(int(v) for v in work["_rel"].dropna().unique())
    periods = [k for k in present if k != base]
    if len(periods) < 2:
        raise EstimationError("窗口内可用的相对期不足两期，做不了事件研究。")
    if base not in present:
        raise EstimationError(f"基期 {base} 在窗口里没有观测，换一个基期。")

    for k in periods:
        name = f"_es_m{abs(k)}" if k < 0 else f"_es_p{k}"
        work[name] = (work["_rel"] == k).astype(float) * work["_treat"]
        # 名称记下来，后面取系数要用
        work.attrs.setdefault("_es_names", {})[k] = name

    names = {k: (f"_es_m{abs(k)}" if k < 0 else f"_es_p{k}") for k in periods}
    dummies = [names[k] for k in periods]
    # 事件研究必须控制共同时间冲击：不加时间固定效应，各期系数会把
    # 「那一年大家都变了」算成政策效应，前置期几乎必然显著。
    # 这一步系统替学生做了，但要在结果里说清楚。
    auto_time_fe = spec.model == "panel_fe" and not spec.time_effects
    base_spec = spec.model_copy(update={"time_effects": True}) if auto_time_fe else spec
    full_spec = base_spec.model_copy(update={"x": [*spec.x, *dummies]})
    res = estimate(work, full_spec)

    series: list[dict] = []
    for k in present:
        if k == base:
            series.append({"rel": k, "coef": 0.0, "lo": 0.0, "hi": 0.0, "p": None, "base": True, "n": None})
            continue
        c = _coef(res, names[k])
        if c is None:
            series.append({"rel": k, "coef": None, "lo": None, "hi": None, "p": None, "base": False, "n": None})
            continue
        series.append(
            {"rel": k, "coef": c.coef, "lo": c.ci_low, "hi": c.ci_high, "p": c.pvalue, "base": False, "n": None}
        )

    pre = [k for k in periods if k < 0]
    # 政策当年（rel=0）算「政策后」：联合检验的受限模型必须包含它，
    # 否则 R² 差里会混进这一期，F 值被放大好几倍（这个错在界面上完全看不出来）
    post = [k for k in periods if k >= 0]

    facts: list[str] = [
        f"以第 {base} 期为基期（系数固定为 0），窗口 [{lo}, {hi}]，共 {len(periods)} 期进入模型。"
    ]
    if auto_time_fe:
        facts.append(
            "已自动加入时间固定效应：事件研究不控制共同时间冲击，各期系数会把"
            "「那一年大家都变了」算成政策效应，前置期几乎必然显著。"
        )
    for item in series:
        if item["coef"] is None:
            continue
        tag = "基期" if item["base"] else ("政策前" if item["rel"] < 0 else ("政策当年" if item["rel"] == 0 else "政策后"))
        facts.append(
            f"第 {item['rel']} 期（{tag}）：{_num(item['coef'])}"
            f"（95% CI [{_num(item['lo'])}, {_num(item['hi'])}]，{_p(item['p'])}）。"
        )

    # 前置期联合检验：逐个看不显著不等于联合不显著
    joint = None
    if pre:
        rest_spec = base_spec.model_copy(update={"x": [*spec.x, *[names[k] for k in post]]}) if post else base_spec
        try:
            rest = estimate(work, rest_spec)
            jf = _joint_f(res, rest, len(pre))
            if jf:
                f, p = jf
                joint = {"f": f, "p": p, "q": len(pre)}
                if p < 0.05:
                    facts.append(
                        f"前置期联合检验 F={_num(f)}（{_p(p)}）：拒绝「政策前各期系数全为 0」，"
                        "平行趋势的说法在这份数据上站不住。"
                    )
                    facts.append(
                        "先看系数大小：如果前置期系数都很小、只是 p 值刚过线，可能是样本小、噪声大导致的误拒；"
                        "如果系数本身就不小，那就是真的不平行。"
                    )
                else:
                    facts.append(
                        f"前置期联合检验 F={_num(f)}（{_p(p)}）：不能拒绝「政策前各期系数全为 0」，"
                        "与平行趋势不矛盾（注意：这是「没检出差异」，不是「证明了趋势相同」）。"
                    )
        except EstimationError:
            joint = None

    sig_post = [i for i in series if i["rel"] >= 0 and i["p"] is not None and _sig(i["p"])]
    if post:
        if sig_post:
            facts.append(
                f"政策当年及之后有 {len(sig_post)}/{len(post)} 期显著，"
                f"最早出现在第 {sig_post[0]['rel']} 期。"
            )
        else:
            facts.append(f"政策当年及之后 {len(post)} 期都不显著：没有检出政策后的变化。")

    cautions = [
        "前置期不显著只能说明「没检出差异」，不能反过来说「平行趋势成立」——样本小的时候这个检验很弱。",
        "窗口选多宽会影响结论：窗口越宽，越可能把长期趋势也算成政策效应。",
        "对照组必须是「从未接受处理」的单位；如果对照组后来也被处理了，系数会被污染。",
        "基期的选择不改变整体形状，但会改变每个系数的数值；换基期后要重新解释。",
    ]
    if auto_time_fe:
        cautions.append(
            "这次结果是在「个体 + 时间」双向固定效应下得到的。去掉时间固定效应后，"
            "前置期系数会明显偏离 0——那不是平行趋势不成立，是共同趋势没被控制。"
        )

    return _payload(
        kind="event",
        title=f"事件研究：{treat}（政策时点 {int(policy_time)}）",
        steps=[{"key": "event", "label": "逐期交乘", "result": res, "note": ""}],
        facts=facts,
        cautions=cautions,
        params={
            "treat": treat,
            "policy_time": policy_time,
            "window": [lo, hi],
            "base": base,
            "names": names,
        },
        derived={v: f"1(_rel == {k}) * _treat" for k, v in names.items()},
        code=_code_event(base_spec, treat, time_col, policy_time, lo, hi, base, names),
        extra={"series": series, "joint": joint, "base": base},
    )


# ---------------- 7. 断点回归：阈值处的跳跃 ----------------


def rd(
    df: pd.DataFrame,
    spec: ModelSpec,
    running: str,
    cutoff: float,
    bandwidth: float | None = None,
    order: int = 1,
    covars: list[str] | None = None,
) -> dict:
    """断点回归（sharp RD）：在阈值两侧各拟合一条线，看断点处的跳跃。

    这里只做「跳跃有多大、显不显著」，不写「这就是因果效应」——
    它成立的前提是：除了处理状态，其他因素在断点处连续。
    协变量连续性检验能查一部分，查不了的那部分（不可观测因素）只能靠制度论证。
    """
    _need(df, [running])
    if not pd.api.types.is_numeric_dtype(df[running]):
        raise EstimationError(f"{running} 不是数值列，断点回归需要连续的驱动变量。")
    if spec.model == "panel_fe":
        raise EstimationError(
            "断点回归通常用横截面或混合回归：处理状态在个体内不变，"
            "个体固定效应会把它整体吸收，跳跃系数估不出来。"
        )

    r = df[running].astype(float) - float(cutoff)
    if float(r.abs().max()) < 1e-9:
        raise EstimationError("所有观测都在断点上，无法比较两侧。")
    work = df.copy()
    work["_r"] = r
    work["_d"] = (work["_r"] >= 0).astype(float)
    work["_rd"] = work["_d"] * work["_r"]

    n_left = int((work["_r"] < 0).sum())
    n_right = int((work["_r"] >= 0).sum())
    if min(n_left, n_right) < 8:
        raise EstimationError(f"断点两侧样本太少（左 {n_left} / 右 {n_right}），至少各要 8 条。")

    if bandwidth is None:
        # 默认取「一半样本落在带宽内」：比全样本窄，又不会窄到估不出来
        bandwidth = float(np.quantile(np.abs(work["_r"].dropna()), 0.5))
        if not np.isfinite(bandwidth) or bandwidth <= 0:
            bandwidth = float(np.abs(work["_r"]).max()) / 2

    extra_x = ["_d", "_r", "_rd"]
    if order >= 2:
        work["_r2"] = work["_r"] ** 2
        work["_rd2"] = work["_d"] * work["_r2"]
        extra_x += ["_r2", "_rd2"]
    xs = [*spec.x, *extra_x]
    full_spec = spec.model_copy(update={"x": xs})

    def fit(h: float):
        sub = work[work["_r"].abs() <= h]
        if len(sub) < 20:
            return None
        return estimate(sub, full_spec)

    res = fit(bandwidth)
    if res is None:
        raise EstimationError("带宽内样本不足，估不出来；换一个带宽或放宽数据。")
    jump = _coef(res, "_d")
    if jump is None:
        raise EstimationError(
            "_d 被模型吸收了（可能与其他变量共线）。断点回归里不要放与处理状态完全重合的变量。"
        )

    facts = [
        f"断点 {cutoff:g} 两侧各 {n_left} / {n_right} 条观测；带宽 {bandwidth:.4g} 内 N={res.nobs}。",
        f"断点处的跳跃为 {_num(jump.coef)}（标准误 {_num(jump.se)}，95% CI "
        f"[{_num(jump.ci_low)}, {_num(jump.ci_high)}]，{_p(jump.pvalue)}{jump.stars}）。",
    ]
    if _sig(jump.pvalue):
        facts.append("在 5% 水平上，结果变量在阈值处有明显跳跃。")
    else:
        facts.append("没有检出阈值处的跳跃。")

    # 带宽敏感性：结论随带宽大幅变化，就说明它不稳
    sens: list[dict] = []
    for mult in (0.5, 1.0, 1.5, 2.0):
        h = bandwidth * mult
        try:
            r2 = fit(h)
        except EstimationError:
            r2 = None
        if r2 is None:
            continue
        c = _coef(r2, "_d")
        if c is None:
            continue
        sens.append({"bandwidth": round(h, 4), "coef": c.coef, "p": c.pvalue, "n": r2.nobs, "stars": c.stars})
    if len(sens) >= 2:
        lo_c = min(s["coef"] for s in sens)
        hi_c = max(s["coef"] for s in sens)
        same_sign = all((s["coef"] > 0) == (sens[0]["coef"] > 0) for s in sens)
        facts.append(
            f"带宽从 {sens[0]['bandwidth']:.4g} 变到 {sens[-1]['bandwidth']:.4g}，"
            f"跳跃系数在 [{_num(lo_c)}, {_num(hi_c)}] 之间"
            + ("，符号一致。" if same_sign else "，符号会变——结论不稳。")
        )

    # 协变量连续性：断点处协变量也该连续，否则「跳跃」可能来自别处
    cont: list[dict] = []
    for c in (covars or []):
        if c not in work.columns or c in {spec.y, running}:
            continue
        try:
            r3 = estimate(work[work["_r"].abs() <= bandwidth], spec.model_copy(update={"y": c, "x": extra_x}))
        except EstimationError:
            continue
        cc = _coef(r3, "_d")
        if cc is not None:
            cont.append({"name": c, "coef": cc.coef, "p": cc.pvalue, "ok": not _sig(cc.pvalue)})
    if cont:
        bad = [x["name"] for x in cont if not x["ok"]]
        facts.append(
            f"协变量连续性：检查了 {len(cont)} 个协变量，"
            + ("断点处都连续。" if not bad else f"{'、'.join(bad)} 在断点处不连续。")
        )

    cautions = [
        "断点回归成立的前提是：除了处理状态，其他因素在阈值处连续。这条无法完全用数据检验。",
        "如果单位能精确操纵驱动变量（比如把分数做到刚好过线），断点两侧的人就不可比。",
        "跳跃显著不等于「处理导致了变化」——还要排除阈值处其他规则同时生效。",
        "带宽越宽样本越多但偏误越大，越窄偏误小但方差大；看上面的敏感性表再定。",
    ]
    if order >= 2:
        cautions.append("加了二次项：能拟合曲率，但端点处更不稳定，样本少时优先用一次项。")

    return _payload(
        kind="rd",
        title=f"断点回归：{running} 在 {cutoff:g} 处",
        steps=[{"key": "rd", "label": "局部线性估计", "result": res, "note": ""}],
        facts=facts,
        cautions=cautions,
        params={
            "running": running,
            "cutoff": cutoff,
            "bandwidth": bandwidth,
            "order": order,
            "covars": list(covars or []),
        },
        derived={"_d": f"1({running} >= {cutoff})", "_r": f"{running} - {cutoff}", "_rd": "_d * _r"},
        code=_code_rd(spec, running, cutoff, bandwidth, order, extra_x),
        extra={"sensitivity": sens, "continuity": cont, "n_left": n_left, "n_right": n_right},
    )


# ---------------- 返回结构与落盘 ----------------


def _payload(kind, title, steps, facts, cautions, params, derived, code, extra=None) -> dict:
    body = {
        "kind": kind,
        "title": title,
        "steps": [
            {
                "key": s["key"],
                "label": s["label"],
                "note": s.get("note", ""),
                "result": json.loads(s["result"].model_dump_json()) if s.get("result") is not None else None,
            }
            for s in steps
        ],
        "facts": facts,
        "cautions": cautions,
        "params": params,
        "derived": derived,
        "code": code,
    }
    body.update(extra or {})
    return body


def persist(dataset_id: str, spec: ModelSpec, body: dict, df: pd.DataFrame) -> dict:
    """把一次延伸分析落成可复现目录，并返回一条能进 store 的运行记录。

    数据副本存**原始数据**，派生列（交乘项、哑变量）由 analysis.py 里的
    那几行重新算出来——这样包里的脚本和当时跑的是同一份逻辑，
    而不是把一份改过的表当成"原始数据"。

    返回的 record 用主步骤的 EstimateResult，所以档案里能像普通估计一样
    显示「y / x / N / 核心系数」；extra 里带代码和摘要，供复现包使用。
    """
    run_id = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    workdir = RUNS_DIR / run_id
    workdir.mkdir(parents=True, exist_ok=True)
    df.to_csv(workdir / "input.csv", index=False, encoding="utf-8")
    (workdir / "spec.json").write_text(spec.model_dump_json(indent=2), encoding="utf-8")
    effect_meta = {
        "kind": body["kind"],
        "title": body.get("title", ""),
        "params": body.get("params", {}),
        "derived": body.get("derived", {}),
        "facts": body.get("facts", []),
        "cautions": body.get("cautions", []),
        # 2SLS 的第一阶段 F / Sargan / DWH 只在这里：存进 effect_json，
        # 档案页和 GET /api/analysis/{run_id} 才能读到；result.json 里也有一份。
        "diagnostics": body.get("diagnostics") or [],
    }
    (workdir / "effect.json").write_text(json.dumps(effect_meta, ensure_ascii=False, indent=2), encoding="utf-8")
    (workdir / "analysis.py").write_text(body.get("code", ""), encoding="utf-8")
    (workdir / "result.json").write_text(json.dumps(body, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    created = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    (workdir / "meta.json").write_text(
        json.dumps(
            {
                "run_id": run_id,
                "dataset_id": dataset_id,
                "kind": body["kind"],
                "created_at": created,
                "isolation": "in-process（延伸分析；派生列由 analysis.py 重建）",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    main = next((s for s in body.get("steps", []) if s.get("result")), None)
    result = EstimateResult.model_validate(main["result"]) if main else None
    record = RunRecord(
        run_id=run_id,
        dataset_id=dataset_id,
        spec=spec,
        status="ok" if result is not None else "failed",
        result=result,
        error="" if result is not None else "延伸分析没有产出可用的估计结果",
        artifacts={
            "dir": str(workdir),
            "script": str(workdir / "analysis.py"),
            "effect": str(workdir / "effect.json"),
            "result": str(workdir / "result.json"),
            "meta": str(workdir / "meta.json"),
        },
        started_at=created,
        finished_at=created,
        duration_ms=int(body.get("duration_ms", 0)),
    )
    return {
        "run_id": run_id,
        "dir": str(workdir),
        "record": record,
        "extra": {
            "code": body.get("code", ""),
            "effect_kind": body["kind"],
            "effect_title": body.get("title", ""),
            "effect_json": json.dumps(effect_meta, ensure_ascii=False),
        },
    }


# ---------------- 可复现代码 ----------------


def _spec_lines(spec: ModelSpec) -> str:
    return (
        f'spec = ModelSpec(\n'
        f'    model="{spec.model}", y="{spec.y}", x={spec.x!r},\n'
        f'    entity={spec.entity!r}, time={spec.time!r},\n'
        f'    entity_effects={spec.entity_effects}, time_effects={spec.time_effects},\n'
        f'    se="{spec.se}", cluster={spec.cluster!r},\n'
        f')\n'
    )


_HEAD = '''import pandas as pd
from finmetrics.registry import estimate
from finmetrics.schema import ModelSpec

# 数据文件名按运行目录里的 input.csv 写；换成你自己的路径也能跑
df = pd.read_csv("input.csv")
'''


def _code_interaction(core: str, by: str, term: str, spec: ModelSpec) -> str:
    return (
        _HEAD
        + f'df["{term}"] = df["{core}"] * df["{by}"]\n'
        + "# 交乘前先去掉 by 缺失的行，保证两个模型同一样本\n"
        + f'df = df.dropna(subset=["{core}", "{by}"])\n\n'
        + _spec_lines(spec)
        + "\nprint('基准', estimate(df, spec).table_markdown)\n\n"
        + "# 加交乘：by 的主效应必须一起放进去，只放 x*by 会让系数有偏\n"
        + f"full = spec.model_copy(update={{'x': [*spec.x, {by!r}, {term!r}]}})\n"
        + "print('加交乘', estimate(df, full).table_markdown)\n"
    )


def _code_subsample(core: str, by: str, spec: ModelSpec) -> str:
    return _HEAD + (
        _spec_lines(spec)
        + f"\nmed = df['{by}'].median()\n"
        f"for label, sub in (('低', df[df['{by}'] <= med]), ('高', df[df['{by}'] > med])):\n"
        f"    print(label, estimate(sub, spec).table_markdown)\n\n"
        "# 差异检验：哑变量交乘，等价于检验两组系数相等\n"
        f"df['_hi'] = (df['{by}'] > med).astype(float)\n"
        f"df['_x_hi'] = df['{core}'] * df['_hi']\n"
        "test = spec.model_copy(update={'x': [*spec.x, '_hi', '_x_hi']})\n"
        "print(estimate(df, test).table_markdown)\n"
    )


def _code_mediation(core: str, m: str, spec: ModelSpec) -> str:
    cols = list(dict.fromkeys([spec.y, *spec.x, m]))
    return _HEAD + (
        _spec_lines(spec)
        + f"\n# 三步用同一样本：先剔除 y、x、m 缺失的行，否则 c 与 c' 不可比\n"
        f"df = df.dropna(subset={cols!r})\n"
        f"print('总效应 c', estimate(df, spec).table_markdown)\n"
        f"print('路径 a', estimate(df, spec.model_copy(update={{'y': {m!r}}})).table_markdown)\n"
        f"print('路径 b 与 c_prime', estimate(df, spec.model_copy(update={{'x': {[*spec.x, m]!r}}})).table_markdown)\n"
    )


def _code_iv(spec: ModelSpec, exog: list[str], endog: list[str], instruments: list[str], demeaned: bool) -> str:
    cols = [spec.y, *exog, *endog, *instruments]
    head = _HEAD + "from linearmodels.iv import IV2SLS\n\n"
    head += f"cols = {cols!r}\nd = df[cols].dropna()\n"
    if demeaned:
        head += (
            "# 面板：按个体去均值后再做 2SLS，等价于 FE-2SLS\n"
            f"for c in {cols!r}:\n"
            f"    d[c] = d[c] - d.groupby({spec.entity!r})[c].transform('mean')\n"
        )
    # 有面板键就聚类到个体，否则用稳健标准误——写死 clusters 会在横截面上直接报错
    fit_cov = (
        f".fit(cov_type='clustered', clusters=d[{spec.entity!r}])"
        if spec.entity
        else ".fit(cov_type='robust')"
    )
    head += (
        f"X = d[{exog!r}].assign(const=1.0)\n"
        f"res = IV2SLS(d[{spec.y!r}], X, d[{endog!r}], d[{instruments!r}]){fit_cov}\n"
        "print(res.summary)\n"
    )
    return head


def _code_did(spec: ModelSpec, treat: str, post: str, term: str) -> str:
    xs = [*spec.x, "_treat", "_post", term]
    return _HEAD + (
        f"df['_treat'] = (df['{treat}'] == df['{treat}'].max()).astype(float)\n"
        f"df['_post'] = (df['{post}'] == df['{post}'].max()).astype(float)\n"
        f"df['{term}'] = df['_treat'] * df['_post']\n\n"
        + _spec_lines(spec)
        + f"\nspec = spec.model_copy(update={{'x': {xs!r}}})\n"
        + "print(estimate(df, spec).table_markdown)\n"
    )


def _code_event(
    spec: ModelSpec, treat: str, time_col: str, policy_time: float,
    lo: int, hi: int, base: int, names: dict[int, str],
) -> str:
    dummy_lines = "\n".join(
        f'df["{v}"] = (df["_rel"] == {k}).astype(float) * df["_treat"]' for k, v in names.items()
    )
    xs = [*spec.x, *names.values()]
    return (
        _HEAD
        + f'df["_treat"] = (df["{treat}"] == df["{treat}"].max()).astype(float)\n'
        + f'df["_rel"] = df["{time_col}"] - {policy_time}\n'
        + f"df = df[(df['_rel'] >= {lo}) & (df['_rel'] <= {hi})].copy()\n"
        + dummy_lines
        + "\n\n# 基期不进入模型，所以每个系数都读作「相对基期的差」\n"
        + _spec_lines(spec)
        + f"\nspec = spec.model_copy(update={{'x': {xs!r}}})\n"
        + "print(estimate(df, spec).table_markdown)\n"
    )


def _code_rd(
    spec: ModelSpec, running: str, cutoff: float, bandwidth: float, order: int, extra_x: list[str]
) -> str:
    lines = [
        _HEAD.rstrip("\n"),
        f'df["_r"] = df["{running}"] - {cutoff}',
        'df["_d"] = (df["_r"] >= 0).astype(float)',
        'df["_rd"] = df["_d"] * df["_r"]',
    ]
    if order >= 2:
        lines += ['df["_r2"] = df["_r"] ** 2', 'df["_rd2"] = df["_d"] * df["_r2"]']
    lines += [
        f'df = df[df["_r"].abs() <= {bandwidth}]',
        "",
        _spec_lines(spec).rstrip("\n"),
        f"spec = spec.model_copy(update={{'x': {extra_x!r}}})",
        "# _d 的系数就是断点处的跳跃",
        "print(estimate(df, spec).table_markdown)",
        "",
    ]
    return "\n".join(lines)


# ---------------- 统一入口 ----------------


def run(
    df: pd.DataFrame,
    spec: ModelSpec,
    kind: str,
    *,
    by: str | None = None,
    m: str | None = None,
    endog: list[str] | None = None,
    instruments: list[str] | None = None,
    treat: str | None = None,
    post: str | None = None,
    cut: str = "median",
    policy_time: float | None = None,
    window: list[int] | None = None,
    base: int = -1,
    running: str | None = None,
    cutoff: float | None = None,
    bandwidth: float | None = None,
    order: int = 1,
    covars: list[str] | None = None,
) -> dict:
    """按 kind 分派。接口层只调这一个函数，避免每个前端按钮一个端点。"""
    t0 = time.perf_counter()
    if kind == "interaction":
        if not by:
            raise EstimationError("交乘需要一个「与谁交乘」的变量。")
        body = interaction(df, spec, by)
    elif kind == "subsample":
        if not by:
            raise EstimationError("分组需要一个分组变量。")
        body = subsample(df, spec, by, cut=cut)
    elif kind == "mediation":
        if not m:
            raise EstimationError("机制检验需要一个机制变量。")
        body = mediation(df, spec, m)
    elif kind == "iv":
        body = iv(df, spec, endog or [], instruments or [])
    elif kind == "did":
        if not treat or not post:
            raise EstimationError("DiD 需要处理组变量与时期变量。")
        body = did(df, spec, treat, post)
    elif kind == "event":
        if not treat:
            raise EstimationError("事件研究需要处理组变量。")
        if policy_time is None:
            raise EstimationError("事件研究需要政策实施年份。")
        w = (int(window[0]), int(window[1])) if window else (-4, 4)
        body = event_study(df, spec, treat, float(policy_time), window=w, base=int(base))
    elif kind == "rd":
        if not running:
            raise EstimationError("断点回归需要驱动变量（running variable）。")
        if cutoff is None:
            raise EstimationError("断点回归需要指定阈值。")
        body = rd(df, spec, running, float(cutoff), bandwidth=bandwidth, order=int(order), covars=covars)
    else:
        raise EstimationError(f"未知的分析类型：{kind}")
    body["duration_ms"] = int((time.perf_counter() - t0) * 1000)
    return body
