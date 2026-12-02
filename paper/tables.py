"""表格生成：三线表（中文期刊体例）+ LaTeX。

所有数字直接来自 EstimateResult / DataFrame，绝不经过语言模型。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import pandas as pd

from finmetrics.report import stars
from finmetrics.schema import EstimateResult

REG_FOOTNOTE = "注：括号内为标准误；*** p<0.01，** p<0.05，* p<0.1。"


def _num(x: float | None, digits: int = 4) -> str:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return ""
    return f"{x:.{digits}f}"


@dataclass
class RegColumn:
    label: str
    result: EstimateResult
    show: list[str] | None = None       # 只显示这些变量；None = 自动取并集
    fe_entity: bool = False
    fe_time: bool = False
    se_desc: str = ""


@dataclass
class _Row:
    name: str
    cells: list[str] = field(default_factory=list)
    is_stat: bool = False


def _var_order(cols: list[RegColumn]) -> list[str]:
    order: list[str] = []
    for c in cols:
        names = c.show if c.show is not None else [p.name for p in c.result.params if p.name.lower() not in {"const", "intercept"}]
        for n in names:
            if n not in order:
                order.append(n)
    return order


def regression_table(
    cols: list[RegColumn],
    *,
    title: str = "",
    note: str = "",
    var_labels: dict[str, str] | None = None,
    digits: int = 4,
    latex: bool = False,
) -> str:
    """多列回归表。系数上一行、标准误下一行括号内，标准三线表排版。"""
    labels = var_labels or {}
    order = _var_order(cols)
    head = ["变量", *[c.label for c in cols]]

    rows: list[_Row] = []
    for name in order:
        coef_cells, se_cells = [], []
        for c in cols:
            hit = next((p for p in c.result.params if p.name == name), None)
            if hit is None:
                coef_cells.append("")
                se_cells.append("")
            else:
                coef_cells.append(f"{_num(hit.coef, digits)}{hit.stars}")
                se_cells.append(f"({_num(hit.se, digits)})")
        rows.append(_Row(labels.get(name, name), coef_cells))
        rows.append(_Row("", se_cells, is_stat=True))

    # 统计量行
    n_row = _Row("观测数", [str(c.result.nobs) for c in cols], True)
    rows.append(n_row)

    if any(c.result.r2 is not None for c in cols):
        rows.append(_Row("R²", [_num(c.result.r2) for c in cols], True))
    if any(c.result.r2_within is not None for c in cols):
        rows.append(_Row("组内 R²", [_num(c.result.r2_within) for c in cols], True))
    if any(c.result.r2_overall is not None for c in cols):
        rows.append(_Row("整体 R²", [_num(c.result.r2_overall) for c in cols], True))

    if any(c.fe_entity or c.fe_time for c in cols):
        rows.append(_Row("个体固定效应", ["是" if c.fe_entity else "否" for c in cols], True))
        rows.append(_Row("时间固定效应", ["是" if c.fe_time else "否" for c in cols], True))
    if any(c.se_desc for c in cols):
        rows.append(_Row("标准误", [c.se_desc or "" for c in cols], True))
    if any(c.result.n_entities for c in cols):
        rows.append(_Row("个体数", [str(c.result.n_entities or "") for c in cols], True))

    if latex:
        return _latex_table(head, rows, title=title, note=note)
    return _md_table(head, rows, title=title, note=note)


def _md_table(head: list[str], rows: list[_Row], *, title: str, note: str, footnote: str | None = None) -> str:
    out: list[str] = []
    if title:
        out.append(f"**{title}**")
        out.append("")
    out.append("| " + " | ".join(head) + " |")
    out.append("|" + "|".join(["---"] + ["---:"] * (len(head) - 1)) + "|")
    for r in rows:
        out.append("| " + " | ".join([r.name, *r.cells]) + " |")
    out.append("")
    tail = REG_FOOTNOTE if footnote is None else footnote
    if tail or note:
        out.append((tail + (f" {note}" if note else "")).strip())
    return "\n".join(out)


def _latex_table(head: list[str], rows: list[_Row], *, title: str, note: str) -> str:
    spec = "l" + "c" * (len(head) - 1)
    out = [
        "\\begin{table}[htbp]",
        "\\centering",
        f"\\caption{{{title or ''}}}",
        f"\\begin{{tabular}}{{{spec}}}",
        "\\toprule",
        " & ".join(head) + " \\\\",
        "\\midrule",
    ]
    for r in rows:
        cells = [r.name, *r.cells]
        out.append(" & ".join(c.replace("%", "\\%") for c in cells) + " \\\\")
    out += [
        "\\bottomrule",
        "\\end{tabular}",
        f"\\par\\footnotesize 注：括号内为标准误；*** p<0.01，** p<0.05，* p<0.1。{note}",
        "\\end{table}",
    ]
    return "\n".join(out)


def descriptive_table(
    df: pd.DataFrame,
    variables: list[str],
    *,
    labels: dict[str, str] | None = None,
    digits: int = 3,
    title: str = "描述性统计",
    reg=None,
) -> str:
    labels = labels or {}
    head = ["变量", "观测数", "均值", "标准差", "最小值", "中位数", "最大值"]
    rows: list[_Row] = []
    for v in variables:
        if v not in df.columns:
            continue
        s = pd.to_numeric(df[v], errors="coerce").dropna()
        if s.empty:
            continue
        vals = [s.size, s.mean(), s.std(), s.min(), s.median(), s.max()]
        cells = [str(int(s.size))] + [_num(x, digits) for x in vals[1:]]
        if reg is not None:
            reg.add(float(s.size), f"desc:{v}:n", 0)
            for stat, val in zip(("mean", "sd", "min", "median", "max"), vals[1:]):
                reg.add(float(val), f"desc:{v}:{stat}", digits)
        rows.append(_Row(labels.get(v, v), cells, True))
    return _md_table(head, rows, title=title, note="", footnote="")


def correlation_table(
    df: pd.DataFrame,
    variables: list[str],
    *,
    labels: dict[str, str] | None = None,
    digits: int = 2,
    title: str = "相关系数矩阵",
    reg=None,
) -> str:
    labels = labels or {}
    vs = [v for v in variables if v in df.columns]
    head = ["", *[labels.get(v, v) for v in vs]]
    rows: list[_Row] = []
    corr = df[vs].apply(pd.to_numeric, errors="coerce").corr()
    for i, v in enumerate(vs):
        cells = []
        for j, w in enumerate(vs):
            if j > i:
                cells.append("")
            elif j == i:
                cells.append("1")
            else:
                val = corr.iloc[i, j]
                cells.append(_num(val, digits))
                if reg is not None and pd.notna(val):
                    reg.add(float(val), f"corr:{v}~{w}", digits)
        rows.append(_Row(labels.get(v, v), cells, True))
    return _md_table(head, rows, title=title, note="", footnote="")


def balance_table(
    df: pd.DataFrame,
    group: str,
    variables: list[str],
    *,
    labels: dict[str, str] | None = None,
    group_labels: tuple[str, str] | None = None,
    title: str | None = None,
    reg=None,
) -> str:
    """分组均值差异表（如 处理组 vs 对照组），附 t 检验 p 值。

    组名默认用取值本身；传 group_labels 可以写成「高 / 低」这种人话。
    每个数字都登记进 reg——论文里出现的数字必须能追溯，这张表也不例外。
    """
    from scipy import stats as st

    labels = labels or {}
    g = df[group].dropna()
    vals = sorted(g.unique())[:2]
    if len(vals) < 2:
        return "_该分组变量取值不足两类，无法做分组比较。_"
    a, b = df[df[group] == vals[0]], df[df[group] == vals[1]]
    names = group_labels or (str(vals[0]), str(vals[1]))
    head = ["变量", f"{names[0]} 均值", f"{names[1]} 均值", "差值", "p 值"]
    rows: list[_Row] = []
    for v in variables:
        if v not in df.columns:
            continue
        x1 = pd.to_numeric(a[v], errors="coerce").dropna()
        x2 = pd.to_numeric(b[v], errors="coerce").dropna()
        if len(x1) < 3 or len(x2) < 3:
            continue
        p = float(st.ttest_ind(x1, x2, equal_var=False).pvalue)
        m1, m2, diff = float(x1.mean()), float(x2.mean()), float(x1.mean() - x2.mean())
        if reg is not None:
            reg.add(m1, f"bal:{group}:{v}:mean_a", 4)
            reg.add(m2, f"bal:{group}:{v}:mean_b", 4)
            reg.add(diff, f"bal:{group}:{v}:diff", 4)
            reg.add(p, f"bal:{group}:{v}:p", 3)
        rows.append(_Row(labels.get(v, v), [_num(m1), _num(m2), _num(diff), _num(p, 3)], True))
    return _md_table(head, rows, title=title or f"按 {group} 分组的均值差异", note="p 值来自 Welch t 检验。", footnote="")
