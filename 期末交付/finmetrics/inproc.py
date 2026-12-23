"""把一次估计落成可复现记录（进程内快速模式）。

与 execute() 的区别只在隔离强度：execute() 走子进程沙箱（禁网 + 资源上限），
execute_inproc() 在当前进程内直接估计。两者写出的审计文件完全一致：
input.* / spec.json / analysis.py / result.json / meta.json。
稳健性检验要批量跑十几个设定，用快速模式避免每次付 2~3 秒的解释器启动成本；
基准回归仍然走完整沙箱。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .dataio import load_dataframe, resolve_dataset
from .registry import estimate
from .schema import EstimateResult, ModelSpec, RunRecord

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RUNS_DIR = Path(os.environ.get("FIN_RUNS_DIR", PROJECT_ROOT / "data" / "runs"))


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def execute_inproc(
    dataset_id: str,
    spec: ModelSpec,
    script: str = "",
    isolation: str = "in-process（稳健性检验批量模式，文件审计一致）",
) -> RunRecord:
    src = resolve_dataset(dataset_id)
    run_id = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    workdir = RUNS_DIR / run_id
    workdir.mkdir(parents=True, exist_ok=True)

    data_copy = workdir / f"input{src.suffix.lower()}"
    shutil.copyfile(src, data_copy)
    (workdir / "spec.json").write_text(spec.model_dump_json(indent=2), encoding="utf-8")
    if script:
        (workdir / "analysis.py").write_text(script, encoding="utf-8")

    started = _now()
    t0 = time.perf_counter()
    result: EstimateResult | None = None
    error: str | None = None
    try:
        df = load_dataframe(data_copy)
        result = estimate(df, spec)
        (workdir / "result.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    # 与沙箱模式保持同一套审计文件：成功也要留空日志，别让下游按文件存在性判断失败
    (workdir / "stdout.log").write_text("", encoding="utf-8")
    (workdir / "stderr.log").write_text(error or "", encoding="utf-8")
    duration = int((time.perf_counter() - t0) * 1000)
    finished = _now()

    meta = {
        "run_id": run_id,
        "dataset_id": dataset_id,
        "dataset_sha256_16": _file_hash(data_copy),
        "started_at": started,
        "finished_at": finished,
        "duration_ms": duration,
        "returncode": 0 if result is not None else 1,
        "timed_out": False,
        "isolation": isolation,
    }
    (workdir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    return RunRecord(
        run_id=run_id,
        dataset_id=dataset_id,
        spec=spec,
        status="ok" if result is not None else "failed",
        result=result,
        error=error,
        artifacts={
            "dir": str(workdir),
            "script": str(workdir / "analysis.py") if (workdir / "analysis.py").exists() else "",
            "stdout": str(workdir / "stdout.log"),
            "stderr": str(workdir / "stderr.log"),
            "result": str(workdir / "result.json") if result is not None else "",
            "meta": str(workdir / "meta.json"),
        },
        started_at=started,
        finished_at=finished,
        duration_ms=duration,
    )
