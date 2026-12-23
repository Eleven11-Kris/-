"""分析执行器：把一次估计变成可复现的运行记录。

每次运行都会在 data/runs/<run_id>/ 下留下：
  input.<ext>   本次实际使用的数据副本（授权范围）
  spec.json     模型设定
  analysis.py   实际执行的脚本
  stdout/stderr 运行日志
  result.json   结构化结果
  meta.json     时间、耗时、数据指纹、软件版本
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .dataio import resolve_dataset
from .sandbox import run_script
from .schema import EstimateResult, ModelSpec, RunRecord

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RUNS_DIR = Path(os.environ.get("FIN_RUNS_DIR", PROJECT_ROOT / "data" / "runs"))

ANALYSIS_TEMPLATE = '''
"""自动生成的可复现分析脚本 —— 请勿手改，改模型设定请重新运行。"""
import json
from pathlib import Path

import pandas as pd

from finmetrics.dataio import load_dataframe
from finmetrics.registry import estimate
from finmetrics.schema import ModelSpec

HERE = Path(__file__).resolve().parent
spec = ModelSpec(**json.loads((HERE / "spec.json").read_text(encoding="utf-8")))
data_file = next(p for p in HERE.iterdir() if p.stem == "input" and p.suffix != ".json")
df = load_dataframe(data_file)

res = estimate(df, spec)
(HERE / "result.json").write_text(res.model_dump_json(indent=2), encoding="utf-8")
print(f"[ok] {res.estimator_label} | N={res.nobs} | {res.formula}")
'''


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _isolation_mode() -> str:
    """默认进程内：这是本地单用户教学工具，模型代码由工具生成、不是学生手写。

    严格模式仍保留：设置 FIN_RUN_ISOLATION=process，回到禁网 + 资源上限的子进程沙箱。
    """
    mode = (os.environ.get("FIN_RUN_ISOLATION") or "inproc").strip().lower()
    return "process" if mode in {"process", "sandbox", "strict"} else "inproc"


def execute(dataset_id: str, spec: ModelSpec, timeout: int = 120) -> RunRecord:
    if _isolation_mode() == "inproc":
        from .inproc import execute_inproc

        return execute_inproc(
            dataset_id,
            spec,
            script=ANALYSIS_TEMPLATE,
            isolation="in-process（快速模式；FIN_RUN_ISOLATION=process 可切回沙箱）",
        )

    src = resolve_dataset(dataset_id)
    run_id = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    workdir = RUNS_DIR / run_id
    workdir.mkdir(parents=True, exist_ok=True)

    data_copy = workdir / f"input{src.suffix.lower()}"
    shutil.copyfile(src, data_copy)
    (workdir / "spec.json").write_text(spec.model_dump_json(indent=2), encoding="utf-8")

    started = _now()
    sandbox_res = run_script(ANALYSIS_TEMPLATE, workdir, timeout=timeout)
    finished = _now()

    result: EstimateResult | None = None
    error: str | None = None
    result_path = workdir / "result.json"
    if sandbox_res.ok and result_path.exists():
        try:
            result = EstimateResult.model_validate_json(result_path.read_text(encoding="utf-8"))
        except Exception as exc:  # pragma: no cover
            error = f"结果解析失败：{exc}"
    else:
        tail = (sandbox_res.stderr or "").strip().splitlines()[-12:]
        error = "\n".join(tail) if tail else "分析未产生结果（可能超时或被沙箱终止）"

    meta = {
        "run_id": run_id,
        "dataset_id": dataset_id,
        "dataset_sha256_16": _file_hash(data_copy),
        "started_at": started,
        "finished_at": finished,
        "duration_ms": sandbox_res.duration_ms,
        "returncode": sandbox_res.returncode,
        "timed_out": sandbox_res.timed_out,
        "isolation": "process-level（禁网 + 资源上限 + 独立目录）",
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
            "script": str(workdir / "analysis.py"),
            "stdout": str(workdir / "stdout.log"),
            "stderr": str(workdir / "stderr.log"),
            "result": str(result_path) if result_path.exists() else "",
            "meta": str(workdir / "meta.json"),
        },
        started_at=started,
        finished_at=finished,
        duration_ms=sandbox_res.duration_ms,
    )


def load_run(run_id: str) -> RunRecord | None:
    workdir = RUNS_DIR / run_id
    if not workdir.exists():
        return None
    spec = ModelSpec.model_validate_json((workdir / "spec.json").read_text(encoding="utf-8"))
    meta = json.loads((workdir / "meta.json").read_text(encoding="utf-8")) if (workdir / "meta.json").exists() else {}
    result = None
    rp = workdir / "result.json"
    if rp.exists():
        result = EstimateResult.model_validate_json(rp.read_text(encoding="utf-8"))
    return RunRecord(
        run_id=run_id,
        dataset_id=meta.get("dataset_id", ""),
        spec=spec,
        status="ok" if result else "failed",
        result=result,
        error=None if result else "无结果文件",
        artifacts={"dir": str(workdir)},
        started_at=meta.get("started_at", ""),
        finished_at=meta.get("finished_at", ""),
        duration_ms=int(meta.get("duration_ms", 0)),
    )


def list_runs(limit: int = 30) -> list[dict]:
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    out = []
    for d in sorted([p for p in RUNS_DIR.iterdir() if p.is_dir() and not p.name.startswith("_")], reverse=True)[:limit]:
        meta_path = d / "meta.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        out.append(
            {
                "run_id": d.name,
                "dataset_id": meta.get("dataset_id", ""),
                "duration_ms": meta.get("duration_ms", 0),
                "finished_at": meta.get("finished_at", ""),
                "has_result": (d / "result.json").exists(),
            }
        )
    return out


def export_code(spec: ModelSpec, df_columns: list[str] | None = None) -> str:
    """给学生带走的手写代码 —— 与工具内部走同一套库，方便对照。"""
    xs = ", ".join(f'"{c}"' for c in spec.x)
    if spec.model == "ols":
        cov = {
            "nonrobust": "",
            "robust": '.fit(cov_type="HC1")',
            "cluster": f'.fit(cov_type="cluster", cov_kwds={{"groups": df["{spec.cluster}"]}})',
        }[spec.se]
        return f'''import pandas as pd
import statsmodels.api as sm

df = pd.read_csv("your_data.csv")
X = sm.add_constant(df[[{xs}]])
y = df["{spec.y}"]

model = sm.OLS(y, X){cov or ".fit()"}
print(model.summary())
'''
    panel = f'panel = df.set_index(["{spec.entity}", "{spec.time}"]).sort_index()\nX = sm.add_constant(panel[[{xs}]])\ny = panel["{spec.y}"]\n'
    if spec.model == "panel_fe":
        body = f'res = PanelOLS(y, X, entity_effects={spec.entity_effects}, time_effects={spec.time_effects}).fit(cov_type="clustered", cluster_entity=True)'
    elif spec.model == "panel_pooled":
        body = 'res = PooledOLS(y, X).fit(cov_type="clustered", cluster_entity=True)'
    else:
        body = 'res = RandomEffects(y, X).fit(cov_type="clustered", cluster_entity=True)'
    return f'''import pandas as pd
import statsmodels.api as sm
from linearmodels.panel import PanelOLS, PooledOLS, RandomEffects

df = pd.read_csv("your_data.csv")
{panel}
# 注意：linearmodels 不会自动加常数项，必须自己 add_constant
{body}
print(res.summary)
'''
