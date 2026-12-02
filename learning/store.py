"""学习档案存储。

单用户本地应用，用 JSON 文件而不是 SQLite：
- 无需数据库服务，零依赖；
- 写入是整体覆盖，不产生需要删除的临时文件；
- 数据量小（元信息 + 学习记录），完全够用。

生产多用户版本应替换为 PostgreSQL（同一套函数签名即可平移）。

记录的不是聊天次数，而是「掌握度 + 误解命中」——
这才是有教学意义的信号。掌握度用指数滑动平均更新，
避免一次答对就被判定为掌握。
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timedelta
from pathlib import Path

# 允许用环境变量指向别的存储文件：测试与多实例部署都靠它做隔离
STORE_PATH = Path(
    os.environ.get("FIN_STORE_PATH", Path(__file__).resolve().parent.parent / "data" / "tutor.json")
)
USER_ID = "local"
MAX_MESSAGES = 400

_LOCK = threading.RLock()
_CACHE: dict | None = None

_EMPTY = {
    "datasets": {},
    "runs": {},
    "judgements": [],
    "messages": [],
    "mastery": {},
    "misconceptions": {},
    "attempts": [],
    "projects": {},
}

MAX_ATTEMPTS = 500


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _blank() -> dict:
    return json.loads(json.dumps(_EMPTY))


def _backup_corrupt(raw: str) -> None:
    """档案解析失败时先留一份原件，再以空档案继续——不能直接覆盖掉。"""
    path = STORE_PATH.with_name(f"{STORE_PATH.name}.corrupt-{datetime.now():%Y%m%d-%H%M%S}")
    try:
        path.write_text(raw, encoding="utf-8")
    except Exception as exc:
        raise RuntimeError(f"学习档案损坏且无法备份：{STORE_PATH}") from exc


def _load() -> dict:
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    if STORE_PATH.exists():
        raw = STORE_PATH.read_text(encoding="utf-8")
        try:
            data = json.loads(raw or "{}")
            if not isinstance(data, dict):
                raise ValueError("档案顶层不是对象")
        except Exception:
            _backup_corrupt(raw)
            data = {}
        merged = _blank()
        for k, v in merged.items():
            merged[k] = data.get(k, v)
        if _migrate(merged):
            _CACHE = merged
            _save()
            return _CACHE
        _CACHE = merged
    else:
        _CACHE = _blank()
    return _CACHE


def _save() -> None:
    data = _load()
    STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    # 先写临时文件再原子替换：直接覆盖时进程中断会留下半截 JSON，
    # 下次启动会把它当损坏档案，等于一次写坏丢掉全部记录。
    tmp = STORE_PATH.with_name(STORE_PATH.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, STORE_PATH)


def _migrate(d: dict) -> bool:
    """把旧版 {topic: {score, attempts}} 迁移成 {topic: {dimension: {...}}}。

    旧数据没有维度信息，统一记到 conceptual 下，避免历史记录丢失。
    同时给老数据集补齐列表需要的字段（来源 / 显示名 / 归档 / 最近使用）。
    """
    changed = False
    for topic, row in list(d.get("mastery", {}).items()):
        if "score" in row:
            d["mastery"][topic] = {
                "conceptual": {
                    "score": float(row.get("score", 0.5)),
                    "attempts": int(row.get("attempts", 0)),
                    "updated_at": row.get("updated_at", _now()),
                    "next_review": row.get("updated_at", _now()),
                }
            }
            changed = True

    for row in d.get("datasets", {}).values():
        name = str(row.get("filename", ""))
        if "kind" not in row:
            # 合并产物是中间数据，不该和上传的原始数据混在一起
            row["kind"] = "derived" if name.startswith("merged_") else "upload"
            changed = True
        for key, default in (
            ("display_name", name),
            ("archived", False),
            ("last_used_at", row.get("created_at", "")),
        ):
            if key not in row:
                row[key] = default
                changed = True

    # 阶段从 4 个扩到 7 个：estimate 拆成 model / diagnose，并新增 robust / explain
    for row in d.get("projects", {}).values():
        conf = row.get("confirmed")
        if isinstance(conf, dict) and "estimate" in conf:
            conf["model"] = conf.pop("estimate")
            changed = True
        for key, default in (("robustness", {}), ("judgements", []), ("log", [])):
            if key not in row:
                row[key] = default
                changed = True
        # 数据归属：老项目把「当前在用的那份」补进列表，其余留在全局，靠「从已有数据添加」引入
        if "dataset_ids" not in row:
            row["dataset_ids"] = [row["dataset_id"]] if row.get("dataset_id") else []
            changed = True

    # 使用序号：秒级时间戳无法区分同一秒内的先后，排序需要它才稳定
    if any("used_seq" not in r for r in d.get("datasets", {}).values()):
        ordered = sorted(d.get("datasets", {}).values(), key=lambda r: r.get("created_at", ""))
        for i, row in enumerate(ordered, 1):
            row["used_seq"] = i
        changed = True
    return changed


def init_db() -> None:
    with _LOCK:
        _load()
        _save()


# ---------------- datasets ----------------
def save_dataset(profile, kind: str = "upload", meta: dict | None = None) -> None:
    """存一份数据集画像。kind: upload（上传/示例）/ derived（合并生成）。

    同一个 dataset_id 再次保存时保留原来的显示名与创建时间——
    重复上传同一份文件不该在列表里变成"新的一条"。
    """
    with _LOCK:
        d = _load()
        prev = d["datasets"].get(profile.dataset_id) or {}
        seq = 1 + max((r.get("used_seq", 0) for k, r in d["datasets"].items() if k != profile.dataset_id), default=0)
        d["datasets"][profile.dataset_id] = {
            "dataset_id": profile.dataset_id,
            "filename": profile.filename,
            "display_name": prev.get("display_name") or profile.filename,
            "n_rows": profile.n_rows,
            "n_cols": profile.n_cols,
            "created_at": prev.get("created_at") or _now(),
            "last_used_at": _now(),
            "used_seq": seq,
            "kind": kind,
            "archived": prev.get("archived", False),
            "meta": meta if meta is not None else prev.get("meta", {}),
            "profile_json": profile.model_dump_json(),
        }
        _save()


def _slim(row: dict) -> dict:
    try:
        columns = [c["name"] for c in json.loads(row["profile_json"]).get("columns", [])]
    except Exception:
        columns = []
    return {
        "dataset_id": row["dataset_id"],
        "filename": row["filename"],
        "display_name": row.get("display_name") or row["filename"],
        "n_rows": row["n_rows"],
        "n_cols": row["n_cols"],
        "created_at": row["created_at"],
        "last_used_at": row.get("last_used_at", ""),
        "kind": row.get("kind", "upload"),
        "archived": bool(row.get("archived")),
        "meta": row.get("meta", {}),
        "columns": columns,
    }


def list_datasets(include_archived: bool = False) -> list[dict]:
    """按最近使用排序。归档的不出现在列表里，但数据还在。"""
    with _LOCK:
        d = _load()
        rows = [r for r in d["datasets"].values() if include_archived or not r.get("archived")]
    rows.sort(key=lambda r: (r.get("used_seq", 0), r.get("created_at", "")), reverse=True)
    return [_slim(r) for r in rows]


def touch_dataset(dataset_id: str) -> None:
    """记一次使用。列表按它排序，所以「刚用过的那份」总在最上面。"""
    with _LOCK:
        d = _load()
        row = d["datasets"].get(dataset_id)
        if row is not None:
            row["last_used_at"] = _now()
            row["used_seq"] = 1 + max((r.get("used_seq", 0) for r in d["datasets"].values()), default=0)
            _save()


def patch_dataset(dataset_id: str, **fields) -> dict | None:
    """改显示名或归档状态。归档是软删除：记录和数据文件都留着，可以恢复。"""
    with _LOCK:
        d = _load()
        row = d["datasets"].get(dataset_id)
        if row is None:
            return None
        for key in ("display_name", "archived"):
            if fields.get(key) is not None:
                row[key] = fields[key]
        _save()
        return _slim(row)


def get_profile(dataset_id: str):
    from finmetrics.schema import DatasetProfile

    with _LOCK:
        row = _load()["datasets"].get(dataset_id)
    if not row:
        return None
    return DatasetProfile.model_validate_json(row["profile_json"])


# ---------------- runs ----------------
# extra 里只允许这几个键：延伸分析的代码与摘要，普通估计不写
_RUN_EXTRA = ("code", "effect_kind", "effect_title", "effect_json")


def save_run(record, extra: dict | None = None) -> None:
    """存一条运行记录。

    extra 用于延伸分析（机制/异质性/识别）：它们不是「一个设定一个结果」，
    但同样要能复现，所以把可复现代码和摘要一起存下来。
    普通估计不传 extra，老记录也不会有这些字段——读的时候按缺失处理。
    """
    with _LOCK:
        d = _load()
        row = {
            "run_id": record.run_id,
            "dataset_id": record.dataset_id,
            "spec_json": record.spec.model_dump_json(),
            "status": record.status,
            "error": record.error or "",
            "result_json": record.result.model_dump_json() if record.result else "",
            "created_at": record.started_at or _now(),
        }
        for k in _RUN_EXTRA:
            if extra and extra.get(k):
                row[k] = extra[k]
        d["runs"][record.run_id] = row
        _save()


def list_runs(limit: int = 20) -> list[dict]:
    with _LOCK:
        rows = sorted(_load()["runs"].values(), key=lambda r: r["created_at"], reverse=True)[:limit]
    return [
        {k: r.get(k, "") for k in ("run_id", "dataset_id", "status", "created_at", "effect_kind", "effect_title")}
        for r in rows
    ]


def get_run(run_id: str):
    import json as _json

    from finmetrics.schema import EstimateResult, ModelSpec

    with _LOCK:
        row = _load()["runs"].get(run_id)
    if not row:
        return None
    effect = None
    if row.get("effect_json"):
        try:
            effect = _json.loads(row["effect_json"])
        except Exception:
            effect = None
    return {
        "run_id": row["run_id"],
        "dataset_id": row["dataset_id"],
        "spec": ModelSpec.model_validate_json(row["spec_json"]),
        "status": row["status"],
        "error": row.get("error", ""),
        "result": EstimateResult.model_validate_json(row["result_json"]) if row["result_json"] else None,
        # 延伸分析才有的字段；普通估计返回空字符串 / None
        "code": row.get("code", ""),
        "kind": row.get("effect_kind", ""),
        "title": row.get("effect_title", ""),
        "effect": effect,
    }


# ---------------- learning ----------------
def log_message(role: str, content: str, intent: str = "") -> None:
    with _LOCK:
        d = _load()
        d["messages"].append({"role": role, "content": content[:4000], "intent": intent, "created_at": _now()})
        if len(d["messages"]) > MAX_MESSAGES:
            d["messages"] = d["messages"][-MAX_MESSAGES:]
        _save()


def bump_mastery(topic: str, delta: float, dimension: str = "conceptual", correct: bool | None = None) -> float:
    """按维度更新掌握度，并安排下一次复习。

    指数滑动平均：新证据权重 0.4，避免单次表现过度影响判断。
    间隔策略（简化 SM-2）：答对则间隔按 1 → 3 → 7 → 16 天拉长，答错回到 1 天。
    """
    with _LOCK:
        d = _load()
        topic_row = d["mastery"].get(topic) or {}
        row = topic_row.get(dimension)
        if row is None:
            score = 0.5 + 0.4 * delta
            attempts = 1
            prev_interval = 0
        else:
            score = 0.6 * float(row["score"]) + 0.4 * (0.5 + 0.5 * delta)
            attempts = int(row["attempts"]) + 1
            prev_interval = int(row.get("interval_days", 0))
        score = max(0.0, min(1.0, score))

        if correct is False:
            interval = 1
        else:
            interval = 1 if prev_interval == 0 else min(int(prev_interval * 2.4) or 1, 30)
        topic_row[dimension] = {
            "score": score,
            "attempts": attempts,
            "updated_at": _now(),
            "interval_days": interval,
            "next_review": (datetime.now() + timedelta(days=interval)).isoformat(timespec="seconds"),
        }
        d["mastery"][topic] = topic_row
        _save()
    return score


def topic_mastery(topic: str) -> float | None:
    """这个知识点的平均掌握度。讲解难度按它调整，而不是只看当前这句话。"""
    with _LOCK:
        dims = _load()["mastery"].get(topic) or {}
    scores = [float(v["score"]) for v in dims.values() if isinstance(v, dict)]
    return sum(scores) / len(scores) if scores else None


def log_misconception(key: str, topic: str, evidence: dict | None = None) -> int:
    """记一次误解命中。带证据：哪道题、答了什么、哪个维度。

    只累计次数没有诊断价值——「错了 3 次」和「在哪类情境下错」是两件事。
    """
    with _LOCK:
        d = _load()
        row = d["misconceptions"].get(key) or {"hits": 0, "topic": topic, "evidence": []}
        row["hits"] = int(row["hits"]) + 1
        row["last_seen"] = _now()
        if evidence:
            row["evidence"] = [*row.get("evidence", []), {**evidence, "at": _now()}][-5:]
        d["misconceptions"][key] = row
        _save()
        return int(row["hits"])


def profile_summary() -> dict:
    from tutor import knowledge
    from tutor import misconceptions as mc

    with _LOCK:
        d = _load()
        mastery = dict(d["mastery"])
        mis = dict(d["misconceptions"])

    from tutor.problems import DIMENSIONS, DIMENSION_LABEL

    attempts = list(d.get("attempts", []))
    by_topic: dict[str, list[dict]] = {}
    for a in attempts:
        by_topic.setdefault(a.get("topic", ""), []).append(a)

    topics = []
    for topic, dims in mastery.items():
        concept = knowledge.get(topic)
        flat = {k: v for k, v in dims.items() if isinstance(v, dict)}
        scores = [float(v.get("score", 0.5)) for v in flat.values()]
        overall = sum(scores) / len(scores) if scores else 0.5
        topics.append(
            {
                "topic": topic,
                "name": concept.name if concept else topic,
                "mastery": round(overall, 3),
                "attempts": sum(int(v.get("attempts", 0)) for v in flat.values()),
                "updated_at": max((v.get("updated_at", "") for v in flat.values()), default=""),
                "dimensions": {
                    d: {
                        "label": DIMENSION_LABEL[d],
                        "score": round(float(flat[d].get("score", 0.5)), 3),
                        "attempts": int(flat[d].get("attempts", 0)),
                        "next_review": flat[d].get("next_review", ""),
                    }
                    for d in DIMENSIONS
                    if d in flat
                },
                "weakest": min(
                    ((d, float(flat[d].get("score", 0.5))) for d in DIMENSIONS if d in flat),
                    key=lambda x: x[1],
                    default=("", 0.5),
                )[0],
                "explain": _explain(topic, flat, by_topic.get(topic, [])),
            }
        )
    topics.sort(key=lambda t: t["mastery"])
    mis_list = []
    for key, row in sorted(mis.items(), key=lambda kv: -kv[1]["hits"]):
        m = mc.by_key(key)
        mis_list.append(
            {
                "key": key,
                "title": m.title if m else key,
                "topic": row.get("topic", ""),
                "hits": int(row["hits"]),
                "last_seen": row.get("last_seen", ""),
                "evidence": row.get("evidence", [])[-3:],
            }
        )
    return {"topics": topics, "misconceptions": mis_list, "weak_topics": [t for t in topics if t["mastery"] < 0.45]}


def _explain(topic: str, flat: dict, rows: list[dict]) -> dict:
    """这个分数是怎么来的：答了几题、对了几题、最弱在哪一维、什么时候该复习。"""
    from tutor.problems import DIMENSION_LABEL

    right = sum(1 for r in rows if r.get("correct") is True)
    wrong = sum(1 for r in rows if r.get("correct") is False)
    partial = len(rows) - right - wrong  # 简答题只给覆盖度，不算对错
    weak = min(((k, float(v.get("score", 0.5))) for k, v in flat.items()), key=lambda x: x[1], default=("", 0))
    reviews = sorted(v.get("next_review", "") for v in flat.values() if v.get("next_review"))
    if not rows:
        summary = "还没有答题记录，分数来自历史数据迁移"
    else:
        summary = (
            f"答 {len(rows)} 题，对 {right} 题"
            + (f"、错 {wrong} 题" if wrong else "")
            + (f"、待自评 {partial} 题" if partial else "")
            + (f"；最弱的是「{DIMENSION_LABEL.get(weak[0], '')}」（{weak[1]:.0%}）" if weak[0] else "")
        )
    return {
        "answered": len(rows),
        "correct": right,
        "wrong": wrong,
        "weakest": DIMENSION_LABEL.get(weak[0], ""),
        "weakest_score": round(weak[1], 3),
        "next_review": reviews[0] if reviews else "",
        "summary": summary,
    }


def log_attempt(topic: str, dimension: str, problem_id: str, score: float, correct: bool | None) -> None:
    with _LOCK:
        d = _load()
        d.setdefault("attempts", []).append(
            {
                "topic": topic,
                "dimension": dimension,
                "problem_id": problem_id,
                "score": round(float(score), 3),
                "correct": correct,
                "at": _now(),
            }
        )
        if len(d["attempts"]) > MAX_ATTEMPTS:
            d["attempts"] = d["attempts"][-MAX_ATTEMPTS:]
        _save()


def recent_attempts(limit: int = 20) -> list[dict]:
    with _LOCK:
        rows = list(_load().get("attempts", []))
    return list(reversed(rows[-limit:]))


def attempted_problem_ids(limit: int = 60) -> set[str]:
    with _LOCK:
        rows = _load().get("attempts", [])
    return {r["problem_id"] for r in rows[-limit:]}


# ---------------- 研究项目（Research Workspace） ----------------
def create_project(title: str, question: str = "", dataset_id: str | None = None) -> dict:
    import uuid

    with _LOCK:
        d = _load()
        pid = f"p-{uuid.uuid4().hex[:8]}"
        row = {
            "project_id": pid,
            "title": title.strip() or "未命名研究",
            "question": question.strip(),
            "dataset_id": dataset_id or "",
            "design": {},
            "run_ids": [],
            "paper_id": "",
            # 每个阶段的确认状态：缺省=没确认过，ok=学生确认过，stale=产物变了要重看
            "confirmed": {},
            "dataset_ids": [],
            # 只追加的决策日志：档案页据此回答「我为什么最后这么定」
            "log": [],
            "created_at": _now(),
            "updated_at": _now(),
        }
        d["projects"][pid] = row
        _save()
    return dict(row)


def save_judgement(project_id: str, run_id: str, text: str, result: dict) -> dict:
    """记一次「学生先写解释、系统按四维评分」。只追加，供成长曲线与档案使用。"""
    row = {"at": _now(), "project_id": project_id, "run_id": run_id, "text": text[:800], "result": result}
    with _LOCK:
        d = _load()
        d.setdefault("judgements", []).append(row)
        d["judgements"] = d["judgements"][-300:]
        if project_id and project_id in d.get("projects", {}):
            proj = d["projects"][project_id]
            proj.setdefault("judgements", []).append({"at": row["at"], "run_id": run_id, "overall": result.get("overall", 0)})
            proj["judgements"] = proj["judgements"][-50:]
        _save()
    return row


def list_judgements(limit: int = 50) -> list[dict]:
    with _LOCK:
        return list(_load().get("judgements", []))[-limit:]


def add_log(project_id: str, kind: str, title: str, detail: str = "", data: dict | None = None) -> dict | None:
    """记一条决策。只追加，不修改——档案要能还原当时是怎么想的。"""
    with _LOCK:
        d = _load()
        row = d["projects"].get(project_id)
        if row is None:
            return None
        row.setdefault("log", []).append(
            {"at": _now(), "kind": kind, "title": title, "detail": detail, "data": data or {}}
        )
        row["log"] = row["log"][-200:]
        _save()
        return dict(row)


def list_projects(limit: int = 50) -> list[dict]:
    with _LOCK:
        rows = sorted(_load()["projects"].values(), key=lambda r: r["updated_at"], reverse=True)
    return [dict(r) for r in rows[:limit]]


def get_project(project_id: str) -> dict | None:
    with _LOCK:
        row = _load()["projects"].get(project_id)
    return dict(row) if row else None


# 换掉产物 → 之前的确认就过期了，要学生重新看一眼
_STAGE_OF_FIELD = {"dataset_id": "data", "design": "design", "paper_id": "paper"}

# 阶段是有先后依赖的：换了数据，后面基于它的诊断和结论全部作废。
# 这里按顺序级联降级，而不是只降当前那一个。
_STAGE_ORDER = ("data", "design", "model", "diagnose", "robust", "explain", "paper")


def _stale(row: dict, stage: str) -> None:
    if stage not in _STAGE_ORDER:
        return
    for key in _STAGE_ORDER[_STAGE_ORDER.index(stage):]:
        if row.get("confirmed", {}).get(key) == "ok":
            row["confirmed"][key] = "stale"


def update_project(project_id: str, **fields) -> dict | None:
    with _LOCK:
        d = _load()
        row = d["projects"].get(project_id)
        if row is None:
            return None
        for k, v in fields.items():
            if v is None:
                continue
            if k == "run_id":
                if v not in row["run_ids"]:
                    row["run_ids"].append(v)
                    # 新的估计 = 新的诊断与稳健性判断，旧确认作废
                    _stale(row, "diagnose")
            elif k in _STAGE_OF_FIELD:
                if row.get(k) != v:
                    _stale(row, _STAGE_OF_FIELD[k])
                row[k] = v
            elif k in {"robustness", "design_readiness", "dataset_ids"}:
                # 数据归属只是「这个项目用哪些文件」，不改变分析结论，所以不触发失效
                row[k] = list(v) if isinstance(v, list) else v
            elif k == "title" or k == "question":
                row[k] = v
            elif k == "confirmed":
                row["confirmed"].update(v)
        row["updated_at"] = _now()
        _save()
        return dict(row)


def delete_project(project_id: str) -> bool:
    """软删除：移到 projects_trash，保留可追溯性。"""
    with _LOCK:
        d = _load()
        row = d["projects"].pop(project_id, None)
        if row is None:
            return False
        d.setdefault("projects_trash", {})[project_id] = row
        _save()
        return True


def due_reviews(limit: int = 10) -> list[dict]:
    """到期该复习的知识点（按到期时间升序）。"""
    from tutor.problems import DIMENSION_LABEL
    from tutor import knowledge as kb

    now = _now()
    with _LOCK:
        d = _load()
        mastery = dict(d["mastery"])
    out = []
    for topic, dims in mastery.items():
        for dim, row in dims.items():
            if not isinstance(row, dict):
                continue
            nxt = row.get("next_review", "")
            if nxt and nxt <= now:
                concept = kb.get(topic)
                out.append(
                    {
                        "topic": topic,
                        "name": concept.name if concept else topic,
                        "dimension": dim,
                        "dimension_label": DIMENSION_LABEL.get(dim, dim),
                        "score": round(float(row.get("score", 0.5)), 3),
                        "next_review": nxt,
                        "overdue_days": _days_between(nxt, now),
                    }
                )
    out.sort(key=lambda r: r["next_review"])
    return out[:limit]


def _days_between(a: str, b: str) -> int:
    try:
        return max(0, (datetime.fromisoformat(b) - datetime.fromisoformat(a)).days)
    except ValueError:
        return 0


def recent_messages(limit: int = 20) -> list[dict]:
    with _LOCK:
        msgs = _load()["messages"]
    return list(msgs[-limit:])
