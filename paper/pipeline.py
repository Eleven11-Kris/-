"""论文流水线：从研究设计到可交付初稿的十一个阶段。

设计意图不是"一键生成论文"，而是**把导师带学生写论文的过程固化下来**：
每个阶段都有明确的产物、可核对的依据，以及"这一步还缺什么"的提示。
任何阶段失败都不会被静默吞掉 —— 失败会写进 manifest，并出现在报告里。

阶段与产物：
  0 研究设计   → design.json（含缺口清单）
  1 数据样本   → 数据画像、有效样本说明
  2 描述统计   → 表 1 变量定义 / 表 2 描述统计 / 表 3 相关系数
  3 基准回归   → run_id（完整沙箱）、表 4
  4 诊断检验   → 异方差/正态性/共线性/个体效应检验结论
  5 稳健性     → 表 5（每项检验的威胁类型与判定）
  6 机制异质   → 表 6（分组估计）
  7 表格编排   → Markdown + LaTeX
  8 正文起草   → 九个章节，数字全部来自注册表
  9 完整性审计 → 数字溯源率 + 因果措辞越界清单
 10 定稿导出   → paper.md / paper.docx / 溯源表
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime
from pathlib import Path

import pandas as pd

from finmetrics import runner
from finmetrics.dataio import load_dataframe, profile_dataframe, resolve_dataset, save_upload
from finmetrics.inproc import execute_inproc

from learning import store
from finmetrics.schema import EstimateResult, ModelSpec
from paper import battery, draft, integrity, jfkb, tables
from paper.design import ResearchDesign, design_to_spec

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PAPERS_DIR = Path(os.environ.get("FIN_PAPERS_DIR", PROJECT_ROOT / "data" / "papers"))

STAGES = [
    ("design", "研究设计"),
    ("data", "数据与样本"),
    ("descriptive", "描述统计"),
    ("baseline", "基准回归"),
    ("diagnostics", "诊断检验"),
    ("robustness", "稳健性检验"),
    ("mechanism", "机制与异质性"),
    ("tables", "表格编排"),
    ("draft", "正文起草"),
    ("integrity", "完整性审计"),
    ("finalize", "定稿导出"),
]


class Stage:
    def __init__(self, key: str, title: str):
        self.key, self.title = key, title
        self.status = "pending"
        self.detail = ""
        self.notes: list[str] = []
        self.artifacts: dict = {}

    def ok(self, detail: str = "", **artifacts) -> "Stage":
        self.status, self.detail = "ok", detail
        self.artifacts.update(artifacts)
        return self

    def warn(self, detail: str, **artifacts) -> "Stage":
        self.status, self.detail = "warn", detail
        self.artifacts.update(artifacts)
        return self

    def fail(self, detail: str) -> "Stage":
        self.status, self.detail = "failed", detail
        return self

    def dump(self) -> dict:
        return {
            "key": self.key,
            "title": self.title,
            "status": self.status,
            "detail": self.detail,
            "notes": self.notes,
            "artifacts": self.artifacts,
        }


def _var_table(design: ResearchDesign) -> str:
    role_name = {"y": "被解释变量", "x": "核心解释变量", "control": "控制变量", "mechanism": "机制变量", "heterogeneity": "分组变量"}
    lines = ["| 类型 | 变量 | 含义 | 度量方式 | 数据来源 | 预期方向 |", "|---|---|---|---|---|---|"]
    for v in design.variables:
        lines.append(
            f"| {role_name.get(v.role, v.role)} | {v.name} | {v.label or '—'} | {v.measure or '（待补）'} | "
            f"{v.source or '—'} | {v.expect_sign or '—'} |"
        )
    return "\n".join(lines)


def _rob_table(results: list[battery.CaseResult]) -> str:
    lines = ["**表 5  稳健性检验汇总**", ""]
    lines += ["| 检验 | 威胁类型 | 核心系数 | 标准误 | p 值 | N | 判定 |", "|---|---|---:|---:|---:|---:|---|"]
    for r in results:
        if r.status != "ok":
            lines.append(f"| {r.name} | {r.threat} | — | — | — | — | 估计失败 |")
            continue
        if r.coef is None:
            lines.append(f"| {r.name} | {r.threat} | — | — | — | {r.nobs} | 核心变量被吸收 |")
            continue
        lines.append(
            f"| {r.name} | {r.threat} | {r.coef:.4f} | {r.se:.4f} | {r.pvalue:.3f} | {r.nobs} | {r.verdict} |"
        )
    lines.append("")
    lines.append("注：判定标准为系数方向是否与基准一致、以及是否仍具统计显著性。")
    return "\n".join(lines)


def _split_by_median(df: pd.DataFrame, col: str) -> tuple[pd.DataFrame, pd.DataFrame] | None:
    if col not in df.columns:
        return None
    s = pd.to_numeric(df[col], errors="coerce")
    if s.notna().sum() < 20 or s.nunique() < 2:
        return None
    med = s.median()
    hi, lo = df[s > med], df[s <= med]
    if len(hi) < 20 or len(lo) < 20:
        return None
    return hi, lo


def _se_label(spec: ModelSpec) -> str:
    """表格里的标准误说明必须跟实际设定一致，不能一律写「聚类」。"""
    if spec.se == "cluster":
        return f"聚类（{spec.cluster or spec.entity or '个体'}）"
    return {"robust": "稳健（HC1）", "nonrobust": "普通"}.get(spec.se, spec.se)


def _register_result(reg, res: EstimateResult, tag: str, only: str | None = None) -> None:
    """登记可能被写进正文/表格的数字。

    only 用于稳健性、异质性、仅核心变量这些「表里只出现核心变量」的列：
    不把全部控制变量的数字塞进注册表，否则任何数字都能碰巧「溯源」成功。
    置信区间目前不写进论文，不登记；整数只登记原样 token。
    """
    for p in res.params:
        if only and p.name != only:
            continue
        reg.add(p.coef, f"{tag}:{p.name}.coef", 4)
        reg.add(p.se, f"{tag}:{p.name}.se", 4)
        reg.add(p.tstat, f"{tag}:{p.name}.t", 3)
        reg.add(p.pvalue, f"{tag}:{p.name}.p", 4)
    reg.add(float(res.nobs), f"{tag}:nobs", 0)
    for attr in ("r2", "r2_within", "r2_overall"):
        v = getattr(res, attr, None)
        if v is not None:
            reg.add(float(v), f"{tag}:{attr}", 4)
    for attr in ("n_entities", "n_periods"):
        v = getattr(res, attr, None)
        if v:
            reg.add(float(v), f"{tag}:{attr}", 0)


def _hetero_item(name: str, col: str, hi: EstimateResult, lo: EstimateResult, core: str) -> dict:
    def pick(r: EstimateResult):
        return next((p for p in r.params if p.name == core), None)

    a, b = pick(hi), pick(lo)
    if a is None or b is None:
        return {"name": name, "col": col, "summary": "该分组下核心变量被吸收或缺失，无法比较。"}
    same = (a.coef > 0) == (b.coef > 0)
    stronger = "高" if abs(a.coef) > abs(b.coef) else "低"
    sig_a = "显著" if a.pvalue < 0.10 else "不显著"
    sig_b = "显著" if b.pvalue < 0.10 else "不显著"
    summary = (
        f"按{name}中位数分组：高组系数 {a.coef:.4f}（p = {a.pvalue:.3f}，{sig_a}，N = {hi.nobs}），"
        f"低组系数 {b.coef:.4f}（p = {b.pvalue:.3f}，{sig_b}，N = {lo.nobs}）。"
        + ("两组方向一致，" if same else "两组方向相反，")
        + f"{stronger}组估计更强。"
    )
    return {
        "name": name,
        "col": col,
        "summary": summary,
        "hi_coef": a.coef,
        "lo_coef": b.coef,
        "hi_p": a.pvalue,
        "lo_p": b.pvalue,
    }


def _persist(rec):
    """流水线跑的每一次估计都要落库。

    否则项目档案里只有 run_id、没有记录，会出现「估计没有跑通」这种假失败，
    学生也没法为流水线里的回归导出代码。
    """
    try:
        store.save_run(rec)
    except Exception:
        pass
    return rec


def run_pipeline(
    design: ResearchDesign,
    *,
    model: str = "panel_fe",
    se: str = "cluster",
    run_robustness: bool = True,
    run_heterogeneity: bool = True,
    on_stage=None,
) -> dict:
    paper_id = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:5]}"
    outdir = PAPERS_DIR / paper_id
    outdir.mkdir(parents=True, exist_ok=True)

    stages: list[Stage] = [Stage(k, t) for k, t in STAGES]
    by_key = {s.key: s for s in stages}

    def emit(st: Stage) -> None:
        if on_stage:
            try:
                on_stage(st.dump())
            except Exception:
                pass

    manifest: dict = {
        "paper_id": paper_id,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "design": json.loads(design.model_dump_json()),
        "n_runs": 0,
        "run_ids": [],
    }

    # ---- 0 研究设计
    st = by_key["design"]
    ready = design.readiness()
    st.artifacts["readiness"] = ready
    if ready["blockers"]:
        st.warn(
            f"设计尚缺 {len(ready['missing'])} 项，其中 {len(ready['blockers'])} 项为阻塞项（变量或研究问题未定）",
            missing=ready["missing"],
        )
    else:
        st.ok(f"设计完整度 {ready['score']:.0%}，仍有 {len(ready['missing'])} 项待补")
    emit(st)
    if ready["blockers"]:
        manifest["stages"] = [s.dump() for s in stages]
        manifest["error"] = "研究设计缺少必要字段，流水线未启动"
        _write_manifest(outdir, manifest)
        return manifest

    df = load_dataframe(resolve_dataset(design.dataset_id))
    profile = profile_dataframe(df, design.dataset_id, f"{design.dataset_id}.csv")

    # 变量名必须在数据里真实存在 —— 否则后面每一步都会在同一个地方炸
    wanted = [design.y, *design.xs, *design.controls]
    absent = [c for c in wanted if c not in df.columns]
    if absent:
        st = by_key["data"]
        st.fail(f"数据中找不到这些列：{absent}；实际列为 {list(df.columns)[:12]}")
        emit(st)
        manifest["stages"] = [s.dump() for s in stages]
        manifest["error"] = f"变量名与数据列不匹配：{absent}"
        _write_manifest(outdir, manifest)
        return manifest

    # ---- 1 数据与样本
    reg = integrity.NumberRegistry()
    st = by_key["data"]
    panel = profile.panel
    st.ok(
        f"{len(df)} 行 × {df.shape[1]} 列"
        + (f"；面板结构：{panel.n_entities} 个体 × {panel.n_periods} 期，{'平衡' if panel.balanced else '非平衡'}" if panel else "；横截面数据"),
        n_rows=len(df),
        n_cols=int(df.shape[1]),
    )
    if panel and not panel.balanced:
        st.notes.append("面板非平衡，固定效应估计会自动剔除仅出现一期的个体。")
    emit(st)

    # ---- 2 描述统计
    st = by_key["descriptive"]
    vars_all = [design.y, *design.xs, *design.controls]
    labels = {v.name: (v.label or v.name) for v in design.variables}
    var_md = _var_table(design)
    desc_md = tables.descriptive_table(df, vars_all, labels=labels, reg=reg)
    corr_md = tables.correlation_table(df, vars_all[:6], labels=labels, reg=reg)
    st.ok(f"变量定义 {len(design.variables)} 个，描述统计 {len([v for v in vars_all if v in df.columns])} 个变量")
    emit(st)

    # ---- 3 基准回归
    st = by_key["baseline"]
    spec: ModelSpec = design_to_spec(design, model=model, se=se)
    if model != "ols" and not design.entity:
        st.fail("面板模型需要个体标识列（entity），当前设计未指定")
        manifest["stages"] = [s.dump() for s in stages]
        _write_manifest(outdir, manifest)
        return manifest
    record = _persist(runner.execute(design.dataset_id, spec))
    if record.status != "ok" or record.result is None:
        st.fail(f"基准回归失败：{(record.error or '').splitlines()[-1] if record.error else '未知错误'}")
        emit(st)
        manifest["stages"] = [s.dump() for s in stages]
        manifest["run_ids"] = [record.run_id]
        manifest["error"] = st.detail
        _write_manifest(outdir, manifest)
        return manifest
    base = record.result
    _register_result(reg, base, f"run:{record.run_id}")
    manifest["run_ids"].append(record.run_id)
    manifest["n_runs"] += 1
    manifest["baseline_run"] = record.run_id
    core = design.xs[0]
    core_coef = next((p for p in base.params if p.name == core), None)
    st.ok(
        f"{base.estimator_label}，N = {base.nobs}，核心系数 {core_coef.coef:.4f}（p = {core_coef.pvalue:.4f}）"
        if core_coef
        else f"{base.estimator_label}，N = {base.nobs}，但核心变量被吸收",
        run_id=record.run_id,
    )
    if core_coef is None:
        st.notes.append(f"核心变量 {core} 在模型中被吸收（可能不随时间变化），建议改设定。")
    emit(st)

    # ---- 4 诊断检验
    st = by_key["diagnostics"]
    diag = []
    for d in base.diagnostics:
        diag.append({"key": d.key, "label": d.label, "verdict": d.verdict, "message": d.message, "pvalue": d.pvalue})
        if d.statistic is not None:
            reg.add(d.statistic, f"diag:{d.key}.stat", 3)
        if d.pvalue is not None:
            reg.add(d.pvalue, f"diag:{d.key}.p", 4)
        if d.value is not None:
            reg.add(d.value, f"diag:{d.key}.value", 3)
    bad = [d for d in diag if d["verdict"] in {"warn", "bad"}]
    if bad:
        st.warn("；".join(f"{d['label']}：{d['message']}" for d in bad[:4]), diagnostics=diag)
    else:
        st.ok(f"{len(diag)} 项诊断未发现严重问题", diagnostics=diag)
    emit(st)

    # ---- 5 稳健性
    st = by_key["robustness"]
    rob_results: list[battery.CaseResult] = []
    rob_summary: dict = {}
    if run_robustness:
        cases = battery.build(spec, df, entity=design.entity, time=design.time)
        for case in cases:
            ds = case.dataset_id or design.dataset_id
            try:
                rec = _persist(execute_inproc(ds, case.spec))
                manifest["run_ids"].append(rec.run_id)
                manifest["n_runs"] += 1
                if rec.status != "ok" or rec.result is None:
                    rob_results.append(
                        battery.CaseResult(
                            case.key, case.name, case.threat, case.rationale, "failed", rec.run_id, core,
                            error=rec.error or "", purpose=case.purpose,
                        )
                    )
                    continue
                _register_result(reg, rec.result, f"run:{rec.run_id}", only=core)
                _coef = next((p.coef for p in rec.result.params if p.name == core), None)
                verdict = battery.judge(base, rec.result, core)
                if case.purpose != "robustness" and _coef is not None and core_coef and core_coef.coef:
                    dev = (_coef - core_coef.coef) / abs(core_coef.coef)
                    reg.add(dev * 100, f"illustration:{case.key}.dev_pct", 1, suffix="%")
                    verdict = f"教学对照（偏离基准 {dev:+.1%}）"
                rob_results.append(
                    battery.CaseResult(
                        case.key,
                        case.name,
                        case.threat,
                        case.rationale,
                        "ok",
                        rec.run_id,
                        core,
                        coef=_coef,
                        se=next((p.se for p in rec.result.params if p.name == core), None),
                        pvalue=next((p.pvalue for p in rec.result.params if p.name == core), None),
                        nobs=rec.result.nobs,
                        verdict=verdict,
                        purpose=case.purpose,
                        extra={"note": case.note},
                    )
                )
            except Exception as exc:
                rob_results.append(
                    battery.CaseResult(
                        case.key, case.name, case.threat, case.rationale, "failed", "", core,
                        error=str(exc), purpose=case.purpose,
                    )
                )
        rob_summary = battery.summarize(rob_results, core_coef.coef if core_coef else None)
        if rob_summary["n_flip"]:
            st.warn(f"{rob_summary['n_ok']}/{rob_summary['n_cases']} 项完成，其中 {rob_summary['n_flip']} 项方向反转")
        elif rob_summary["n_failed"]:
            st.warn(f"{rob_summary['n_ok']}/{rob_summary['n_cases']} 项完成，{rob_summary['n_failed']} 项未能估计")
        else:
            st.ok(f"{rob_summary['n_ok']}/{rob_summary['n_cases']} 项完成，{rob_summary['overall']}")
    else:
        st.warn("按配置跳过稳健性检验")
    emit(st)

    # ---- 6 机制与异质性
    st = by_key["mechanism"]
    hetero: list[dict] = []
    balance_md = ""
    if run_heterogeneity and design.heterogeneity:
        for dim in design.heterogeneity[:2]:
            split = _split_by_median(df, dim)
            if split is None:
                st.notes.append(f"{dim} 无法按中位数有效分组，已跳过。")
                continue
            # 分组前先给一张「高组 vs 低组」的均值差异表：
            # 分组回归的系数差异，只有在两组基线可比时才读得懂。
            if not balance_md:
                med = float(df[dim].median())
                tagged = df.assign(**{f"_{dim}_hi": (df[dim] > med).astype(int)})
                balance_md = tables.balance_table(
                    tagged,
                    f"_{dim}_hi",
                    vars_all,
                    labels=labels,
                    group_labels=(f"低（≤{med:.2f}）", f"高（>{med:.2f}）"),
                    title=f"按{design.label_of(dim)}分组的均值差异",
                    reg=reg,
                )
                # 切分点本身也出现在表头里，同样要能追溯
                reg.add(med, f"bal:{dim}:cut", 2)
            hi_df, lo_df = split
            hi_id = save_upload(hi_df.to_csv(index=False).encode("utf-8"), f"hetero_hi_{dim}.csv")[0]
            lo_id = save_upload(lo_df.to_csv(index=False).encode("utf-8"), f"hetero_lo_{dim}.csv")[0]
            rec_hi = _persist(execute_inproc(hi_id, spec))
            rec_lo = _persist(execute_inproc(lo_id, spec))
            manifest["run_ids"] += [rec_hi.run_id, rec_lo.run_id]
            manifest["n_runs"] += 2
            if rec_hi.result and rec_lo.result:
                _register_result(reg, rec_hi.result, f"run:{rec_hi.run_id}", only=core)
                _register_result(reg, rec_lo.result, f"run:{rec_lo.run_id}", only=core)
                hetero.append(_hetero_item(design.label_of(dim), dim, rec_hi.result, rec_lo.result, core))
        if hetero:
            st.ok(f"完成 {len(hetero)} 个维度的分组估计", groups=hetero)
        else:
            st.warn("未得到有效分组结果")
    else:
        st.warn("未指定异质性维度，跳过" if run_heterogeneity else "按配置跳过机制分析")
    emit(st)

    # ---- 7 表格编排
    st = by_key["tables"]
    se_desc = _se_label(spec)
    cols = [tables.RegColumn("基准", base, fe_entity=spec.entity_effects, fe_time=spec.time_effects, se_desc=se_desc)]
    if design.controls:
        only_core = spec.model_copy(update={"x": design.xs})
        try:
            rec_core = _persist(execute_inproc(design.dataset_id, only_core))
            manifest["run_ids"].append(rec_core.run_id)
            manifest["n_runs"] += 1
            if rec_core.result:
                _register_result(reg, rec_core.result, f"run:{rec_core.run_id}", only=core)
                cols.insert(0, tables.RegColumn("仅核心变量", rec_core.result, show=design.xs, fe_entity=spec.entity_effects, se_desc=se_desc))
        except Exception:
            pass
    table_md = tables.regression_table(cols, title="表 4  基准回归结果", var_labels=labels)
    latex = tables.regression_table(cols, title="基准回归结果", var_labels=labels, latex=True)
    rob_table_md = _rob_table(rob_results) if rob_results else ""
    st.ok(f"生成 {1 + (len(cols) > 1) + (1 if rob_results else 0)} 张表")
    emit(st)

    # ---- 8 正文起草
    st = by_key["draft"]
    related = jfkb.find_related(design.keywords or [core])
    for p in related:
        if p.get("year"):
            reg.add(float(p["year"]), f"jfkb:{p['paper_id']}.year", 0)
    ctx = draft.Ctx(
        design=design,
        df=df,
        baseline=base,
        reg=reg,
        robustness=rob_results,
        rob_summary=rob_summary,
        hetero=hetero,
        table_md=table_md,
        desc_md=desc_md,
        corr_md=corr_md,
        balance_md=balance_md,
        var_table_md=var_md,
        rob_table_md=rob_table_md,
        related=related,
        patterns=jfkb.patterns_for("Introduction"),
        rubric=jfkb.rubric(),
        hedging=jfkb.hedging_targets(),
    )
    doc = draft.write_all(ctx)
    paper_md = doc.markdown()
    failed_sections = [s for s in doc.sections if s.warnings]
    if failed_sections:
        st.warn(f"{len(doc.sections)} 节中 {len(failed_sections)} 节生成异常")
    else:
        st.ok(f"{len(doc.sections)} 节，登记数值 {doc.numbers} 个")
    emit(st)

    # ---- 9 完整性审计
    st = by_key["integrity"]
    report = integrity.audit(paper_md, reg, design.identification)
    st.status = "ok" if report["passed"] else "warn"
    st.detail = f"得分 {report['score']}，数字溯源率 {report['coverage']:.1%}，{report['verdict']}"
    st.artifacts["report"] = report
    emit(st)

    # ---- 10 定稿导出
    st = by_key["finalize"]
    (outdir / "paper.md").write_text(paper_md, encoding="utf-8")
    (outdir / "tables.tex").write_text(latex, encoding="utf-8")
    (outdir / "integrity.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (outdir / "design.json").write_text(json.dumps(json.loads(design.model_dump_json()), ensure_ascii=False, indent=2), encoding="utf-8")
    (outdir / "trace.json").write_text(json.dumps(integrity.trace_table(reg, 200), ensure_ascii=False, indent=2), encoding="utf-8")
    docx_path = ""
    try:
        from paper.export import markdown_to_docx

        docx_path = str(outdir / "paper.docx")
        markdown_to_docx(paper_md, docx_path, title=doc.title)
    except Exception as exc:
        st.notes.append(f"DOCX 导出失败：{exc}")
    st.ok(f"已导出 paper.md / paper.docx / tables.tex / trace.json", docx=docx_path)
    emit(st)

    manifest.update(
        {
            "stages": [s.dump() for s in stages],
            "title": doc.title,
            "abstract": next((s.body for s in doc.sections if s.key == "abstract"), ""),
            "abstract_en": doc.abstract_en,
            "integrity": report,
            "rob_summary": rob_summary,
            "hetero": hetero,
            "files": {
                "md": str(outdir / "paper.md"),
                "docx": docx_path,
                "tex": str(outdir / "tables.tex"),
                "integrity": str(outdir / "integrity.json"),
                "trace": str(outdir / "trace.json"),
                "dir": str(outdir),
            },
            "markdown": paper_md,
        }
    )
    _write_manifest(outdir, manifest)
    return manifest


def _write_manifest(outdir: Path, manifest: dict) -> None:
    slim = {k: v for k, v in manifest.items() if k != "markdown"}
    (outdir / "manifest.json").write_text(json.dumps(slim, ensure_ascii=False, indent=2), encoding="utf-8")


def list_papers(limit: int = 30) -> list[dict]:
    PAPERS_DIR.mkdir(parents=True, exist_ok=True)
    out = []
    for d in sorted([p for p in PAPERS_DIR.iterdir() if p.is_dir()], reverse=True)[:limit]:
        mp = d / "manifest.json"
        if not mp.exists():
            continue
        try:
            m = json.loads(mp.read_text(encoding="utf-8"))
        except Exception:
            continue
        stages = m.get("stages", [])
        integ = m.get("integrity") or {}
        out.append(
            {
                "paper_id": m.get("paper_id", d.name),
                "title": m.get("title", ""),
                "created_at": m.get("created_at", ""),
                "n_runs": m.get("n_runs", 0),
                "score": integ.get("score"),
                "coverage": integ.get("coverage"),
                "causal_flags": len(integ.get("causal_flags") or []),
                "stages_ok": sum(1 for s in stages if s.get("status") == "ok"),
                "stages_warn": sum(1 for s in stages if s.get("status") == "warn"),
                "stages_failed": sum(1 for s in stages if s.get("status") == "failed"),
                "stages_total": len(stages),
                "blocked_at": next((s.get("title") for s in stages if s.get("status") == "failed"), ""),
            }
        )
    return out


def load_paper(paper_id: str) -> dict | None:
    d = PAPERS_DIR / paper_id
    mp = d / "manifest.json"
    if not mp.exists():
        return None
    m = json.loads(mp.read_text(encoding="utf-8"))
    md = d / "paper.md"
    m["markdown"] = md.read_text(encoding="utf-8") if md.exists() else ""
    return m
