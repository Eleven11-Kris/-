"""论文流水线：研究设计 → 估计 → 稳健性 → 表格 → 正文 → 完整性审计 → 定稿。

子模块按需加载（PEP 562）。原因很实际：`export` 依赖可选的 `python-docx`，
如果这里全量 import，缺这一个可选依赖就会让整个应用起不来——
服务端连教学、计量、练习都用不了，只为导出一份 Word。
"""

from __future__ import annotations

import importlib

__all__ = ["battery", "design", "draft", "export", "integrity", "jfkb", "pipeline", "tables"]


def __getattr__(name: str):
    if name in __all__:
        module = importlib.import_module(f"paper.{name}")
        globals()[name] = module
        return module
    raise AttributeError(f"module 'paper' has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(__all__)
