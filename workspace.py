"""Research Workspace：把「一次研究」变成一个有状态的实体。

在此之前，数据、设计、运行记录、论文初稿是四份互不相干的记录——
学生换个页面就得重新说明研究背景，系统也不知道他进行到哪一步。

项目实体把这些串起来，并且**只记录事实，不推断意图**：
  数据版本 → 研究设计 → 模型估计 → 研究报告
每一步的"完成"都由真实存在的对象决定（dataset_id / design / run_ids / paper_id），
不是靠用户点了某个按钮。
"""

from __future__ import annotations

import json

from finmetrics.inproc import RUNS_DIR
from learning import store

# (key, 名称, 提示, 去哪一页做, 完成后进入)
# 七步对应研究的真实顺序：定数据 → 定问题 → 定基准 → 看诊断 → 试稳健 → 自己解释 → 写出来。
# 中间三步（诊断/稳健/解释）以前是「顺带做了」，现在各自是一个必须确认的决策点。
STAGES: tuple[tuple[str, str, str, str], ...] = (
    ("data", "数据版本", "选定一份数据集，确认它就是这次分析用的那份", "data"),
    ("design", "研究设计", "写清研究问题、假设与识别层级", "paper"),
    ("model", "基准模型", "完成一次基准回归，并确认设定", "model"),
    ("diagnose", "模型诊断", "看完诊断，确认每条告警都处理过或解释过", "model"),
    ("robust", "稳健性检验", "针对当前威胁做检验，并说出为什么", "model"),
    ("explain", "结果解释", "先写自己的解读，再看助教评价", "tutor"),
    ("paper", "研究报告", "生成初稿并做完完整性审计", "paper"),
)

# 阶段 → 档案里哪些记录属于它（项目主页的「关键决策」列）
_STAGE_KINDS: dict[str, tuple[str, ...]] = {
    "data": ("dataset", "merge"),
    "design": ("design",),
    "model": ("run", "run_failed"),
    "diagnose": ("diagnose",),
    "robust": ("robust",),
    "explain": ("explain",),
    "paper": ("paper",),
}


def _has_base_run(proj: dict) -> bool:
    """有没有「基准估计」——延伸分析（kind 非空）不算。

    旧项目里可能存在已删除的运行记录；这种情况下保持原行为（当作有产物），
    不能因为查不到记录就把学生已经做过的阶段清空。
    """
    for rid in proj.get("run_ids") or []:
        rec = store.get_run(rid)
        if rec is None:
            return True
        if rec["status"] == "ok" and rec["result"] and not rec.get("kind"):
            return True
    return False


def _done(proj: dict) -> dict[str, bool]:
    """系统侧：这一步的产物是否存在。

    只认真实对象，不认「点过按钮」——所以产物一换，状态会自动退回待重查。
    """
    design = proj.get("design") or {}
    has_run = _has_base_run(proj)
    return {
        "data": bool(proj.get("dataset_id")),
        "design": bool(design.get("question")) and bool(design.get("hypothesis")),
        "model": has_run,
        # 诊断随每次估计一起产生，跑过就有东西可看
        "diagnose": has_run,
        "robust": bool(proj.get("robustness")),
        "explain": any(e.get("kind") == "explain" for e in (proj.get("log") or [])),
        "paper": bool(proj.get("paper_id")),
    }


# 状态不是「做没做」，而是「谁做的、要不要你再看一眼」
STATUS_LABEL = {
    "todo": "还没开始",
    "pending": "系统已完成 · 等你确认",
    "recheck": "产物变了 · 需要重新检查",
    "student": "你已确认",
}


def _status(proj: dict, key: str, done: bool) -> str:
    mark = (proj.get("confirmed") or {}).get(key)
    if done and mark == "ok":
        return "student"
    if done and mark == "stale":
        return "recheck"
    if done:
        return "pending"
    return "todo"


def stage_of(proj: dict) -> dict:
    """返回七阶段状态、进度与「下一步该做什么」。"""
    done = _done(proj)
    rows = []
    for i, (key, label, hint, view) in enumerate(STAGES, 1):
        status = _status(proj, key, done[key])
        after = STAGES[i][1] if i < len(STAGES) else ""
        rows.append(
            {
                "key": key,
                "index": i,
                "label": label,
                "hint": hint,
                "view": view,
                "after": after,
                "status": status,
                "status_label": STATUS_LABEL[status],
                # 产物在 = 系统侧完成；学生确认过才算真的完成
                "done": status in {"pending", "recheck", "student"},
                "confirmed": status == "student",
            }
        )
    n = sum(1 for r in rows if r["confirmed"])
    nxt = next((r for r in rows if r["status"] != "student"), None)
    return {
        "stages": rows,
        "progress": round(n / len(rows), 3),
        "done_count": n,
        "next": nxt["label"] if nxt else "",
        "next_key": nxt["key"] if nxt else "",
        "next_hint": nxt["hint"] if nxt else "七个阶段都完成了",
        "next_view": nxt["view"] if nxt else "",
        "next_status": nxt["status"] if nxt else "student",
        "complete": nxt is None,
    }


def decorate(proj: dict) -> dict:
    out = dict(proj)
    out["stage"] = stage_of(proj)
    return out


def create(title: str, question: str = "", dataset_id: str | None = None) -> dict:
    return decorate(store.create_project(title, question, dataset_id))


def list_all(limit: int = 50) -> list[dict]:
    return [decorate(p) for p in store.list_projects(limit)]


def get(project_id: str) -> dict | None:
    p = store.get_project(project_id)
    return decorate(p) if p else None


def _dataset_name(dataset_id: str) -> str:
    if not dataset_id:
        return ""
    prof = store.get_profile(dataset_id)
    return prof.filename if prof else dataset_id


def update(project_id: str, **fields) -> dict | None:
    # 先读旧值：判断「设计有没有真的变」必须在写入之前
    prev = store.get_project(project_id)
    if prev is None:
        return None
    p = store.update_project(project_id, **fields)
    if p is None:
        return None
    if fields.get("dataset_id") and prev.get("dataset_id") != fields["dataset_id"]:
        store.add_log(project_id, "dataset", "选定数据版本", _dataset_name(fields["dataset_id"]))
    if fields.get("design"):
        d = fields["design"]
        # 同一次论文运行会先 update 再 attach_paper，设计没变就别记两条
        if (prev.get("design") or {}) != d:
                store.add_log(
                project_id,
                "design",
                "更新研究设计",
                f"识别层级：{d.get('identification', '')}；问题：{(d.get('question') or '（未填）')[:40]}",
            )
    return decorate(p)


def confirm(project_id: str, stage: str) -> dict | None:
    """学生说「这一步我看过了」。系统产物再变，会自动退回「需要重新检查」。"""
    if stage not in {k for k, *_ in STAGES}:
        return None
    label = next(lb for k, lb, *_ in STAGES if k == stage)
    p = update(project_id, confirmed={stage: "ok"})
    if p is not None:
        store.add_log(project_id, "confirm", f"确认了「{label}」")
    return p


def record(project_id: str, kind: str, title: str, detail: str = "", data: dict | None = None) -> bool:
    return store.add_log(project_id, kind, title, detail, data) is not None


def note(project_id: str, text: str) -> dict | None:
    """学生自己记一句理由。档案里最有价值的就是这一段。"""
    text = (text or "").strip()
    if not text:
        return None
    if store.add_log(project_id, "note", "记下一条理由", text[:400]) is None:
        return None
    return get(project_id)


def _effect_core(run_id: str, spec) -> dict | None:
    """延伸分析卡片上的核心系数：只报这次分析真正估计的那一项。

    result.json 里是完整 body（含 steps）；老记录或手工构造的记录没有文件，
    就返回 None——宁可不显示，也不拿基准 OLS 的控制变量系数冒充。
    """
    try:
        body = json.loads((RUNS_DIR / run_id / "result.json").read_text(encoding="utf-8"))
    except Exception:
        return None
    kind = body.get("kind") or ""
    params = body.get("params") or {}
    if kind == "iv":
        name = (params.get("endog") or [""])[0]
    elif kind == "did":
        name = params.get("term") or ""
    elif kind == "rd":
        name = "_d"
    elif kind in {"interaction", "mediation"}:
        name = params.get("term") or (spec.x[0] if spec.x else "")
    else:
        return None
    if not name:
        return None
    steps = [s for s in (body.get("steps") or []) if s.get("result")]
    if not steps:
        return None
    for p in steps[-1]["result"].get("params") or []:
        if p.get("name") == name:
            return {"name": name, "coef": round(float(p["coef"]), 4), "p": round(float(p["pvalue"]), 4)}
    return None


def dossier(project_id: str) -> dict | None:
    """研究档案：这个项目用过什么数据、试过哪些设定、最后为什么这么定。"""
    p = get(project_id)
    if p is None:
        return None

    runs: list[dict] = []
    for rid in p.get("run_ids", []):
        rec = store.get_run(rid)
        if not rec:
            runs.append(
                {"run_id": rid, "status": "missing", "label": "运行记录已丢失", "n": None, "core": None,
                 "model": "", "y": "", "x": [], "se": "", "cluster": None}
            )
            continue
        res = rec["result"]
        kind = rec.get("kind") or ""
        core = _effect_core(rid, rec["spec"]) if kind else None
        if not kind and res:
            c = next((x for x in res.params if x.name.lower() not in {"const", "intercept"}), None)
            if c:
                core = {"name": c.name, "coef": round(c.coef, 4), "p": round(c.pvalue, 4)}
        runs.append(
            {
                "run_id": rid,
                "status": rec["status"],
                "label": res.estimator_label if res else "估计失败",
                "n": res.nobs if res else None,
                "core": core,
                "model": rec["spec"].model,
                "y": rec["spec"].y,
                "x": list(rec["spec"].x),
                "se": rec["spec"].se,
                "cluster": rec["spec"].cluster,
                # 延伸分析才有；普通估计是空串
                "kind": rec.get("kind") or "",
                "title": rec.get("title") or "",
            }
        )

    # 延伸分析不是「基准设定」：把它算进 final，会让人以为模型被改过，
    # 而且它的 x 里有派生列（x_x_size 之类），变量变化也会跟着算错。
    base = [r for r in runs if r["status"] == "ok" and not r.get("kind")]
    effects = [r for r in runs if r["status"] == "ok" and r.get("kind")]
    # 「最终采用的设定」只能来自基准估计。只有延伸分析时宁可不显示，
    # 也不能把 2SLS / DiD 的基准 OLS 结果当成「最终设定」。
    final = base[-1] if base else None
    first = base[0] if base else None
    added = [x for x in (final["x"] if final else []) if x not in (first["x"] if first else [])]
    dropped = [x for x in (first["x"] if first else []) if x not in (final["x"] if final else [])]

    did = p.get("dataset_id") or ""
    meta = next(
        (d.get("meta") or {} for d in store.list_datasets(include_archived=True) if d["dataset_id"] == did), {}
    )
    return {
        "project": {
            "project_id": p["project_id"],
            "title": p["title"],
            "question": p["question"],
            "paper_id": p.get("paper_id") or "",
        },
        "dataset": {"id": did, "name": _dataset_name(did)},
        "dataset_meta": {"sources": meta.get("sources") or [], "keys": meta.get("keys") or [],
                         "rows_before": meta.get("rows_before"), "rows_after": meta.get("rows_after")},
        "stage": p["stage"],
        "timeline": list(p.get("log") or []),
        "runs": runs,
        "effects": effects,
        "n_effects": len(effects),
        "n_failed": sum(1 for r in runs if r["status"] != "ok"),
        "final": final,
        "variable_changes": {"added": added, "dropped": dropped},
    }


def attach_run(project_id: str, run_id: str) -> dict | None:
    """挂一次估计，并把「用了什么设定、核心系数多少」记进档案。

    延伸分析（机制/异质性/识别）走同一个入口，但日志写成 explain：
    它不是「基准设定」，写进 run 会让人以为模型改过。
    """
    p = update(project_id, run_id=run_id)
    if p is None:
        return None
    rec = store.get_run(run_id)
    kind = (rec or {}).get("kind") or ""
    if rec and rec["status"] == "ok" and rec["result"]:
        r = rec["result"]
        core = next((x for x in r.params if x.name.lower() not in {"const", "intercept"}), None)
        detail = f"{r.estimator_label}，N = {r.nobs}"
        if core:
            detail += f"，{core.name} = {core.coef:.4f}（p = {core.pvalue:.4f}）"
        if kind:
            facts = ((rec.get("effect") or {}).get("facts") or [""])[0]
            store.add_log(
                project_id,
                "explain",
                f"延伸分析：{rec.get('title') or kind}",
                facts[:200],
                {"run_id": run_id, "kind": kind},
            )
        else:
            store.add_log(
                project_id,
                "run",
                "完成一次估计",
                detail,
                {
                    "run_id": run_id,
                    "model": r.model,
                    "y": rec["spec"].y,
                    "x": list(rec["spec"].x),
                    "se": rec["spec"].se,
                    "cluster": rec["spec"].cluster,
                },
            )
    else:
        store.add_log(
            project_id,
            "run_failed",
            "估计没有跑通",
            ((rec.get("error") or "未知错误")[:90] if rec else "找不到运行记录"),
            {"run_id": run_id},
        )
    return p


def attach_paper(project_id: str, paper_id: str, design: dict | None = None) -> dict | None:
    p = update(project_id, paper_id=paper_id, design=design)
    if p is not None:
        store.add_log(project_id, "paper", "生成论文初稿", paper_id)
    return p


def remove(project_id: str) -> bool:
    return store.delete_project(project_id)


# 每个阶段的「现在去做」按钮文案：动词要具体，别写「继续」
_ACTION = {
    "data": "去选数据",
    "design": "去写研究设计",
    "model": "去跑基准回归",
    "diagnose": "去看诊断",
    "robust": "做稳健性检验",
    "explain": "写下你的解读",
    "paper": "生成初稿",
}


def _last_run(proj: dict) -> dict | None:
    """只看基准估计。延伸分析（kind 非空）的结果不能当「当前模型」用——
    它的 diagnostics 是那一类检验的，不是基准模型的诊断。"""
    for rid in reversed(proj.get("run_ids") or []):
        rec = store.get_run(rid)
        if rec and rec["status"] == "ok" and rec["result"] and not rec.get("kind"):
            return rec
    return None


def _issues(proj: dict, key: str) -> list[dict]:
    """这一阶段「还有什么没解决」。只列能动手的，最多三条。

    主页不重复展示诊断细节，只回答「卡在哪」——细节留在计量页。
    """
    out: list[dict] = []

    if key == "data":
        did = proj.get("dataset_id") or ""
        row = next((d for d in store.list_datasets(include_archived=True) if d["dataset_id"] == did), None)
        meta = (row or {}).get("meta") or {}
        before, after = meta.get("rows_before"), meta.get("rows_after")
        if isinstance(before, list) and after:
            total = sum(x for x in before if isinstance(x, int))
            if total and after < total:
                out.append({"label": f"合并后少了 {total - after} 行（{total} → {after}）", "severity": "warn"})
            out.append({"label": f"由 {len(meta.get('sources') or [])} 份数据合并而成", "severity": "info"})
        if not did:
            out.append({"label": "还没有选定数据集", "severity": "warn"})

    elif key == "design":
        design = proj.get("design") or {}
        if not design:
            out.append({"label": "还没有填写研究设计", "severity": "warn"})
        else:
            try:
                from paper.design import ResearchDesign

                ready = ResearchDesign.model_validate(design).readiness()
                blocking = [m for m in ready.get("missing", []) if m.get("blocking")]
                for m in blocking[:2]:
                    out.append({"label": f"阻塞项：{m.get('label', '')}", "severity": "error"})
                rest = len(ready.get("missing", [])) - len(blocking)
                if rest > 0:
                    out.append({"label": f"另有 {rest} 项待补（不阻塞，但会写进空句）", "severity": "info"})
            except Exception:
                pass

    elif key in {"model", "diagnose"}:
        rec = _last_run(proj)
        if rec is None:
            out.append({"label": "还没有成功的估计", "severity": "warn"})
        else:
            bad = [d for d in rec["result"].diagnostics if d.verdict in {"warn", "bad"}]
            for d in bad[:2]:
                out.append({"label": d.label, "severity": "warn" if d.verdict == "warn" else "error"})
            if len(bad) > 2:
                out.append({"label": f"另有 {len(bad) - 2} 条诊断告警", "severity": "info"})
            if key == "diagnose" and not bad:
                out.append({"label": "诊断没有告警，确认一下就能过", "severity": "info"})

    elif key == "robust":
        rb = proj.get("robustness") or {}
        if not rb:
            out.append({"label": "还没有针对任何威胁做检验", "severity": "warn"})
        else:
            if rb.get("skipped"):
                out.append({"label": f"{len(rb['skipped'])} 条检验当前数据做不了", "severity": "info"})
            if rb.get("unstable"):
                out.append({"label": f"{rb['unstable']} 条检验方向与基准不一致", "severity": "warn"})
            out.append({"label": f"已做 {rb.get('done', 0)} 条", "severity": "info"})

    elif key == "explain":
        if not any(e.get("kind") == "explain" for e in (proj.get("log") or [])):
            out.append({"label": "还没有写下自己的解读", "severity": "warn"})

    elif key == "paper":
        if not proj.get("paper_id"):
            out.append({"label": "还没有生成初稿", "severity": "warn"})

    return out[:3]


def home(project_id: str) -> dict | None:
    """项目主页：一屏回答「我在哪、每步做了什么决定、还差什么、下一步去哪」。

    这是文档里「把研究项目做成核心对象」的落点——学生不必在数据 / 计量 / 论文 / 档案
    之间来回切换，因为每一阶段的结论、未解决问题和入口都在这里。
    """
    p = get(project_id)
    if p is None:
        return None

    log = p.get("log") or []
    did = p.get("dataset_id") or ""
    row = next((d for d in store.list_datasets(include_archived=True) if d["dataset_id"] == did), None)
    meta = (row or {}).get("meta") or {}

    stages = []
    for st in p["stage"]["stages"]:
        kinds = _STAGE_KINDS.get(st["key"], ())
        decisions = [e for e in log if e.get("kind") in kinds][-2:]
        stages.append(
            {
                **st,
                "action": _ACTION.get(st["key"], "去做"),
                "decisions": [
                    {"at": e.get("at", ""), "title": e.get("title", ""), "detail": e.get("detail", "")} for e in decisions
                ],
                "issues": _issues(p, st["key"]),
                # 每个阶段都标出「这一步用的是哪份数据」，避免看串
                "dataset": _dataset_name(did),
            }
        )

    return {
        "project": {
            "project_id": p["project_id"],
            "title": p["title"],
            "question": p["question"],
            "created_at": p.get("created_at", ""),
        },
        "dataset": {
            "id": did,
            "name": _dataset_name(did),
            "exists": bool(row),
            "kind": (row or {}).get("kind", ""),
            "rows": (row or {}).get("n_rows"),
            "cols": (row or {}).get("n_cols"),
            "sources": meta.get("sources") or [],
            "rows_before": meta.get("rows_before"),
            "rows_after": meta.get("rows_after"),
        },
        "stage": p["stage"],
        "stages": stages,
        "datasets": project_datasets(p),
        "next": p["stage"]["next"],
        "next_view": p["stage"]["next_view"],
    }


def project_datasets(proj: dict) -> list[dict]:
    """这个项目用了哪些数据。列表天然只有几份，不需要搜索和分组。"""
    ids = list(proj.get("dataset_ids") or [])
    primary = proj.get("dataset_id") or ""
    # 历史数据或中途失败会留下「有主数据、但列表里没有它」的半截状态，这里自愈
    if primary and primary not in ids:
        ids.insert(0, primary)
    rows = {d["dataset_id"]: d for d in store.list_datasets(include_archived=True)}
    out = []
    for did in ids:
        d = rows.get(did)
        if d is None:
            out.append({"dataset_id": did, "name": did, "rows": None, "cols": None, "kind": "", "is_primary": did == primary, "role": "文件已不在", "missing": True})
            continue
        out.append(
            {
                "dataset_id": did,
                "name": d["display_name"],
                "rows": d["n_rows"],
                "cols": d["n_cols"],
                "kind": d["kind"],
                "is_primary": did == primary,
                "role": "主分析数据" if did == primary else ("合并产物" if d["kind"] == "derived" else "待匹配"),
                "missing": bool(d.get("archived")),
            }
        )
    # 主分析数据永远排第一
    out.sort(key=lambda x: (not x["is_primary"],))
    return out


def attach_dataset(project_id: str, dataset_id: str) -> dict | None:
    """把一份数据挂到项目上。项目还没有主分析数据时，它就是主分析数据。"""
    proj = store.get_project(project_id)
    if proj is None:
        return None
    ids = list(proj.get("dataset_ids") or [])
    if dataset_id not in ids:
        ids.append(dataset_id)
    fields: dict = {"dataset_ids": ids}
    if not proj.get("dataset_id"):
        fields["dataset_id"] = dataset_id
    p = store.update_project(project_id, **fields)
    if p is None:
        return None
    store.add_log(project_id, "dataset", "把数据加入项目", _dataset_name(dataset_id))
    return decorate(p)


def detach_dataset(project_id: str, dataset_id: str) -> dict | None:
    """从项目里移除。移除的正好是主分析数据时，顺延到剩下第一份。"""
    proj = store.get_project(project_id)
    if proj is None:
        return None
    ids = [x for x in (proj.get("dataset_ids") or []) if x != dataset_id]
    fields: dict = {"dataset_ids": ids}
    if proj.get("dataset_id") == dataset_id:
        fields["dataset_id"] = ids[0] if ids else ""
    p = store.update_project(project_id, **fields)
    if p is None:
        return None
    store.add_log(project_id, "dataset", "从项目移除数据", _dataset_name(dataset_id))
    return decorate(p)


def mark_robust(project_id: str, summary: dict) -> dict | None:
    """学生做完（或看完）稳健性检验。产物是这份摘要，不是「点过按钮」。"""
    return update(project_id, robustness=summary)


def record_judgement(project_id: str, run_id: str, text: str, result: dict) -> dict | None:
    store.save_judgement(project_id, run_id, text, result)
    store.add_log(
        project_id,
        "explain",
        "写下了自己的解读",
        text[:200],
        {"run_id": run_id, "overall": result.get("overall"), "main_issue": result.get("main_issue", "")},
    )
    return get(project_id)


def summary() -> dict:
    rows = list_all(50)
    active = [r for r in rows if not r["stage"]["complete"]]
    return {
        "count": len(rows),
        "active": len(active),
        "items": rows[:5],
    }
