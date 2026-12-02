"""数据血缘：每个分析数据集都能追溯回「从哪来、做了什么」。

合并出来的数据集如果只留一个文件名，两周后没人说得清它是怎么来的。
这里把来源、处理步骤、行数变化一起落盘，和运行记录一样属于审计产物。
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

LINEAGE_DIR = Path(os.environ.get("FIN_LINEAGE_DIR", Path(__file__).resolve().parent.parent / "data" / "lineage"))


def record(dataset_id: str, *, sources: list[dict], steps: list[dict], rows: int, cols: int) -> dict:
    """记一条血缘。sources 是上游数据集，steps 是按顺序执行的处理。"""
    body = {
        "dataset_id": dataset_id,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "sources": sources,
        "steps": steps,
        "rows": rows,
        "cols": cols,
    }
    LINEAGE_DIR.mkdir(parents=True, exist_ok=True)
    (LINEAGE_DIR / f"{dataset_id}.json").write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8")
    return body


def get(dataset_id: str) -> dict | None:
    path = LINEAGE_DIR / f"{dataset_id}.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
