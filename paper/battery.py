"""稳健性检验自动编排。

不是"多跑几个回归"，而是按**威胁类型**逐条排查：
  标准误层  推断是否依赖某种协方差假设
  设定层    是否依赖控制变量集合 / 时间冲击 / 函数形式
  样本层    是否被极端值或某个子区间驱动
  度量层    是否依赖核心变量的度量方式（滞后、替代口径）

每条检验都带 rationale（为什么做）和 verdict（结果怎么说），
verdict 只依据系数的方向与显著性，不做主观发挥。
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from finmetrics.dataio import load_dataframe, resolve_dataset, save_upload
from finmetrics.schema import EstimateResult, ModelSpec


@dataclass
class Case:
    key: str
    name: str
    threat: str            # 威胁类型
    rationale: str         # 为什么这条检验能排除该威胁
    spec: ModelSpec
    dataset_id: str = ""
    note: str = ""
    purpose: str = "robustness"   # robustness = 用于判断结论是否稳健；illustration = 教学对照，不计入稳健性判定


@dataclass
class CaseResult:
    key: str
    name: str
    threat: str
    rationale: str
    status: str
    run_id: str = ""
    core_var: str = ""
    coef: float | None = None
    se: float | None = None
    pvalue: float | None = None
    nobs: int = 0
    verdict: str = "无法判定"
    error: str = ""
    purpose: str = "robustness"
    extra: dict = field(default_factory=dict)


def _core(spec: ModelSpec) -> str:
    return spec.x[0] if spec.x else ""


def _derive(df: pd.DataFrame, spec: ModelSpec, tag: str) -> str:
    """把变体数据落成一个新数据集，保证每次运行都有独立的数据副本可追溯。"""
    raw = df.to_csv(index=False).encode("utf-8")
    dataset_id, _ = save_upload(raw, f"{tag}.csv")
    return dataset_id


def _numeric_cols(spec: ModelSpec) -> list[str]:
    return [c for c in [spec.y, *spec.x] if c]


def _winsor(df: pd.DataFrame, cols: list[str], lo: float = 0.01, hi: float = 0.99) -> pd.DataFrame:
    out = df.copy()
    for c in cols:
        if c not in out.columns:
            continue
        s = pd.to_numeric(out[c], errors="coerce")
        a, b = s.quantile(lo), s.quantile(hi)
        if pd.notna(a) and pd.notna(b) and b > a:
            out[c] = s.clip(a, b)
    return out


def _lagged(df: pd.DataFrame, spec: ModelSpec, core: str) -> pd.DataFrame | None:
    if not (spec.entity and spec.time and core in df.columns):
        return None
    out = df.copy()
    out["__t"] = pd.to_numeric(out[spec.time], errors="coerce")
    out = out.sort_values([spec.entity, "__t"])
    col = f"{core}_lag1"
    out[col] = out.groupby(spec.entity)[core].shift(1)
    out = out.drop(columns=["__t"]).dropna(subset=[col])
    if out.empty:
        return None
    return out, col  # type: ignore[return-value]


def build(
    base: ModelSpec,
    df: pd.DataFrame,
    *,
    entity: str | None = None,
    time: str | None = None,
    skipped: list[dict] | None = None,
) -> list[Case]:
    """围绕基准设定生成一批有明确目的的检验。

    传 skipped 时，把「做不了」的检验连同原因记进去。计划要能回答
    「这条为什么没做」，而不是只列做了的那几条——否则学生会以为漏了。
    """
    core = _core(base)
    cases: list[Case] = []
    entity = entity or base.entity
    time = time or base.time

    def skip(key: str, name: str, why: str) -> None:
        if skipped is not None:
            skipped.append({"key": key, "name": name, "reason": why})

    # ---- 标准误层
    if base.se == "cluster":
        alt = base.model_copy(update={"se": "robust", "cluster": None})
        cases.append(
            Case(
                "se_hc1", "异方差稳健标准误（HC1）", "标准误层",
                "聚类标准误在聚类数较少时可能偏大，改用 HC1 可检验推断是否依赖聚类假设。",
                alt,
            )
        )
    else:
        if entity:
            alt = base.model_copy(update={"se": "cluster", "cluster": entity})
            cases.append(
                Case(
                    "se_cluster", "个体层面聚类标准误", "标准误层",
                    "若个体内误差相关，普通稳健标准误会低估标准误，聚类后仍显著才更可信。",
                    alt,
                )
            )
        else:
            # 横截面没有个体标识：聚类列是空的，跑必然失败。
            # 与其在论文里留一条「估计失败」，不如在计划里说明为什么不做。
            skip("se_cluster", "个体层面聚类标准误", "横截面数据没有个体标识，无法按个体聚类；HC1 已覆盖异方差。")
    if entity and time and base.se == "cluster":
        alt = base.model_copy(update={"cluster": time})
        cases.append(
            Case(
                "se_cluster_time", "按时间维度聚类", "标准误层",
                "若同期截面误差相关（如共同宏观冲击），按个体聚类仍可能低估标准误。",
                alt,
            )
        )
    else:
        skip("se_cluster_time", "按时间维度聚类", "需要有「个体 + 时间」结构，且当前按个体聚类")

    # ---- 设定层
    controls = [c for c in base.x if c != core]
    if controls:
        alt = base.model_copy(update={"x": [core], "label": "仅核心变量"})
        cases.append(
            Case(
                "no_controls", "不纳入控制变量", "设定层",
                "若结论只在加控制后成立，说明结果可能是控制变量的函数；只放核心变量的版本应保持同向。",
                alt,
            )
        )
    else:
        skip("no_controls", "不纳入控制变量", "当前只有核心解释变量，没有可去掉的控制变量")
    if base.model == "panel_fe" and time and not base.time_effects:
        alt = base.model_copy(update={"time_effects": True})
        cases.append(
            Case(
                "time_fe", "加入时间固定效应", "设定层",
                "吸收共同时间冲击（政策、宏观周期），排除结果由整体时间趋势驱动。",
                alt,
            )
        )
    else:
        skip("time_fe", "加入时间固定效应", "只对固定效应模型有意义，且需要时间列、当前未开启时间效应")
    if base.model == "panel_fe" and entity:
        alt = base.model_copy(update={"model": "panel_re", "entity_effects": False, "se": "cluster", "cluster": entity})
        cases.append(
            Case(
                "re_spec", "随机效应设定", "设定层",
                "若个体效应与解释变量不相关，随机效应更有效；与固定效应结论一致说明结果不依赖估计方法。",
                alt,
            )
        )
    else:
        skip("re_spec", "随机效应设定", "只对固定效应模型有意义，且需要个体标识")
    if base.model in {"panel_fe", "panel_re", "panel_pooled"} and entity:
        alt = base.model_copy(update={"model": "panel_pooled", "entity_effects": False})
        cases.append(
            Case(
                "pooled", "混合 OLS（不控制个体效应）", "设定层",
                "故意去掉个体效应，用于展示遗漏个体异质性会把系数推向哪个方向。",
                alt,
                purpose="illustration",
            )
        )
    else:
        skip("pooled", "混合 OLS（不控制个体效应）", "只对面板模型有意义，且需要个体标识")

    # ---- 样本层
    num = _numeric_cols(base)
    try:
        w = _winsor(df, num)
        if not w.equals(df):
            cases.append(
                Case(
                    "winsor", "缩尾处理（1%/99%）", "样本层",
                    "金融数据尾部极值常驱动结果，缩尾后同向显著说明结论不是极端值造成的。",
                    base,
                    dataset_id=_derive(w, base, "winsor"),
                    note="对因变量与解释变量在 1%/99% 分位缩尾",
                )
            )
        else:
            skip("winsor", "缩尾处理（1%/99%）", "数据里没有需要缩尾的极端值，缩尾前后完全相同")
    except Exception:
        skip("winsor", "缩尾处理（1%/99%）", "缩尾处理失败，需要检查数值列")

    if time and time in df.columns:
        t = pd.to_numeric(df[time], errors="coerce")
        if t.notna().sum() > 10:
            med = t.median()
            for tag, name, mask in [
                ("late", "后段子样本", t > med),
                ("early", "前段子样本", t <= med),
            ]:
                sub = df[mask.fillna(False)]
                if len(sub) > max(30, len(df) * 0.2):
                    cases.append(
                        Case(
                            f"sub_{tag}", name, "样本层",
                            "把样本按时间中位数切成两段，检验结论是否只在某一时段成立（结构变化风险）。",
                            base,
                            dataset_id=_derive(sub, base, f"sub_{tag}"),
                        )
                    )
                else:
                    skip(f"sub_{tag}", name, "切分后样本量太小，估不出来")
        else:
            skip("sub_late", "后段子样本", "时间列有效取值太少")
            skip("sub_early", "前段子样本", "时间列有效取值太少")
    else:
        skip("sub_late", "后段子样本", "没有时间列，无法按时间切分")
        skip("sub_early", "前段子样本", "没有时间列，无法按时间切分")

    # ---- 度量层
    lag = _lagged(df, base, core)
    if lag is not None:
        lagged_df, col = lag
        alt = base.model_copy(update={"x": [col, *controls]})
        cases.append(
            Case(
                "lag_core", "核心解释变量滞后一期", "度量层",
                "缓解同期反向因果：若滞后值仍有解释力，说明结果不是当期反向调整造成的。",
                alt,
                dataset_id=_derive(lagged_df, base, "lag1"),
                note=f"新增变量 {col}",
            )
        )
    else:
        skip("lag_core", "核心解释变量滞后一期", "需要「个体 + 时间」结构，且每个个体至少两期")

    return cases


# ---------------------------------------------------------------- 教学任务
# 每类威胁给一道选择题：正确项 + 三个「看起来合理但不解决这个问题」的干扰项。
# 干扰项不是随便编的——都是学生真实会做的动作，所以解释才有的说。
_QUIZ: dict[str, dict] = {
    "标准误层": {
        "question": "当前设定的推断最容易被「误差的方差不是常数 / 个体内相关」破坏。你打算怎么处理？",
        "options": [
            ("删掉看起来异常的观测", False, "异常值影响的是系数本身，删样本改变的是研究总体；标准误的问题一点没解决。"),
            ("改用稳健或聚类标准误", True, "这两类问题只影响标准误的估计，系数估计仍然一致——换标准误就能修正推断，不用动模型。"),
            ("再多加几个控制变量", False, "加控制变量改的是设定，不是推断精度；加得不对还会引入坏控制。"),
            ("改成随机效应", False, "FE 与 RE 之争是设定问题，和标准误是两件事。"),
        ],
    },
    "设定层": {
        "question": "当前设定可能漏掉了某个同时影响 X 和 Y 的因素。你打算怎么处理？",
        "options": [
            ("把遗漏的那个维度显式控制住（如加入时间固定效应）", True, "遗漏变量要靠在设定里补上它，而不是靠调标准误或换样本。"),
            ("只改标准误，系数不动", False, "标准误不改变系数；如果系数本身有偏，换标准误只是把偏误估得更精确。"),
            ("反复换设定，直到核心变量显著", False, "这是 p-hacking。显著性不是选设定的标准，设定要由识别逻辑决定。"),
            ("删掉不显著的样本段", False, "按结果删样本会直接制造选择偏误，比原来的问题更严重。"),
        ],
    },
    "样本层": {
        "question": "结论可能由少数极端观测或某一段时期驱动。你打算怎么处理？",
        "options": [
            ("只保留结论成立的那段时期", False, "先看结果再挑样本，等于用数据选故事，结论无法复现。"),
            ("把异常值全部删掉", False, "金融数据的尾部往往就是真实信息；一律删掉会低估风险，也改变了研究总体。"),
            ("做缩尾 / 分时段子样本，看结论是否仍然成立", True, "缩尾保留观测但压缩极端值，分时段检验结构变化——两者都不改变研究总体。"),
            ("换成更复杂的模型", False, "换模型解决的是设定问题，不解决「结论是否由少数观测驱动」。"),
        ],
    },
    "度量层": {
        "question": "核心变量可能与因变量同期互相影响（反向因果）。你打算怎么处理？",
        "options": [
            ("加更多控制变量", False, "控制变量挡不住反向因果，反而可能引入新的内生性。"),
            ("用核心变量滞后一期", True, "滞后值在当期之前就已确定，不会被当期的 Y 反向影响——这是缓解同期反向因果最直接的做法。"),
            ("把样本扩到更多年份", False, "样本变大提高精度，但不改变因果方向的问题。"),
            ("改用混合 OLS", False, "去掉个体效应会让遗漏异质性重新进入，问题更严重。"),
        ],
    },
}

_THREAT_ORDER = ("标准误层", "设定层", "样本层", "度量层")


def teach(base: ModelSpec, df: pd.DataFrame, *, entity: str | None = None, time: str | None = None) -> dict:
    """把稳健性检验变成一道题：先判断当前威胁是什么，再选处理方式。

    题目本身来自 build() 的真实条件判断——所以「这道题」和「实际会跑的检验」永远一致，
    不会出现讲了 A、跑了 B。
    """
    skipped: list[dict] = []
    cases = build(base, df, entity=entity or base.entity, time=time or base.time, skipped=skipped)
    if not cases:
        return {"ok": False, "reason": "当前设定下没有可做的检验，先确认变量和模型", "skipped": skipped}

    present = {c.threat for c in cases}
    threat = next((t for t in _THREAT_ORDER if t in present), cases[0].threat)
    q = _QUIZ.get(threat)
    if q is None:
        return {"ok": False, "reason": f"「{threat}」还没有配套的教学题", "skipped": skipped}

    return {
        "ok": True,
        "threat": threat,
        "question": q["question"],
        "options": [
            {"index": i, "text": t, "correct": ok, "why": w} for i, (t, ok, w) in enumerate(q["options"])
        ],
        "cases": [
            {"key": c.key, "name": c.name, "rationale": c.rationale} for c in cases if c.threat == threat
        ],
        "all_threats": [t for t in _THREAT_ORDER if t in present],
        "skipped": skipped,
    }


def run_threat(
    base: ModelSpec,
    df: pd.DataFrame,
    threat: str,
    dataset_id: str,
    *,
    entity: str | None = None,
    time: str | None = None,
) -> dict:
    """把某类威胁对应的检验真跑一遍，回答「我这么处理，结论站得住吗」。"""
    from finmetrics.inproc import execute_inproc
    from finmetrics.registry import estimate

    cases = [c for c in build(base, df, entity=entity or base.entity, time=time or base.time) if c.threat == threat]
    if not cases:
        return {"ok": False, "reason": "这一类威胁当前数据做不了", "results": []}

    core = _core(base)
    base_res = estimate(df, base)
    rows = []
    for c in cases:
        rec = execute_inproc(c.dataset_id or dataset_id, c.spec)
        if rec.status != "ok" or rec.result is None:
            rows.append({"key": c.key, "name": c.name, "verdict": "跑不通", "coef": None, "p": None, "error": rec.error or ""})
            continue
        coef = next((p.coef for p in rec.result.params if p.name == core), None)
        pval = next((p.pvalue for p in rec.result.params if p.name == core), None)
        rows.append(
            {
                "key": c.key,
                "name": c.name,
                "verdict": judge(base_res, rec.result, core),
                "coef": round(coef, 4) if coef is not None else None,
                "p": round(pval, 4) if pval is not None else None,
                "run_id": rec.run_id,
            }
        )
    unstable = sum(1 for r in rows if r["verdict"] == "方向反转")
    return {
        "ok": True,
        "threat": threat,
        "core": core,
        "base_coef": round(next((p.coef for p in base_res.params if p.name == core), 0) or 0, 4),
        "results": rows,
        "unstable": unstable,
        "done": len(rows),
    }


def plan(base: ModelSpec, df: pd.DataFrame, *, entity: str | None = None, time: str | None = None) -> dict:
    """只出计划，不执行：每条检验针对什么威胁、为什么做、能不能做。

    目的是让学生在执行前就能回答「我为什么要跑这几条」，
    而不是跑完 9 次回归才知道自己在干什么。
    """
    skipped: list[dict] = []
    cases = build(base, df, entity=entity, time=time, skipped=skipped)
    return {
        "cases": [
            {
                "key": c.key,
                "name": c.name,
                "threat": c.threat,
                "rationale": c.rationale,
                "purpose": c.purpose,
                "note": c.note,
            }
            for c in cases
        ],
        "skipped": skipped,
        "n_estimates": len(cases),
        # 教学对照（如故意去掉个体效应）不计入稳健性判定，要单独标出来
        "n_illustration": sum(1 for c in cases if c.purpose != "robustness"),
    }


def judge(base: EstimateResult, alt: EstimateResult, core: str) -> str:
    b = next((p for p in base.params if p.name == core), None)
    a = next((p for p in alt.params if p.name == core), None)
    if b is None or a is None:
        return "无法判定"
    if b.coef == 0 or a.coef == 0:
        return "无法判定"
    same_sign = (b.coef > 0) == (a.coef > 0)
    if not same_sign:
        return "方向反转"
    if a.pvalue < 0.01:
        return "稳健（1% 显著）"
    if a.pvalue < 0.05:
        return "稳健（5% 显著）"
    if a.pvalue < 0.10:
        return "稳健（10% 显著）"
    return "方向一致但不再显著"


def summarize(results: list[CaseResult], base_coef: float | None) -> dict:
    """只把 purpose=robustness 的检验计入稳健性判定；
    教学对照项（如故意去掉固定效应的混合 OLS）单独列出，避免把"预期中的偏误"误报成"结论不稳"。"""
    rob = [r for r in results if r.purpose == "robustness"]
    ill = [r for r in results if r.purpose != "robustness"]
    ok = [r for r in rob if r.coef is not None]
    flips = [r for r in ok if r.verdict == "方向反转"]
    weak = [r for r in ok if r.verdict == "方向一致但不再显著"]
    failed = [r for r in rob if r.status != "ok"]
    coefs = [r.coef for r in ok if r.coef is not None]
    return {
        "n_cases": len(rob),
        "n_ok": len(ok),
        "n_failed": len(failed),
        "n_flip": len(flips),
        "n_weak": len(weak),
        "n_robust": len([r for r in ok if r.verdict.startswith("稳健")]),
        "coef_min": round(min(coefs), 4) if coefs else None,
        "coef_max": round(max(coefs), 4) if coefs else None,
        "base_coef": round(base_coef, 4) if base_coef is not None else None,
        "flip_cases": [r.name for r in flips],
        "weak_cases": [r.name for r in weak],
        "failed_cases": [r.name for r in failed],
        "illustrations": [
            {"name": r.name, "coef": round(r.coef, 4) if r.coef is not None else None, "p": round(r.pvalue, 4) if r.pvalue is not None else None}
            for r in ill
        ],
        "overall": (
            "结论不稳定：存在方向反转的检验，不能作为主要发现报告。"
            if flips
            else "结论基本稳健，但有检验不再显著，需在文中如实说明。"
            if weak
            else f"已完成的 {len(ok)} 项检验方向与显著性一致；另有 {len(failed)} 项未能估计，稳健性判断只覆盖成功完成的检验。"
            if ok and failed
            else "各检验方向与显著性一致，结论稳健。"
            if ok
            else "没有可用的检验结果。"
        ),
    }
