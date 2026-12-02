"""可选依赖缺失时，应用必须仍然能启动。

这一条是真实事故的护栏：`.venv` 里没有 python-docx，而 `paper/__init__.py`
全量 import 子模块，导致 `app.main` 一导入就 ModuleNotFoundError，
服务起不来、页面打不开——但缺的只是一个导出 Word 用的可选库。
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _run_without_docx(code: str) -> subprocess.CompletedProcess:
    """在子进程里屏蔽 docx，再执行给定代码。"""
    blocker = textwrap.dedent(
        """
        import sys

        class _Block:
            def find_module(self, name, path=None):
                return self if name == "docx" or name.startswith("docx.") else None

            def find_spec(self, name, path=None, target=None):
                if name == "docx" or name.startswith("docx."):
                    raise ModuleNotFoundError(f"No module named {name!r}", name=name)
                return None

        sys.meta_path.insert(0, _Block())
        """
    )
    return subprocess.run(
        [sys.executable, "-c", blocker + textwrap.dedent(code)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=180,
    )


def test_app_starts_without_python_docx():
    r = _run_without_docx(
        """
        import sys
        sys.path.insert(0, ".")
        import app.main
        print("APP_OK")
        """
    )
    assert r.returncode == 0, f"缺 docx 时应用起不来：\n{r.stderr[-1500:]}"
    assert "APP_OK" in r.stdout


def test_export_raises_actionable_error_without_docx():
    r = _run_without_docx(
        """
        import sys
        sys.path.insert(0, ".")
        from paper.export import markdown_to_docx
        try:
            markdown_to_docx("# 标题", "/tmp/_never.docx")
        except RuntimeError as exc:
            print("MSG:" + str(exc))
        """
    )
    assert r.returncode == 0, r.stderr[-1200:]
    assert "python-docx" in r.stdout
    assert "pip install" in r.stdout


def test_paper_package_does_not_eagerly_import_export():
    """`import paper` 不应该把 export（以及 docx）一并拉进来。"""
    r = _run_without_docx(
        """
        import sys
        sys.path.insert(0, ".")
        import paper
        print("LOADED:" + ",".join(sorted(m for m in sys.modules if m.startswith("paper"))))
        """
    )
    assert r.returncode == 0, r.stderr[-1200:]
    loaded = r.stdout.split("LOADED:")[-1].strip()
    assert "paper.export" not in loaded, f"paper 包仍然全量导入：{loaded}"


def test_submodules_still_reachable_after_lazy_load():
    from paper import design, pipeline, tables  # noqa: F401

    import paper

    assert paper.pipeline is pipeline
    assert "battery" in dir(paper)
