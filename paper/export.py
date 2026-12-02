"""Markdown → DOCX（中文期刊排版体例）。

- 正文：宋体 / Times New Roman 小四，1.5 倍行距，首行缩进 2 字符
- 标题：黑体，居中
- 表格：三线表（顶线与底线加粗、表头下细线）
- 公式块：等宽字体单独成段

只处理我们自己生成的那几种 Markdown 结构，不做通用转换。
"""

from __future__ import annotations

import re
from pathlib import Path

# python-docx 是可选依赖：缺它时整个应用仍应能启动，
# 只在真的调用导出时给一条能照着做的错误信息。
_DOCX_ERROR: str | None = None
try:
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt
except ModuleNotFoundError as exc:  # pragma: no cover - 取决于安装环境
    _DOCX_ERROR = f"{exc}. 修复：pip install python-docx"

BODY_FONT_CN = "宋体"
BODY_FONT_EN = "Times New Roman"
HEAD_FONT_CN = "黑体"


def _set_run(run, *, size=12, bold=False, cn=BODY_FONT_CN, en=BODY_FONT_EN):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.name = en
    rpr = run._element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = rpr.makeelement(qn("w:rFonts"), {})
        rpr.append(fonts)
    fonts.set(qn("w:eastAsia"), cn)
    fonts.set(qn("w:ascii"), en)
    fonts.set(qn("w:hAnsi"), en)


def _add_rich(par, text: str, *, size=12, cn=BODY_FONT_CN):
    """解析 **粗体**，其余按普通文字。"""
    for i, seg in enumerate(re.split(r"\*\*(.+?)\*\*", text)):
        if not seg:
            continue
        run = par.add_run(seg)
        _set_run(run, size=size, bold=(i % 2 == 1), cn=cn)


def _body_par(doc, text: str, *, indent=True, size=12, align=None):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.line_spacing = 1.5
    pf.space_after = Pt(0)
    if indent:
        pf.first_line_indent = Pt(size * 2)
    if align is not None:
        p.alignment = align
    _add_rich(p, text, size=size)
    return p


def _heading(doc, text: str, level: int):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT if level >= 2 else WD_ALIGN_PARAGRAPH.CENTER
    pf = p.paragraph_format
    pf.space_before = Pt(12 if level >= 2 else 0)
    pf.space_after = Pt(6)
    pf.line_spacing = 1.5
    run = p.add_run(text)
    _set_run(run, size=14 if level >= 2 else 18, bold=True, cn=HEAD_FONT_CN)
    return p


def _three_line(table):
    """三线表：仅保留顶线、表头下线、底线。"""
    tbl = table._tbl
    tblPr = tbl.tblPr
    borders = tblPr.makeelement(qn("w:tblBorders"), {})
    for edge, sz in (("top", 12), ("bottom", 12), ("left", 0), ("right", 0), ("insideH", 0), ("insideV", 0)):
        el = borders.makeelement(qn(f"w:{edge}"), {qn("w:val"): "single" if sz else "none", qn("w:sz"): str(sz), qn("w:color"): "000000"})
        borders.append(el)
    tblPr.append(borders)

    # 表头行下加一条细线
    for cell in table.rows[0].cells:
        tcPr = cell._tc.get_or_add_tcPr()
        bd = tcPr.makeelement(qn("w:tcBorders"), {})
        bottom = bd.makeelement(qn("w:bottom"), {qn("w:val"): "single", qn("w:sz"): "6", qn("w:color"): "000000"})
        bd.append(bottom)
        tcPr.append(bd)


def _add_table(doc, rows: list[list[str]]):
    if not rows:
        return
    ncol = max(len(r) for r in rows)
    table = doc.add_table(rows=len(rows), cols=ncol)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, row in enumerate(rows):
        for j in range(ncol):
            cell = table.cell(i, j)
            cell.text = ""
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if j else WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_after = Pt(0)
            txt = row[j] if j < len(row) else ""
            run = p.add_run(txt.replace("**", ""))
            _set_run(run, size=9, bold=(i == 0))
    _three_line(table)
    doc.add_paragraph()


def markdown_to_docx(md: str, out_path: str | Path, *, title: str = "") -> Path:
    if _DOCX_ERROR:
        raise RuntimeError(f"导出 Word 需要 python-docx：{_DOCX_ERROR}")
    doc = Document()
    sec = doc.sections[0]
    sec.top_margin = Cm(2.54)
    sec.bottom_margin = Cm(2.54)
    sec.left_margin = Cm(3.0)
    sec.right_margin = Cm(3.0)

    lines = md.split("\n")
    i = 0
    first_h1 = True
    while i < len(lines):
        line = lines[i].rstrip()
        if not line.strip():
            i += 1
            continue

        # 代码块（公式）
        if line.startswith("```"):
            i += 1
            block = []
            while i < len(lines) and not lines[i].startswith("```"):
                block.append(lines[i])
                i += 1
            i += 1
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.space_after = Pt(6)
            run = p.add_run("\n".join(block))
            _set_run(run, size=11, cn="宋体")
            continue

        # 表格
        if line.lstrip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                raw = lines[i].strip().strip("|")
                cells = [c.strip() for c in raw.split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                    rows.append(cells)
                i += 1
            _add_table(doc, rows)
            continue

        if line.startswith("# "):
            _heading(doc, line[2:].strip(), 1)
            first_h1 = False
            i += 1
            continue
        if line.startswith("## "):
            _heading(doc, line[3:].strip(), 2)
            i += 1
            continue
        if line.startswith("### "):
            _heading(doc, line[4:].strip(), 3)
            i += 1
            continue
        if line.startswith("> "):
            _body_par(doc, line[2:].strip(), indent=False, size=10.5)
            i += 1
            continue
        if re.match(r"^[-*]\s+", line):
            _body_par(doc, "· " + re.sub(r"^[-*]\s+", "", line), indent=False)
            i += 1
            continue
        if re.match(r"^\d+\.\s+", line):
            _body_par(doc, line, indent=False)
            i += 1
            continue
        if line.startswith("**") and line.endswith("**") and line.count("**") == 2:
            p = _body_par(doc, line, indent=False)
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            i += 1
            continue

        # 普通段落（整行下划线斜体占位说明）
        text = line.strip()
        if text.startswith("_") and text.endswith("_") and text.count("_") == 2:
            _body_par(doc, text.strip("_"), indent=False, size=10.5)
        else:
            _body_par(doc, text)
        i += 1

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out))
    return out
