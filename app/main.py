"""FastAPI 应用：把计量引擎和教学链暴露成一个可用的产品界面。"""

from __future__ import annotations

import io
import json
import os
import zipfile
from urllib.parse import quote
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.auth import AccessPasswordMiddleware
from finmetrics import audit as data_audit
from finmetrics import derive, describe
from finmetrics import effects
from finmetrics import eligibility, lineage, research
from finmetrics import merge as datamerge
from finmetrics import compare as model_compare
from finmetrics.inproc import RUNS_DIR
from finmetrics import planner, precheck, registry, roles as rolemod, runner
from finmetrics.dataio import load_dataframe, profile_dataframe, resolve_dataset, save_upload
from finmetrics.sampledata import ensure_samples
from finmetrics.schema import ModelSpec
from learning import store
from paper import battery, jfkb
from paper import pipeline as paper_pipeline
from paper.design import ResearchDesign
from paper.design import prefill as design_prefill
import workspace
from tutor import chain, data_plan as planmod, judgement, knowledge, llm, materials, misconceptions, practice, problems, variable_advice

BASE = Path(__file__).resolve().parent
STATIC = BASE / "static"

app = FastAPI(title="金融计量导师 Agent", version="1.0.0")
app.add_middleware(
    AccessPasswordMiddleware,
    password=os.environ.get("FIN_ACCESS_PASSWORD", "").strip(),
)
app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")


@app.on_event("startup")
def _startup() -> None:
    store.init_db()
    ensure_samples()


@app.get("/")
def index() -> Response:
    """首页。静态资源带 mtime 版本号：改完 JS/CSS 刷新就生效，
    不会出现「代码改了、页面还是老样子」这种最难查的问题。"""
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    for name in ("app.js", "style.css"):
        stamp = int((STATIC / name).stat().st_mtime)
        html = html.replace(f"/static/{name}", f"/static/{name}?v={stamp}")
    return Response(html, media_type="text/html")


@app.get("/api/health")
def health() -> dict:
    return {
        "ok": True,
        "llm": llm.status(),
        "tools": len(registry.TOOLS),
        "concepts": len(knowledge.CONCEPTS),
        "misconceptions": len(misconceptions.MISCONCEPTIONS),
    }


def _todos(latest: dict | None, latest_success: dict | None, projects: dict, due: int) -> list[dict]:
    """概览页顶部「当前最值得处理」。只给能立刻动手的，最多三条。

    学生容易被「成功运行 16 次」「审计 100 分」误导，以为快做完了。
    这里只回答一个问题：现在先修什么。
    """
    out: list[dict] = []
    if latest and latest["status"] != "ok":
        out.append(
            {
                "level": "error",
                "label": "上次估计没有跑通",
                "hint": "去计量页看失败诊断：发生了什么、为什么、怎么修",
                "view": "model",
            }
        )
    for d in (latest_success or {}).get("diag", []):
        # 学生要的是「现在做什么」，不是诊断的技术描述
        out.append({"level": "warn", "label": d["label"], "hint": d.get("fix") or d["message"][:70], "view": "model"})

    active = next((p for p in projects.get("items", []) if not p["stage"]["complete"]), None)
    if active:
        st = active["stage"]
        what = {
            "pending": f"等你确认「{st['next']}」",
            "recheck": f"「{st['next']}」需要重新检查",
        }.get(st.get("next_status"), f"停在{st['next']}")
        out.append(
            {
                "level": "warn" if st.get("next_status") == "recheck" else "info",
                "label": f"项目「{active['title']}」{what}",
                "hint": st["next_hint"],
                "view": st["next_view"] or "paper",
            }
        )
    if due:
        out.append(
            {"level": "info", "label": f"{due} 个知识点到期该复习", "hint": "按间隔重复排的，拖得越久忘得越多", "view": "practice"}
        )
    return out[:3]


@app.get("/api/dashboard")
def dashboard() -> dict:
    """概览页数据：全部来自真实记录，没有占位数字。"""
    datasets = store.list_datasets()
    runs = store.list_runs(limit=10000)
    papers = paper_pipeline.list_papers(limit=50)
    prof = store.profile_summary()

    latest = None
    latest_success = None
    for row_meta in runs[:20]:
        row = store.get_run(row_meta["run_id"])
        if latest is None:
            latest = {
                "run_id": row_meta["run_id"],
                "status": row_meta["status"],
                "created_at": row_meta["created_at"],
                "dataset_id": row_meta["dataset_id"],
                "error": (row["result"] is None) if row else True,
                "spec": json.loads(row["spec"].model_dump_json()) if row else None,
            }
        if latest_success is None and row and row["result"]:
            res = row["result"]
            core = next(
                (p for p in res.params if p.name.lower() not in {"const", "intercept"}),
                None,
            )
            latest_success = {
                "run_id": row_meta["run_id"],
                "estimator": res.estimator_label,
                "nobs": res.nobs,
                "core_var": core.name if core else "",
                "core_coef": round(core.coef, 4) if core else None,
                "core_p": round(core.pvalue, 4) if core else None,
                "created_at": row_meta["created_at"],
                "sample_filter": res.sample_filter,
                "diag": [
                    {"label": d.label, "verdict": d.verdict, "message": d.message, "fix": d.fix}
                    for d in res.diagnostics
                    if d.verdict in {"warn", "bad"}
                ][:3],
            }
        if latest is not None and latest_success is not None:
            break

    projects = workspace.summary()
    due = len(store.due_reviews(50))
    return {
        "todos": _todos(latest, latest_success, projects, due),
        "datasets": {"count": len(datasets), "items": datasets[:5]},
        "runs": {
            "count": len(runs),
            "items": runs[:6],
            "latest": latest,
            "latest_success": latest_success,
            "failed": sum(1 for r in runs if r["status"] != "ok"),
        },
        "papers": {"count": len(papers), "items": papers[:5]},
        "projects": projects,
        "learning": {
            "topics": prof["topics"][:5],
            "misconceptions": prof["misconceptions"][:5],
            "mis_hits": sum(m["hits"] for m in prof["misconceptions"]),
            "weak": len(prof["weak_topics"]),
            "due": len(store.due_reviews(50)),
        },
        "llm": llm.status(),
    }


@app.get("/api/tools")
def tools() -> list[dict]:
    return registry.available_tools()


class UploadOut(BaseModel):
    dataset_id: str
    filename: str
    profile: dict


@app.post("/api/datasets", response_model=UploadOut)
def upload_dataset(file: UploadFile = File(...), project_id: str = Form("")) -> UploadOut:
    raw = file.file.read()
    if not raw:
        raise HTTPException(400, "文件为空")
    try:
        dataset_id, path = save_upload(raw, file.filename or "data.csv")
        df = load_dataframe(path)
        profile = profile_dataframe(df, dataset_id, file.filename or "data.csv")
    except Exception as exc:
        raise HTTPException(400, f"读取失败：{exc}") from exc
    store.save_dataset(profile)
    # 在项目里上传的文件直接归属该项目；没有项目就留在全局，之后可以「从已有数据中添加」
    if project_id:
        workspace.attach_dataset(project_id, dataset_id)
    return UploadOut(dataset_id=dataset_id, filename=profile.filename, profile=json.loads(profile.model_dump_json()))


@app.get("/api/datasets")
def datasets() -> list[dict]:
    return store.list_datasets()


@app.post("/api/datasets/sample")
def load_sample(name: str = "firm_panel") -> dict:
    files = ensure_samples()
    path = files.get(name)
    if path is None or not path.exists():
        raise HTTPException(404, f"没有示例数据 {name}")
    dataset_id, saved = save_upload(path.read_bytes(), path.name)
    df = load_dataframe(saved)
    profile = profile_dataframe(df, dataset_id, path.name)
    store.save_dataset(profile)
    return json.loads(profile.model_dump_json())


@app.get("/api/datasets/{dataset_id}/profile")
def dataset_profile(dataset_id: str) -> dict:
    prof = store.get_profile(dataset_id)
    if prof is None:
        raise HTTPException(404, "数据集不存在")
    # 打开画像就算「用过一次」：列表按最近使用排序
    store.touch_dataset(dataset_id)
    return json.loads(prof.model_dump_json())


class DatasetPatch(BaseModel):
    display_name: str | None = None
    archived: bool | None = None


@app.patch("/api/datasets/{dataset_id}")
def dataset_patch(dataset_id: str, payload: DatasetPatch) -> dict:
    """重命名或归档。归档是软删除，数据文件不动，可以恢复。"""
    row = store.patch_dataset(dataset_id, **payload.model_dump(exclude_none=True))
    if row is None:
        raise HTTPException(404, "数据集不存在")
    return row


@app.get("/api/datasets/trash")
def dataset_trash() -> list[dict]:
    return [d for d in store.list_datasets(include_archived=True) if d["archived"]]


@app.get("/api/datasets/{dataset_id}/preview")
def dataset_preview(dataset_id: str, rows: int = 30) -> dict:
    try:
        df = load_dataframe(resolve_dataset(dataset_id))
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    head = df.head(max(1, min(rows, 200))).copy()
    for col in head.columns:
        head[col] = head[col].astype(object).where(head[col].notna(), None)
    return {
        "columns": [str(c) for c in df.columns],
        "dtypes": {str(c): str(df[c].dtype) for c in df.columns},
        "rows": head.astype(object).values.tolist(),
        "total": int(len(df)),
    }


class PlanIn(BaseModel):
    dataset_id: str
    y: str
    x: list[str]


@app.post("/api/analysis/plan")
def analysis_plan(payload: PlanIn) -> dict:
    try:
        df = load_dataframe(resolve_dataset(payload.dataset_id))
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    prof = store.get_profile(payload.dataset_id)
    plan = planner.recommend(df, payload.y, payload.x, panel=prof.panel if prof else None, profile=prof)
    return json.loads(plan.model_dump_json())


class RunIn(BaseModel):
    dataset_id: str
    spec: ModelSpec
    project_id: str | None = None   # 挂了项目就自动进研究档案


@app.post("/api/analysis/precheck")
def analysis_precheck(payload: RunIn) -> dict:
    """运行前预检查：结构性错误挡在估计之前。"""
    try:
        df = load_dataframe(resolve_dataset(payload.dataset_id))
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    prof = store.get_profile(payload.dataset_id)
    items = precheck.run(df, payload.spec, profile=prof)
    return {
        "items": [json.loads(i.model_dump_json()) for i in items],
        "summary": precheck.summary(items),
    }


@app.get("/api/datasets/{dataset_id}/audit")
def dataset_audit(dataset_id: str) -> dict:
    """变量级体检：缺失、分布、组内/组间变异、面板完整性。"""
    try:
        df = load_dataframe(resolve_dataset(dataset_id))
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    prof = store.get_profile(dataset_id)
    return data_audit.run(df, prof)


@app.get("/api/datasets/{dataset_id}/eligibility")
def dataset_eligibility(dataset_id: str) -> dict:
    """数据结构判定 + 模型适用性 + 变量字典。"""
    try:
        df = load_dataframe(resolve_dataset(dataset_id))
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    prof = store.get_profile(dataset_id)
    el = eligibility.analyse(df, prof)
    return json.loads(el.model_dump_json())


@app.get("/api/datasets/{dataset_id}/roles")
def dataset_roles(dataset_id: str) -> dict:
    """逐变量的候选角色与证据：它为什么适合做 Y / X / 控制变量 / 合并键。"""
    try:
        df = load_dataframe(resolve_dataset(dataset_id))
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    prof = store.get_profile(dataset_id) or profile_dataframe(df, dataset_id, "data.csv")
    return rolemod.recommend(df, prof)


@app.get("/api/datasets/{dataset_id}/variables")
def dataset_variables(dataset_id: str) -> dict:
    """计量页的变量方案：Y 候选、普通解释变量、时间变量、会被 FE 吸收的变量。

    前端不再自己从 dtype 猜，避免「year 出现在因变量候选里」这类问题反复出现。
    """
    try:
        df = load_dataframe(resolve_dataset(dataset_id))
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    prof = store.get_profile(dataset_id) or profile_dataframe(df, dataset_id, "data.csv")
    return rolemod.model_candidates(df, prof)


@app.get("/api/datasets/{dataset_id}/lineage")
def dataset_lineage(dataset_id: str) -> dict:
    """这个数据集是从哪几份数据、经过哪些步骤来的。"""
    return lineage.get(dataset_id) or {"dataset_id": dataset_id, "sources": [], "steps": []}


@app.post("/api/analysis/run")
def analysis_run(payload: RunIn) -> dict:
    if not payload.spec.x:
        raise HTTPException(400, "至少需要一个解释变量")
    try:
        df = load_dataframe(resolve_dataset(payload.dataset_id))
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc

    # 后端自己再查一遍：前端的预检查只是提前告知，不能当作安全边界。
    # 直接调接口、或将来换别的客户端，都必须走同一套规则。
    items = precheck.run(df, payload.spec, profile=store.get_profile(payload.dataset_id))
    summ = precheck.summary(items)
    if summ["blocked"]:
        raise HTTPException(
            422,
            detail={
                "error": "precheck_blocked",
                "summary": summ,
                "items": [json.loads(i.model_dump_json()) for i in items],
            },
        )

    try:
        record = runner.execute(payload.dataset_id, payload.spec)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    store.save_run(record)
    if payload.project_id:
        workspace.attach_run(payload.project_id, record.run_id)
    body = json.loads(record.model_dump_json())
    if record.status != "ok":
        # 失败也要能照着修：发生了什么 / 为什么 / 怎么改
        body["diagnosis"] = precheck.diagnose(record.error or "")
    return body


class RobustIn(BaseModel):
    dataset_id: str
    spec: ModelSpec


@app.post("/api/analysis/robustness-plan")
def analysis_robustness_plan(payload: RobustIn) -> dict:
    """只出计划不执行：每条检验针对什么威胁、为什么做、当前数据能不能做。"""
    try:
        df = load_dataframe(resolve_dataset(payload.dataset_id))
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    return battery.plan(payload.spec, df, entity=payload.spec.entity, time=payload.spec.time)


@app.post("/api/analysis/compare")
def analysis_compare(payload: RunIn) -> dict:
    """同一组变量换设定跑一遍，只给差额，不给「推荐」。"""
    try:
        df = load_dataframe(resolve_dataset(payload.dataset_id))
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    items = precheck.run(df, payload.spec, profile=store.get_profile(payload.dataset_id))
    if precheck.summary(items)["blocked"]:
        raise HTTPException(
            422,
            detail={"error": "precheck_blocked", "summary": precheck.summary(items),
                    "items": [json.loads(i.model_dump_json()) for i in items]},
        )
    return model_compare.run(payload.dataset_id, payload.spec)


class EffectIn(BaseModel):
    """延伸分析：机制 / 异质性 / 识别共用一个入口，kind 决定走哪条。

    三者的参数名不同（by / m / endog / treat+post），
    但「读同一份数据、同一个基准设定」是一致的——所以不拆成三个端点。
    """

    dataset_id: str
    spec: ModelSpec
    kind: str
    by: str | None = None
    m: str | None = None
    endog: list[str] = []
    instruments: list[str] = []
    treat: str | None = None
    post: str | None = None
    cut: str = "median"
    # 事件研究
    policy_time: float | None = None
    window: list[int] | None = None
    base: int = -1
    # 断点回归
    running: str | None = None
    cutoff: float | None = None
    bandwidth: float | None = None
    order: int = 1
    covars: list[str] = []
    project_id: str | None = None


@app.post("/api/analysis/effect")
def analysis_effect(payload: EffectIn) -> dict:
    """机制 / 异质性 / 识别的延伸分析。

    预检查照旧走一遍：延伸分析同样会因为「x 是时间列」这类问题出错，
    而且出错的后果更隐蔽——交乘项一错，整张表都读不出意义。
    """
    try:
        df = load_dataframe(resolve_dataset(payload.dataset_id))
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc

    items = precheck.run(df, payload.spec, profile=store.get_profile(payload.dataset_id))
    if precheck.summary(items)["blocked"]:
        raise HTTPException(
            422,
            detail={
                "error": "precheck_blocked",
                "summary": precheck.summary(items),
                "items": [json.loads(i.model_dump_json()) for i in items],
            },
        )

    try:
        body = effects.run(
            df,
            payload.spec,
            payload.kind,
            by=payload.by,
            m=payload.m,
            endog=payload.endog,
            instruments=payload.instruments,
            treat=payload.treat,
            post=payload.post,
            cut=payload.cut,
            policy_time=payload.policy_time,
            window=payload.window,
            base=payload.base,
            running=payload.running,
            cutoff=payload.cutoff,
            bandwidth=payload.bandwidth,
            order=payload.order,
            covars=payload.covars,
        )
    except effects.EstimationError as exc:
        raise HTTPException(422, str(exc)) from exc

    saved = effects.persist(payload.dataset_id, payload.spec, body, df)
    # 延伸分析也要进运行记录：不然「这条结论怎么来的」查不到，
    # 复现包也带不上它。extra 里放可复现代码与摘要。
    store.save_run(saved["record"], extra=saved["extra"])
    body["run_id"] = saved["run_id"]
    if payload.project_id:
        # attach_run 会按 kind 把日志写成 explain，不会污染「基准设定」
        workspace.attach_run(payload.project_id, saved["run_id"])
    return body


@app.get("/api/derive/presets")
def derive_presets() -> dict:
    """常用指标模板。只给参数说明，不预置列名——列名因数据而异，猜错比不猜更糟。"""
    return {"presets": list(derive.PRESETS), "kinds": list(derive.KINDS), "funcs": list(derive.ROLL_FUNCS)}


class DeriveIn(BaseModel):
    spec: derive.DeriveSpec
    save: bool = False          # 先预览，确认没问题再落成新数据集


@app.post("/api/datasets/{dataset_id}/derive")
def dataset_derive(dataset_id: str, payload: DeriveIn) -> dict:
    """构造一个派生列。

    默认只预览：把「少了几行、有没有用到未来信息」先摆出来，
    学生确认了再 save=True 生成新数据集。原始数据一个字节都不改。
    """
    try:
        path = resolve_dataset(dataset_id)
        df = load_dataframe(path)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc

    try:
        out, report = derive.run(df, payload.spec)
    except derive.DeriveError as exc:
        raise HTTPException(400, str(exc)) from exc

    names = report.get("names") or [report["name"]]
    body = {
        "report": report,
        "columns": list(out.columns),
        "preview": {
            "columns": names,
            "rows": json.loads(out[names].head(5).to_json(orient="values")),
        },
        "dataset_id": "",
    }
    if not payload.save:
        return body

    name = f"derived_{report['name']}_{len(out)}x{out.shape[1]}.csv"
    new_id, new_path = save_upload(out.to_csv(index=False).encode("utf-8"), name)
    store.save_dataset(
        profile_dataframe(load_dataframe(new_path), new_id, name),
        kind="derived",
        meta={
            "sources": [Path(path).name],
            "rows_before": len(df),
            "rows_after": len(out),
            "derive": report,
        },
    )
    lineage.record(
        new_id,
        sources=[{"dataset_id": dataset_id, "filename": Path(path).name, "role": "源数据"}],
        steps=[{"op": "derive", **report}],
        rows=len(out),
        cols=int(out.shape[1]),
    )
    body["dataset_id"] = new_id
    body["filename"] = name
    return body


class DescribeIn(BaseModel):
    variables: list[str] = []
    group: str | None = None
    mode: str = "median"        # median / tertile / category


@app.post("/api/datasets/{dataset_id}/describe")
def dataset_describe(dataset_id: str, payload: DescribeIn) -> dict:
    """描述统计：单变量概况 + 分组比较 + 分布形状。

    变量留空就取所有数值列（最多 12 个）——学生第一次打开时不该还要先勾选。
    """
    try:
        df = load_dataframe(resolve_dataset(dataset_id))
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc

    variables = payload.variables
    if not variables:
        # 个体键和时间键不进描述统计：它们的"均值"没有意义，只会挤占注意力
        prof = store.get_profile(dataset_id)
        skip = set()
        if prof and prof.panel:
            skip = {prof.panel.entity_col, prof.panel.time_col}
        variables = [
            c
            for c in df.columns
            if c not in skip and pd.api.types.is_numeric_dtype(df[c]) and df[c].nunique(dropna=True) > 1
        ]
    return describe.run(df, variables, payload.group, payload.mode)


class JudgeIn(BaseModel):
    run_id: str
    text: str
    project_id: str | None = None


@app.get("/api/judgement/rubric")
def judgement_rubric() -> dict:
    return judgement.rubric()


@app.post("/api/analysis/judge")
def analysis_judge(payload: JudgeIn) -> dict:
    """按四个维度评一段学生写的解读，并给出最该纠正的那一条。"""
    row = store.get_run(payload.run_id)
    if row is None:
        raise HTTPException(404, "运行记录不存在")
    ctx: dict = {}
    if row["result"]:
        r = row["result"]
        core = next((p for p in r.params if p.name.lower() not in {"const", "intercept"}), None)
        ctx = {
            "coef": core.coef if core else None,
            "p": core.pvalue if core else None,
            "x": core.name if core else "",
            "y": row["spec"].y,
            "label": r.estimator_label,
        }
    out = judgement.evaluate(payload.text, ctx)
    if payload.project_id:
        workspace.record_judgement(payload.project_id, payload.run_id, payload.text, out)
    return out


@app.post("/api/analysis/robustness-quiz")
def analysis_robustness_quiz(payload: RobustIn) -> dict:
    """把稳健性检验变成一道题：当前威胁是什么，你打算怎么处理。"""
    try:
        df = load_dataframe(resolve_dataset(payload.dataset_id))
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    return battery.teach(payload.spec, df, entity=payload.spec.entity, time=payload.spec.time)


class RobustAnswerIn(RobustIn):
    choice: int = -1
    project_id: str | None = None


@app.post("/api/analysis/robustness-answer")
def analysis_robustness_answer(payload: RobustAnswerIn) -> dict:
    """判分 + 真跑这一类检验 + 记进项目。选错也照样跑，让他看到代价。"""
    try:
        df = load_dataframe(resolve_dataset(payload.dataset_id))
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc

    quiz = battery.teach(payload.spec, df, entity=payload.spec.entity, time=payload.spec.time)
    if not quiz.get("ok"):
        return quiz
    if not (0 <= payload.choice < len(quiz["options"])):
        raise HTTPException(400, "选项超出范围")

    chosen = quiz["options"][payload.choice]
    run = battery.run_threat(
        payload.spec, df, quiz["threat"], payload.dataset_id,
        entity=payload.spec.entity, time=payload.spec.time,
    )
    if payload.project_id:
        workspace.mark_robust(
            payload.project_id,
            {
                "threat": quiz["threat"],
                "correct": chosen["correct"],
                "choice": chosen["text"],
                "done": run.get("done", 0),
                "unstable": run.get("unstable", 0),
                "skipped": [s["name"] for s in quiz.get("skipped", [])],
            },
        )
    return {
        "ok": True,
        "threat": quiz["threat"],
        "choice": chosen,
        "correct": chosen["correct"],
        "explain": chosen["why"],
        "options": quiz["options"],
        "run": run,
    }


def _effect_body(run_id: str) -> dict | None:
    """延伸分析的完整结果在 result.json 里。

    旧记录的 effect_json 没有 diagnostics（甚至没有 title/facts），
    但 result.json 一直存着完整 body；重读文件就能补齐，不用重跑。
    """
    path = RUNS_DIR / run_id / "result.json"
    if not path.exists():
        return None
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    # code 单独走 /code 接口，不重复塞进详情响应
    return {k: v for k, v in body.items() if k != "code"} if isinstance(body, dict) else None


@app.get("/api/analysis/{run_id}")
def analysis_get(run_id: str) -> dict:
    row = store.get_run(run_id)
    if row is None:
        raise HTTPException(404, "运行记录不存在")
    kind = row.get("kind") or ""
    effect = (_effect_body(run_id) if kind else None) or row.get("effect")
    return {
        "run_id": row["run_id"],
        "dataset_id": row["dataset_id"],
        "status": row["status"],
        # 失败原因要跟着运行记录走：离开页面后还能查到「为什么没跑通」
        "error": row.get("error") or "",
        "spec": json.loads(row["spec"].model_dump_json()),
        "result": json.loads(row["result"].model_dump_json()) if row["result"] else None,
        # 延伸分析才有：kind / title / facts / diagnostics
        "kind": kind,
        "title": row.get("title") or (effect or {}).get("title", ""),
        "effect": effect,
        "diagnostics": (effect or {}).get("diagnostics") or [],
    }


@app.get("/api/analysis/{run_id}/code")
def analysis_code(run_id: str):
    row = store.get_run(run_id)
    if row is None:
        raise HTTPException(404, "运行记录不存在")
    # 延伸分析的脚本有派生列构造，必须用存下来的那份；
    # 按 spec 重新生成会漏掉 df["x_z"] = ... 这类行，跑出来直接报 KeyError
    return JSONResponse({"code": row.get("code") or runner.export_code(row["spec"])})


@app.get("/api/runs")
def runs() -> list[dict]:
    return store.list_runs()


class ChatIn(BaseModel):
    message: str = ""
    project_id: str | None = None
    dataset_id: str | None = None
    run_id: str | None = None
    level: str | None = None
    remedy: dict | None = None
    critique: dict | None = None


@app.post("/api/chat")
def chat(payload: ChatIn) -> dict:
    result = None
    spec = None
    if payload.run_id:
        row = store.get_run(payload.run_id)
        if row:
            result = row["result"]
            spec = row["spec"]
    reply = chain.respond(
        payload.message,
        dataset_id=payload.dataset_id,
        result=result,
        spec=spec,
        level=payload.level,
        remedy=payload.remedy,
        critique=payload.critique,
    )
    # 解读本身由 /api/analysis/judge 记录（带四维评分）。
    # 这里只补一条「助教怎么评的」，避免同一个动作在档案里出现两次。
    if payload.project_id and payload.critique and payload.critique.get("view"):
        workspace.record(
            payload.project_id,
            "review",
            "助教逐条评价了你的解读",
            (reply.answer or "")[:160],
            {"relation": payload.critique.get("kind", "")},
        )
    return {
        "intent": reply.intent,
        "answer": reply.answer,
        "level": reply.level,
        "probe": reply.probe,
        "misconceptions": reply.misconceptions,
        "citations": reply.citations,
        "concepts": reply.concepts,
        "next_actions": reply.next_actions,
        "mode": reply.mode,
        "error": reply.error,
    }


@app.post("/api/materials")
def upload_material(file: UploadFile = File(...)) -> dict:
    raw = file.file.read()
    if not raw:
        raise HTTPException(400, "文件为空")
    try:
        return materials.ingest(raw, file.filename or "material.txt")
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/materials")
def list_materials() -> list[dict]:
    return materials.list_materials()


@app.get("/api/learning/profile")
def learning_profile() -> dict:
    return store.profile_summary()


@app.get("/api/misconceptions")
def misconception_catalog() -> list[dict]:
    return misconceptions.catalog()


@app.get("/api/concepts")
def concept_list() -> list[dict]:
    return [
        {
            "key": c.key,
            "name": c.name,
            "difficulty": c.difficulty,
            "prerequisites": list(c.prerequisites),
            "definition": c.definition,
            # 能力边界：学生要能看出「这个知识点系统能不能真的算」
            "runnable": c.runnable,
            "runnable_label": knowledge.RUNNABLE_LABEL.get(c.runnable, ""),
        }
        for c in knowledge.CONCEPTS.values()
    ]


# ---------------------------------------------------------------- AI 助手：数据可用性分析


def _dataset_facts(dataset_id: str) -> dict:
    """把一份数据的结构化事实整理成紧凑文本，供模型阅读。数字全部来自计算。"""
    df = load_dataframe(resolve_dataset(dataset_id))
    prof = store.get_profile(dataset_id)
    el = eligibility.analyse(df, prof)
    aud = data_audit.run(df, prof)

    lines = [
        f"数据集：{prof.filename if prof else dataset_id}",
        f"规模：{len(df)} 行 × {df.shape[1]} 列",
        f"结构判定：{el.structure}（{el.structure_reason}）",
        f"数值变量数：{el.numeric_count}",
        "模型适用性：" + "；".join(f"{m.label}={'可用' if m.allowed else '不可用'}" for m in el.models),
    ]
    if el.entity_candidates:
        lines.append("个体候选：" + "、".join(f"{c.name}({c.n_unique} 个取值)" for c in el.entity_candidates[:3]))
    if el.time_candidates:
        lines.append("时间候选：" + "、".join(f"{c.name}({c.n_unique} 个取值)" for c in el.time_candidates[:3]))

    numeric = [v for v in el.variables if v.kind == "numeric"][:8]
    if numeric:
        lines.append(
            "数值变量："
            + "、".join(f"{v.name}({v.n_unique} 个取值, 缺失 {v.missing_rate:.0%})" for v in numeric)
        )
    texts = [v.name for v in el.variables if v.kind == "text"]
    if texts:
        lines.append("长文本字段：" + "、".join(texts[:4]))
    cats = [v.name for v in el.variables if v.kind == "categorical"][:6]
    if cats:
        lines.append("分类字段：" + "、".join(cats))
    if el.advice:
        lines.append("已识别的要点：" + "；".join(el.advice[:5]))

    # 面板变量的组内/组间分解，只在有面板结构时给
    if aud.get("panel") and aud["panel"].get("ok"):
        pn = aud["panel"]
        lines.append(
            f"面板完整性：{pn['n_entities']} 个个体 × {pn['n_periods']} 期，完整度 {pn['fill_rate']:.1%}"
        )
        wt = [v for v in aud["variables"] if v.get("within_share") is not None][:5]
        if wt:
            lines.append(
                "组内变异占比："
                + "、".join(f"{v['name']}={v['within_share']:.0%}" for v in wt)
            )
    return {
        "dataset_id": dataset_id,
        "filename": prof.filename if prof else dataset_id,
        "facts": "\n".join(lines),
        "structure": el.structure,
        "numeric_count": el.numeric_count,
        "models_allowed": [m.model for m in el.models if m.allowed],
        "blockers": el.blockers,
    }


ADVICE_SYSTEM = """你是金融计量学的数据顾问。用户上传了一份或多份数据，你要告诉他：这些数据里**哪些部分**能用来做计量分析，哪些不能，为什么，以及下一步具体做什么。

严格规则：
1. 只能使用给定事实里的数字。禁止编造样本量、变量名、相关系数或任何统计量。
2. 如果事实里没有某个信息，就说「需要你确认」，不要猜。
3. 用中文回答，结构清晰，多用短句。不要写客套话。
4. 对每份数据分开说，最后给一个「如果要做一个可发表的实证研究，你还缺什么」的总结。
5. 如果数据根本不适合做回归（例如只有 1 个数值变量、或本质是文本语料），要直接说出来，并给出替代方向。
"""


class AdviceIn(BaseModel):
    dataset_ids: list[str]
    question: str = ""


@app.post("/api/assistant/data-advice")
def data_advice(payload: AdviceIn) -> dict:
    if not payload.dataset_ids:
        raise HTTPException(400, "至少选择一份数据")
    facts = []
    for ds in payload.dataset_ids[:5]:
        try:
            facts.append(_dataset_facts(ds))
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc

    block = "\n\n---\n\n".join(f["facts"] for f in facts)
    user_msg = (
        f"以下是我手上数据的结构化事实：\n\n{block}\n\n"
        + (f"我的问题是：{payload.question}\n\n" if payload.question.strip() else "")
        + "请说明：每份数据里哪些变量可以用作被解释变量/解释变量/个体标识/时间标识；"
        "哪些部分不能用于计量；如果要做一个实证研究，还缺什么。"
    )

    answer, mode, error = "", "offline", None
    try:
        answer = llm.complete(ADVICE_SYSTEM, [{"role": "user", "content": user_msg}], max_tokens=1400)
        mode = "llm"
    except Exception as exc:
        error = str(exc)
        # 模型不可用时退化为结构化结论，而不是报错
        parts = []
        for f in facts:
            parts.append(
                f"### {f['filename']}\n结构：{f['structure']}；数值变量 {f['numeric_count']} 个；"
                f"可用模型：{'、'.join(f['models_allowed']) or '无'}"
                + (f"\n阻断项：{'；'.join(f['blockers'])}" if f["blockers"] else "")
            )
        answer = "（模型暂不可用，以下是规则判定结果）\n\n" + "\n\n".join(parts)

    return {
        "answer": answer,
        "mode": mode,
        "error": error,
        "datasets": [{k: v for k, v in f.items() if k != "facts"} for f in facts],
    }


# ---------------------------------------------------------------- 多数据源合并


class MergePlanIn(BaseModel):
    dataset_ids: list[str] = []      # 第一份是主表，其余按顺序并入
    left: str | None = None          # 兼容两表调用
    right: str | None = None
    overrides: dict[str, list[dict]] | None = None   # {"1": [{a, b}]} 换掉某一步的键


def _merge_frames(ids: list[str]) -> list[tuple[str, pd.DataFrame]]:
    """把 dataset_id 列表读成 [(文件名, DataFrame)]，第一份是主表。"""
    if len(ids) < 2:
        raise HTTPException(400, "至少选择两份数据")
    out = []
    for i in ids:
        try:
            df = load_dataframe(resolve_dataset(i))
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        prof = store.get_profile(i)
        out.append((prof.filename if prof else i, df))
    return out


def _ids(payload) -> list[str]:
    return payload.dataset_ids or [x for x in (payload.left, payload.right) if x]


@app.post("/api/assistant/merge-plan")
def merge_plan(payload: MergePlanIn) -> dict:
    """多份数据的合并方案：每一步的键、覆盖率、样本损失、粒度变化。不落盘。"""
    ids = _ids(payload)
    frames = _merge_frames(ids)
    overrides = {int(k): v for k, v in (payload.overrides or {}).items()}
    try:
        out, steps = datamerge.chain(frames, "inner", "keep_left", overrides)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {
        "datasets": [{"name": n, "rows": len(d), "cols": int(d.shape[1]), "role": "主表" if i == 0 else "辅助表"} for i, (n, d) in enumerate(frames)],
        "steps": steps,
        "rows_after": len(out),
        "cols_after": int(out.shape[1]),
    }


class MergeIn(BaseModel):
    dataset_ids: list[str] = []
    left: str | None = None
    right: str | None = None
    how: str = "inner"
    conflict_policy: str = "keep_left"    # keep_left / keep_right / rename_both
    overrides: dict[str, list[dict]] | None = None
    save: bool = True


@app.post("/api/assistant/merge")
def do_merge(payload: MergeIn) -> dict:
    ids = _ids(payload)
    frames = _merge_frames(ids)
    overrides = {int(k): v for k, v in (payload.overrides or {}).items()}
    try:
        out, steps = datamerge.chain(frames, payload.how, payload.conflict_policy, overrides)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if out.empty:
        raise HTTPException(400, "合并后没有任何行，请检查连接键与连接方式是否选对")
    if out.shape[1] > 200:
        raise HTTPException(400, f"合并后列数达到 {out.shape[1]}，超过上限，请先精简字段")

    result = {
        "steps": steps,
        "rows_after": len(out),
        "rows_before": [{"name": n, "rows": len(d)} for n, d in frames],
        "new_columns": [c for c in out.columns if c not in frames[0][1].columns],
        "notes": [n for s in steps if s["ok"] for n in datamerge.notes(s["preview"])],
        "dataset_id": "",
        "filename": "",
    }
    if payload.save:
        name = f"merged_{len(out)}x{out.shape[1]}.csv"
        new_id, path = save_upload(out.to_csv(index=False).encode("utf-8"), name)
        ok = [x for x in steps if x["ok"]]
        store.save_dataset(
            profile_dataframe(load_dataframe(path), new_id, name),
            kind="derived",
            meta={
                "sources": [n for n, _ in frames],
                "keys": list(dict.fromkeys(x["label"] for x in ok)),
                "how": payload.how,
                "conflict_policy": payload.conflict_policy,
                "rows_before": [len(d) for _, d in frames],
                "rows_after": len(out),
                "coverage": ok[0]["preview"]["key_coverage"] if ok else None,
                "steps": [
                    {"source": x["source"], "keys": x["label"], "coverage": x["preview"]["key_coverage"],
                     "loss": x["preview"]["loss"]["rows"]}
                    for x in ok
                ],
            },
        )
        lineage.record(
            new_id,
            sources=[
                {"dataset_id": i, "filename": n, "role": "主表" if k == 0 else "辅助表"}
                for k, (i, (n, _)) in enumerate(zip(ids, frames))
            ],
            steps=[
                {"op": "merge", "source": s["source"], "keys": s["keys"], "how": payload.how,
                 "conflict_policy": payload.conflict_policy, "rows_after": s["preview"]["rows_after"]}
                for s in steps
                if s["ok"]
            ],
            rows=len(out),
            cols=int(out.shape[1]),
        )
        result["dataset_id"], result["filename"] = new_id, name
    return result


class ResearchIn(BaseModel):
    dataset_ids: list[str]
    question: str = ""


@app.post("/api/assistant/research-plan")
def research_plan(payload: ResearchIn) -> dict:
    """结构化研究方案：变量角色、键、合并预览、粒度、下一步。规则算，模型不参与。"""
    if not payload.dataset_ids:
        raise HTTPException(400, "至少选择一份数据")
    try:
        plan = research.build(payload.dataset_ids, payload.question)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc

    # 学生写了研究问题，就让建议优先于「按列统计猜」的结果；猜不出来就保留原方案
    if payload.question.strip():
        adv = variable_advice.suggest(payload.question, plan.get("pool", []), plan.get("absorbed", []))
        if adv.get("y"):
            plan["variables"]["y"] = adv["y"]
            if adv.get("x"):
                plan["variables"]["x"] = adv["x"]
            if adv.get("controls"):
                plan["variables"]["controls"] = adv["controls"]
            plan["question_mapping"] = adv
    return plan


# ---------------------------------------------------------------- 研究项目（Workspace）


class ProjectIn(BaseModel):
    title: str
    question: str = ""
    dataset_id: str | None = None


@app.post("/api/projects")
def project_create(payload: ProjectIn) -> dict:
    return workspace.create(payload.title, payload.question, payload.dataset_id)


@app.get("/api/projects")
def project_list() -> list[dict]:
    return workspace.list_all()


@app.get("/api/projects/{project_id}")
def project_get(project_id: str) -> dict:
    p = workspace.get(project_id)
    if p is None:
        raise HTTPException(404, "项目不存在")
    return p


class ProjectPatch(BaseModel):
    title: str | None = None
    question: str | None = None
    dataset_id: str | None = None
    design: dict | None = None
    confirmed: dict | None = None


@app.patch("/api/projects/{project_id}")
def project_update(project_id: str, payload: ProjectPatch) -> dict:
    p = workspace.update(project_id, **payload.model_dump(exclude_none=True))
    if p is None:
        raise HTTPException(404, "项目不存在")
    return p


class AttachIn(BaseModel):
    run_id: str | None = None
    paper_id: str | None = None
    design: dict | None = None


@app.post("/api/projects/{project_id}/attach")
def project_attach(project_id: str, payload: AttachIn) -> dict:
    p = workspace.get(project_id)
    if p is None:
        raise HTTPException(404, "项目不存在")
    if payload.run_id:
        p = workspace.attach_run(project_id, payload.run_id)
    if payload.paper_id:
        p = workspace.attach_paper(project_id, payload.paper_id, payload.design)
    return p or {}


class ConfirmIn(BaseModel):
    stage: str


@app.post("/api/projects/{project_id}/confirm")
def project_confirm(project_id: str, payload: ConfirmIn) -> dict:
    """学生确认「这一步我看过了」。产物再变会自动退回待重查。"""
    p = workspace.confirm(project_id, payload.stage)
    if p is None:
        raise HTTPException(404, "项目不存在或阶段无效")
    return p


class DatasetRefIn(BaseModel):
    dataset_id: str


@app.post("/api/projects/{project_id}/datasets")
def project_attach_dataset(project_id: str, payload: DatasetRefIn) -> dict:
    """把已有数据加入项目。第一份自动成为主分析数据。"""
    p = workspace.attach_dataset(project_id, payload.dataset_id)
    if p is None:
        raise HTTPException(404, "项目不存在")
    return p


@app.delete("/api/projects/{project_id}/datasets/{dataset_id}")
def project_detach_dataset(project_id: str, dataset_id: str) -> dict:
    p = workspace.detach_dataset(project_id, dataset_id)
    if p is None:
        raise HTTPException(404, "项目不存在")
    return p


@app.get("/api/projects/{project_id}/home")
def project_home(project_id: str) -> dict:
    """项目主页：七个阶段各自的状态、关键决策、未解决问题与入口。"""
    h = workspace.home(project_id)
    if h is None:
        raise HTTPException(404, "项目不存在")
    return h


@app.get("/api/projects/{project_id}/reproduce")
def project_reproduce(project_id: str) -> Response:
    """把整个项目打成可复现包：数据 + 设定 + 代码 + 结果 + 初稿。

    单次估计能导出代码还不够——复现一份研究要的是「同样的数据、同样的设定、
    同样的步骤」。这个包里每一条都能对上档案里的记录。
    """
    d = workspace.dossier(project_id)
    if d is None:
        raise HTTPException(404, "项目不存在")

    buf = io.BytesIO()
    ok_runs = [r for r in d["runs"] if r["status"] == "ok"]
    data_note = ""
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        # 数据：原样复制一份，避免「以后数据被改了，复现不出来」。
        # 数据集被归档/删除时，退回运行目录里的输入副本——那正是当时跑的那份。
        did = d["dataset"]["id"]
        src = None
        try:
            if did:
                src = resolve_dataset(did)
        except FileNotFoundError:
            src = None
        if src is None:
            for r in ok_runs:
                copies = sorted((RUNS_DIR / r["run_id"]).glob("input.*"))
                if copies:
                    src = copies[0]
                    data_note = "数据集记录已不在，这里用的是当时那次运行的输入副本。"
                    break
        if src is not None:
            z.write(src, f"data/{src.name}")
        else:
            data_note = "数据文件已经找不到了，这个包缺少输入数据，无法完整复现。"

        # 代码与结果：每次成功运行一份。
        # 延伸分析（机制/异质性/识别）用记录里存的那份代码——它有派生列
        # （交乘项、哑变量），用 runner.export_code 重新生成会漏掉构造过程。
        data_name = src.name if src is not None else "your_data.csv"
        for i, r in enumerate(ok_runs, 1):
            row = store.get_run(r["run_id"])
            if not row:
                continue
            z.writestr(f"analysis/{i:02d}_{r['run_id']}.py", _script_for(row, data_name))
            z.writestr(
                f"results/{i:02d}_{r['run_id']}.json",
                json.dumps(
                    {
                        "run_id": r["run_id"],
                        "label": r["label"],
                        "kind": r.get("kind") or "",
                        "title": r.get("title") or "",
                        "n": r["n"],
                        "core": r["core"],
                        "spec": json.loads(row["spec"].model_dump_json()),
                        "effect": row.get("effect"),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
            )

        # 初稿
        paper_id = (d.get("project") or {}).get("paper_id") or ""
        md = paper_pipeline.PAPERS_DIR / paper_id / "paper.md" if paper_id else None
        if md and md.exists():
            z.write(md, "paper.md")

        z.writestr("manifest.json", json.dumps(d, ensure_ascii=False, indent=2, default=str))
        z.writestr("README.md", _reproduce_readme(d, ok_runs, data_note))

    # 中文标题不能直接塞进响应头（HTTP 头只允许 latin-1），按 RFC 5987 编码
    name = "".join(c for c in d["project"]["title"] if c.isalnum() or c in "-_") or project_id
    quoted = quote(f"{name}-reproduce.zip")
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename=reproduce.zip; filename*=UTF-8''{quoted}"},
    )


def _script_for(row: dict, data_name: str) -> str:
    """复现包里的脚本：延伸分析用存下来的那份（含派生列构造），
    普通估计按 spec 现生成。两者都要把数据路径指到 data/ 下。"""
    code = row.get("code") or runner.export_code(row["spec"])
    for old in ("your_data.csv", "input.csv"):
        code = code.replace(f'"{old}"', f'"../data/{data_name}"')
    return code


def _reproduce_readme(d: dict, runs: list[dict], data_note: str = "") -> str:
    p = d["project"]
    lines = [
        f"# {p['title']}",
        "",
    ]
    if data_note:
        lines += [f"> ⚠ {data_note}", ""]
    lines += [
        f"研究问题：{p['question'] or '（未填写）'}",
        "",
        "## 数据版本",
        f"- 文件：{d['dataset']['name'] or '未选定'}",
        f"- 数据集 ID：{d['dataset']['id'] or '-'}",
    ]
    meta = d.get("dataset_meta") or {}
    if meta.get("sources"):
        lines.append(f"- 来源：{' + '.join(meta['sources'])}")
    lines += ["", "## 最终设定"]
    fin = d.get("final")
    if fin:
        lines += [
            f"- 被解释变量：{fin['y']}",
            f"- 解释变量：{', '.join(fin['x'])}",
            f"- 估计方法：{fin['label']}",
            f"- 样本量：{fin['n']}",
        ]
        if fin.get("core"):
            lines.append(f"- 核心系数：{fin['core']['name']} = {fin['core']['coef']}（p = {fin['core']['p']}）")
    else:
        lines.append("- 还没有成功的估计")

    lines += ["", "## 复现步骤", "", "1. `pip install -r requirements.txt`（或沿用原环境）", "2. 把 `data/` 下的文件作为输入数据", "3. 依次运行 `analysis/` 下的脚本（编号即执行顺序）", "4. 与 `results/` 下的 JSON 逐项核对系数、标准误、样本量", ""]
    lines += ["## 全部运行记录", ""]
    base = [r for r in runs if not r.get("kind")]
    extra = [r for r in runs if r.get("kind")]
    for i, r in enumerate(base, 1):
        core = r.get("core") or {}
        lines.append(
            f"{i}. `{r['run_id']}` — {r['label']}，N = {r['n']}"
            + (f"，{core.get('name')} = {core.get('coef')}（p = {core.get('p')}）" if core else "")
        )
    if extra:
        lines += [
            "",
            "## 延伸分析（机制 / 异质性 / 识别）",
            "",
            "这些不是基准设定，是在基准之上另跑的检验。脚本里包含派生列（交乘项、哑变量）的构造过程，",
            "单独运行也能得到同样结果。",
            "",
        ]
        for r in extra:
            core = r.get("core") or {}
            lines.append(
                f"- `{r['run_id']}` — {r.get('title') or r.get('kind')}，N = {r['n']}"
                + (f"，{core.get('name')} = {core.get('coef')}（p = {core.get('p')}）" if core else "")
            )
    lines += ["", "## 决策时间线", ""]
    for e in d.get("timeline") or []:
        lines.append(f"- {e.get('at', '')[:16]} [{e.get('kind')}] {e.get('title')}：{e.get('detail', '')}")
    lines.append("")
    lines.append("> 本包由系统按项目记录自动生成；数据文件是当时那一份的副本，不做任何修改。")
    return "\n".join(lines)


class DataPlanIn(BaseModel):
    project_id: str
    question: str = ""


@app.post("/api/assistant/data-plan")
def data_plan(payload: DataPlanIn) -> dict:
    """问题 → 变量需求 → 与项目数据匹配 → 可行路径。"""
    h = workspace.home(payload.project_id)
    if h is None:
        raise HTTPException(404, "项目不存在")
    did = h["dataset"]["id"]
    if not did:
        raise HTTPException(400, "项目还没有主分析数据")
    try:
        df = load_dataframe(resolve_dataset(did))
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    prof = store.get_profile(did) or profile_dataframe(df, did, "data.csv")
    question = payload.question.strip() or (h["project"].get("question") or "")
    return planmod.build(df, prof, question)


@app.get("/api/projects/{project_id}/dossier")
def project_dossier(project_id: str) -> dict:
    """研究档案：用过什么数据、试过哪些设定、最后为什么这么定。"""
    d = workspace.dossier(project_id)
    if d is None:
        raise HTTPException(404, "项目不存在")
    return d


class NoteIn(BaseModel):
    text: str


@app.post("/api/projects/{project_id}/note")
def project_note(project_id: str, payload: NoteIn) -> dict:
    """学生自己记一句理由。"""
    p = workspace.note(project_id, payload.text)
    if p is None:
        raise HTTPException(400, "内容为空或项目不存在")
    return p


@app.delete("/api/projects/{project_id}")
def project_delete(project_id: str) -> dict:
    return {"ok": workspace.remove(project_id)}


# ---------------------------------------------------------------- 练习闭环


@app.get("/api/practice/next")
def practice_next(
    concept: str | None = None,
    dimension: str | None = None,
    stay: bool = False,
    exclude: str | None = None,
) -> dict:
    ids = {x for x in (exclude or "").split(",") if x}
    return practice.next_question(concept, dimension, stay=stay, exclude=ids)


@app.get("/api/practice/one")
def practice_one(problem_id: str) -> dict:
    q = practice.get_question(problem_id)
    if q is None:
        raise HTTPException(404, "题目不存在")
    return q


class AnswerIn(BaseModel):
    problem_id: str
    answer: str


@app.post("/api/practice/submit")
def practice_submit(payload: AnswerIn) -> dict:
    return practice.submit(payload.problem_id, payload.answer)


@app.get("/api/practice/profile")
def practice_profile() -> dict:
    return practice.profile()


@app.get("/api/practice/bank")
def practice_bank(concept: str | None = None) -> dict:
    return practice.bank(concept)


# ---------------------------------------------------------------- 论文流水线


@app.get("/api/kb/audit")
def kb_audit() -> dict:
    """知识库诚实审计：哪些资产真能用，哪些还是占位。"""
    return jfkb.audit()


class PrefillIn(BaseModel):
    dataset_id: str
    y: str
    x: list[str]
    controls: list[str] | None = None
    project_id: str | None = None


@app.post("/api/paper/design/prefill")
def paper_prefill(payload: PrefillIn) -> dict:
    try:
        df = load_dataframe(resolve_dataset(payload.dataset_id))
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    prof = store.get_profile(payload.dataset_id) or profile_dataframe(df, payload.dataset_id, "data.csv")
    design = design_prefill(df, prof, payload.y, payload.x, payload.controls)
    # 项目里已经写过题目/研究问题，就别让学生在论文页再抄一遍
    if payload.project_id:
        project = workspace.get(payload.project_id)
        if project:
            design.title = design.title or project.get("title") or ""
            design.question = design.question or project.get("question") or ""
    out = json.loads(design.model_dump_json())
    out["readiness"] = design.readiness()
    return out


class PaperIn(BaseModel):
    design: dict
    model: str = "panel_fe"
    se: str = "cluster"
    run_robustness: bool = True
    run_heterogeneity: bool = True
    project_id: str | None = None


@app.post("/api/paper/run")
def paper_run(payload: PaperIn) -> dict:
    try:
        design = ResearchDesign.model_validate(payload.design)
    except Exception as exc:
        raise HTTPException(400, f"研究设计字段有误：{exc}") from exc
    if not design.dataset_id:
        raise HTTPException(400, "研究设计缺少 dataset_id")
    # 设计不完整是请求本身的问题，用 422 而不是「200 + body.error」：
    # 前端和脚本都不该在 HTTP 成功里再解析失败。
    ready = design.readiness()
    if ready["blockers"]:
        labels = "、".join(b["label"] for b in ready["blockers"])
        raise HTTPException(
            422,
            detail={
                "error": f"研究设计还缺：{labels}",
                "missing": ready["missing"],
                "blockers": ready["blockers"],
            },
        )
    try:
        manifest = paper_pipeline.run_pipeline(
            design,
            model=payload.model,
            se=payload.se,
            run_robustness=payload.run_robustness,
            run_heterogeneity=payload.run_heterogeneity,
        )
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except Exception as exc:  # 流水线内部错误也要给出可读信息
        raise HTTPException(500, f"流水线异常：{type(exc).__name__}: {exc}") from exc

    # 跑完自动挂到项目上：把设计、论文、以及基准回归的运行记录串起来
    if payload.project_id and not manifest.get("error"):
        try:
            workspace.update(payload.project_id, design=payload.design, dataset_id=design.dataset_id)
            for rid in manifest.get("run_ids", [])[:1]:
                workspace.attach_run(payload.project_id, rid)
            # 流水线跑了整套稳健性，这一阶段的产物就有了——但要不要接受，仍是学生确认
            rob = manifest.get("rob_summary") or {}
            if rob:
                workspace.mark_robust(
                    payload.project_id,
                    {
                        "threat": "全部（论文流水线）",
                        "done": rob.get("n_ok", 0),
                        "unstable": rob.get("n_flip", 0),
                        "skipped": [],
                        "source": "paper",
                    },
                )
            workspace.attach_paper(payload.project_id, manifest["paper_id"], payload.design)
        except Exception:
            pass
    return manifest


@app.get("/api/papers")
def papers() -> list[dict]:
    return paper_pipeline.list_papers()


@app.get("/api/papers/{paper_id}")
def paper_get(paper_id: str) -> dict:
    m = paper_pipeline.load_paper(paper_id)
    if m is None:
        raise HTTPException(404, "论文不存在")
    return m


@app.get("/api/papers/{paper_id}/markdown")
def paper_markdown(paper_id: str):
    path = paper_pipeline.PAPERS_DIR / paper_id / "paper.md"
    if not path.exists():
        raise HTTPException(404, "尚未生成初稿")
    return FileResponse(path, media_type="text/markdown; charset=utf-8", filename=f"{paper_id}.md")


@app.get("/api/papers/{paper_id}/docx")
def paper_docx(paper_id: str):
    path = paper_pipeline.PAPERS_DIR / paper_id / "paper.docx"
    if not path.exists():
        raise HTTPException(404, "尚未生成 Word 文件")
    return FileResponse(
        path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=f"{paper_id}.docx",
    )
