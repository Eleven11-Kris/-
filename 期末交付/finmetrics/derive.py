"""从已有列造新列：四则运算、滚动统计、分组回归残差。

为什么要单独一个模块：老师测评里的「指标构建」不是"再写一个估计器"，
而是"让学生把已有字段组合成研究要用的指标，并且知道什么时候会用到未来信息"。

三类各自的最小实现：
  expr     安全求值（AST 白名单，不 exec 用户输入）
  rolling  按个体排序后的滚动统计，可指定滞后几期
  residual 分组回归取残差（Jones 类模型的底座）

共同的自我约束：
- 每类都返回「少了多少行」，因为滚动窗口和分组回归都会吃掉样本；
- 每类都做前视偏差检查，且结论只写「用没用当期信息」，不写「安全」；
- 不猜列名：列不在数据里就报错，不模糊匹配。
"""

from __future__ import annotations

import ast
import re

import numpy as np
import pandas as pd
import statsmodels.api as sm
from pydantic import BaseModel

KINDS = ("expr", "rolling", "residual", "clean", "dummy")

_PLACEHOLDERS = {"", "—", "-", "－", "−", "--", "na", "n/a", "nan", "none", "null"}

# 滚动函数白名单：只放能解释清楚的几个
ROLL_FUNCS = ("mean", "sum", "std", "min", "max", "count")

# 表达式里允许的函数（都作用在整列上，返回整列）
_FUNCS = {
    "abs": np.abs,
    "log": np.log,
    "exp": np.exp,
    "sqrt": np.sqrt,
    "sign": np.sign,
}

# AST 节点白名单：只允许算术运算、列名、数字、白名单函数
_ALLOWED_NODES = (
    ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Name, ast.Load,
    ast.Call, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.USub, ast.UAdd,
)


class DeriveError(ValueError):
    pass


class DeriveSpec(BaseModel):
    """一个派生列的定义。参数按 kind 取用，多余的留空。"""

    name: str = ""                      # 新列名；留空按规则自动生成
    kind: str = "expr"
    expr: str = ""                      # kind=expr："invest / asset"
    source: str = ""                    # kind=rolling/residual 的输入列
    window: int = 3                     # rolling：窗口长度（期）
    min_periods: int = 1                # rolling：最少观测
    func: str = "mean"                  # rolling：统计量
    lag: int = 0                        # rolling：滞后几期（0 = 含当期）
    entity: str | None = None
    time: str | None = None
    controls: list[str] = []            # residual：自变量
    by: list[str] = []                  # residual：分组（通常年度 + 行业）
    min_obs: int = 5                    # residual：每组最少观测
    level: str = ""                     # dummy：只生成这一类（留空 = 其余各类）
    drop_first: bool = True             # dummy：用最高频类作参照组
    max_levels: int = 8                 # dummy：类别上限，超过要求指定 level


def _safe_expr(df: pd.DataFrame, expr: str) -> pd.Series:
    """求值一个只含列名与四则运算的表达式。

    不 exec 用户原文：先解析成 AST，逐个节点核对白名单，
    再在空的 builtins 环境里执行。这样 `__import__('os')` 之类连解析都过不去。
    """
    text = (expr or "").strip()
    if not text:
        raise DeriveError("公式是空的")
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        raise DeriveError(f"公式语法错误：{exc.msg}") from exc

    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_NODES):
            raise DeriveError(f"公式里不允许 {type(node).__name__}（只支持 + - * / 与括号）")
        if isinstance(node, ast.Name):
            if node.id not in df.columns and node.id not in _FUNCS:
                raise DeriveError(f"数据里没有列「{node.id}」")
        if isinstance(node, ast.Call):
            if not (isinstance(node.func, ast.Name) and node.func.id in _FUNCS):
                raise DeriveError(f"只允许这些函数：{'、'.join(_FUNCS)}")

    env = {c: pd.to_numeric(df[c], errors="coerce") for c in df.columns if c in text}
    env.update(_FUNCS)
    try:
        out = eval(compile(tree, "<derive>", "eval"), {"__builtins__": {}}, env)  # noqa: S307
    except Exception as exc:
        raise DeriveError(f"公式算不出来：{exc}") from exc
    if not isinstance(out, pd.Series):
        out = pd.Series(out, index=df.index)
    return out.astype(float)


def _rolling(df: pd.DataFrame, spec: DeriveSpec) -> pd.Series:
    if spec.source not in df.columns:
        raise DeriveError(f"数据里没有列「{spec.source}」")
    if spec.func not in ROLL_FUNCS:
        raise DeriveError(f"不支持的统计量「{spec.func}」，可选：{'、'.join(ROLL_FUNCS)}")
    if spec.window < 1:
        raise DeriveError("窗口长度至少 1 期")
    if spec.lag < 0:
        raise DeriveError("滞后不能是负数（负滞后就是用了未来信息）")

    base = df
    if spec.entity and spec.entity in df.columns:
        if spec.time and spec.time in df.columns:
            base = df.sort_values([spec.entity, spec.time])
        grp = base.groupby(spec.entity, sort=False)[spec.source]
        out = grp.transform(
            lambda s: pd.to_numeric(s, errors="coerce")
            .shift(spec.lag)
            .rolling(spec.window, min_periods=spec.min_periods)
            .agg(spec.func)
        )
    else:
        if spec.time and spec.time in df.columns:
            base = df.sort_values(spec.time)
        out = (
            pd.to_numeric(base[spec.source], errors="coerce")
            .shift(spec.lag)
            .rolling(spec.window, min_periods=spec.min_periods)
            .agg(spec.func)
        )
    # 排序后算的，要按原索引对齐回去
    return out.reindex(df.index).astype(float)


def _residual(df: pd.DataFrame, spec: DeriveSpec) -> tuple[pd.Series, dict]:
    if spec.source not in df.columns:
        raise DeriveError(f"数据里没有列「{spec.source}」")
    miss = [c for c in spec.controls if c not in df.columns]
    if miss:
        raise DeriveError(f"自变量里这些列不存在：{miss}")
    if not spec.controls:
        raise DeriveError("残差法需要至少一个自变量（用来估「正常水平」）")

    out = pd.Series(np.nan, index=df.index, dtype=float)
    used, skipped = 0, 0
    keys = [c for c in spec.by if c in df.columns]
    groups = df.groupby(keys) if keys else [("全样本", df)]
    for _, grp in groups:
        sub = grp[[spec.source, *spec.controls]].dropna()
        if len(sub) < max(spec.min_obs, len(spec.controls) + 2):
            skipped += 1
            continue
        X = sm.add_constant(sub[spec.controls].astype(float), has_constant="add")
        fit = sm.OLS(sub[spec.source].astype(float), X).fit()
        out.loc[sub.index] = fit.resid
        used += 1
    return out, {"groups_used": used, "groups_skipped": skipped}


def _clean(df: pd.DataFrame, spec: DeriveSpec) -> tuple[pd.Series, dict]:
    """把「12.3%」「1,234.5」「—」这类文本清洗成数值。

    只去符号，不擅自缩放：百分号去掉后 12.3% 仍是 12.3；
    如果这个变量本质是比率，需要学生自己再除以 100。
    """
    if spec.source not in df.columns:
        raise DeriveError(f"数据里没有列「{spec.source}」")
    raw = df[spec.source]
    vals = raw.astype(str).str.strip()
    pct = bool(vals.str.contains(r"[%％]").any())
    placeholders = int(vals.str.lower().isin(_PLACEHOLDERS).sum())
    s = vals.str.replace(r"[%％,，\s]", "", regex=True)
    s = s.str.replace(r"^[—\-－−_]+$", "", regex=True).str.strip()
    s = s.str.lower().where(~s.str.lower().isin(_PLACEHOLDERS), np.nan)
    out = pd.to_numeric(s, errors="coerce")
    if not out.notna().any():
        raise DeriveError(f"「{spec.source}」清洗后没有一个有效数值，检查是否选错了列")
    return out.astype(float), {"percent": pct, "placeholders": placeholders}


def _safe_name(text: str) -> str:
    name = re.sub(r"[^\w\u4e00-\u9fa5]+", "_", str(text)).strip("_")[:20]
    return name or "x"


def _dummy(df: pd.DataFrame, spec: DeriveSpec) -> dict[str, pd.Series]:
    """分类列转哑变量。默认用最高频类作参照组，缺失值保留为缺失。"""
    if spec.source not in df.columns:
        raise DeriveError(f"数据里没有列「{spec.source}」")
    raw = df[spec.source]
    vals = raw.astype(str).str.strip().where(raw.notna())
    if spec.level:
        levels = [spec.level]
        if spec.level not in set(vals.dropna()):
            raise DeriveError(f"「{spec.source}」里没有类别「{spec.level}」")
    else:
        counts = vals.dropna().value_counts()
        if len(counts) < 2:
            raise DeriveError(f"「{spec.source}」只有一个有效类别，做不出哑变量")
        if len(counts) > spec.max_levels:
            raise DeriveError(
                f"「{spec.source}」有 {len(counts)} 个类别，超过上限 {spec.max_levels}；"
                "请指定要生成哪一类，或先把稀有类别合并。"
            )
        levels = list(counts.index)
        if spec.drop_first:
            levels = levels[1:]
    prefix = (spec.name or "").strip() or f"{spec.source}_dummy"
    out: dict[str, pd.Series] = {}
    for level in levels:
        col = (vals == level).astype(float)
        col[vals.isna()] = np.nan
        out[f"{prefix}_{_safe_name(level)}"] = col
    return out


def _leaks(spec: DeriveSpec, df: pd.DataFrame) -> list[str]:
    """前视偏差检查。只陈述「用没用当期/未来信息」，不下「安全」的结论。"""
    notes: list[str] = []
    if spec.kind == "rolling":
        if spec.lag == 0:
            notes.append(
                "窗口包含当期：如果这个指标要解释当期结果，就等于用当期信息预测当期，属于前视偏差。"
                "把滞后设成 1 期才是「只用历史」。"
            )
        else:
            notes.append(f"已滞后 {spec.lag} 期：只用到当期之前的信息。")
        if spec.min_periods < max(1, spec.window // 2):
            notes.append(
                f"最少观测 {spec.min_periods} 期不到窗口的一半，早期样本的指标很不稳，"
                "这些行建议在回归里剔除或单独报告。"
            )
        if spec.entity and spec.entity not in df.columns:
            notes.append(f"没找到个体列「{spec.entity}」，滚动是按整体时间顺序做的，可能跨个体串行。")
    if spec.kind == "residual":
        if not [c for c in spec.by if c in df.columns]:
            notes.append("没有分年度/分行业估计：不同年份、不同行业的「正常水平」会混在一起。")
        else:
            notes.append("分组估计只用到当期截面的信息，不含未来期。")
    if spec.kind == "expr":
        notes.append("四则运算本身不会引入未来信息；但要确认参与运算的列在当期是已知的。")
    if spec.kind == "clean":
        if df[spec.source].astype(str).str.contains(r"[%％]").any():
            notes.append(
                "百分号已去掉，但**没有除以 100**（12.3% → 12.3）；如果这是比率，请再用四则运算除以 100。"
            )
        notes.append("清洗不引入未来信息；原来的占位符会保留为缺失，不会当成 0。")
    if spec.kind == "dummy":
        notes.append("哑变量只保留类别信息；原列的缺失值保留为缺失，不会被当成某一类。")
        if spec.drop_first and not spec.level:
            notes.append("已用最高频类别作参照组：回归里少这一列不会丢信息，系数都相对它解释。")
    return notes


def run(df: pd.DataFrame, spec: DeriveSpec) -> tuple[pd.DataFrame, dict]:
    """算出新列，返回（新数据, 报告）。不修改传入的 df。"""
    if spec.kind not in KINDS:
        raise DeriveError(f"未知类型：{spec.kind}")

    extra: dict = {}
    if spec.kind == "dummy":
        cols = _dummy(df, spec)
    else:
        name = (spec.name or "").strip() or _auto_name(spec)
        if spec.kind == "expr":
            col = _safe_expr(df, spec.expr)
        elif spec.kind == "rolling":
            col = _rolling(df, spec)
        elif spec.kind == "clean":
            col, extra = _clean(df, spec)
        else:
            col, extra = _residual(df, spec)
        cols = {name: col}

    clash = [n for n in cols if n in df.columns]
    if clash:
        raise DeriveError(
            f"列「{clash[0]}」已经存在，换个名字（不覆盖原列，避免把原始数据改坏）"
        )

    out = df.copy()
    for name, col in cols.items():
        out[name] = col

    names = list(cols)
    n_before = len(df)
    n_valid = int(out[names].notna().all(axis=1).sum())
    report = {
        "name": names[0],
        "names": names,
        "kind": spec.kind,
        "rows": n_before,
        "valid": n_valid,
        "missing": n_before - n_valid,
        "missing_rate": round((n_before - n_valid) / n_before, 4) if n_before else None,
        "notes": _leaks(spec, df),
        **extra,
    }
    if n_valid == 0:
        if spec.kind == "residual" and extra.get("groups_used") == 0:
            raise DeriveError(
                f"没有一组满足最少 {spec.min_obs} 条观测，估不出残差。"
                "把分组放宽（比如只按年度）、或调低最少观测。"
            )
        raise DeriveError("算出来的列全是缺失值，检查公式或窗口设置")
    return out, report


def _auto_name(spec: DeriveSpec) -> str:
    if spec.kind == "expr":
        raw = "".join(ch if ch.isalnum() else "_" for ch in (spec.expr or "derived"))
        return ("d_" + raw)[:40].strip("_")
    if spec.kind == "rolling":
        return f"{spec.source}_{spec.func}{spec.window}_lag{spec.lag}"
    if spec.kind == "clean":
        return f"{spec.source}_num"
    if spec.kind == "dummy":
        return f"{spec.source}_dummy"
    return f"{spec.source}_resid"


# 常用指标模板：只填参数和说明，不预置列名（列名因数据而异，猜错比不猜更糟）
PRESETS: tuple[dict, ...] = (
    {
        "key": "abnormal_invest",
        "title": "异常投资",
        "kind": "residual",
        "source_hint": "实际投资（如 购建固定资产支付的现金 / 期初总资产）",
        "controls_hint": ["成长性", "规模", "杠杆率", "现金流"],
        "by_hint": ["年度", "行业"],
        "why": "先用成长、规模等估出「正常投资」，残差就是异常部分。分组是为了让不同年份、不同行业的正常水平可比。",
        "when": "研究投资效率、过度投资 / 投资不足时用；被解释变量是「投资」本身。",
        "caution": "残差是「相对正常水平的偏离」，不等于「错误」或「无效率」；分组太粗（比如只按年度）会让正常水平估不准。",
    },
    {
        "key": "jones",
        "title": "可操控应计（修正 Jones）",
        "kind": "residual",
        "source_hint": "总应计（净利润 − 经营活动现金流）/ 期初总资产",
        "controls_hint": ["1/期初总资产", "营收变化/期初总资产", "固定资产/期初总资产"],
        "by_hint": ["年度", "行业"],
        "why": "分年度分行业回归估「正常应计」，残差即可操控应计。这是盈余管理文献的标配做法。",
        "when": "研究盈余管理、审计质量、信息披露时用；被解释变量是可操控应计。",
        "caution": "每组样本太少时系数不稳，最少观测一般不少于 10；行业分类越细，每组的样本越少。",
    },
    {
        "key": "rolling_mean",
        "title": "历史均值（过去 N 期）",
        "kind": "rolling",
        "source_hint": "要平滑的变量，如 ROA",
        "why": "按个体排序后取过去 N 期均值。滞后 1 期才是「只用历史」；滞后 0 期会把当期算进去。",
        "when": "构造「历史基准值」做对比时用，比如用过去 3 年平均 ROA 判断今年是否异常。",
        "caution": "必须把滞后设成 1 期；窗口越长越平滑，但每家企业前期会缺值，样本量会明显下降。",
    },
    {
        "key": "clean_numeric",
        "title": "清洗为数值",
        "kind": "clean",
        "source_hint": "被 %、千分位或「—」弄成文字的列（如 总资产收益率）",
        "why": "去掉百分号、千分位逗号和占位符，把「12.3%」「1,234.5」变成能进模型的数值。",
        "when": "上传的 Excel / CSV 里数值列变成文字，预检查报「非数值变量」时用。",
        "caution": "百分号只去掉、不除以 100：12.3% 会变成 12.3。若这个变量本质是比率，请再用四则运算除以 100。",
    },
    {
        "key": "dummy_encode",
        "title": "分类转哑变量",
        "kind": "dummy",
        "source_hint": "行业、评级等分类列",
        "why": "把「行业」拆成 0/1 列，让分类变量能作为控制变量进回归；默认用最高频类作参照组。",
        "when": "想控制行业、评级、地区等分类差异，又不想把它们当成连续数值时用。",
        "caution": "类别太多时请先合并稀有类别；哑变量之间不要同时全放（会完全共线），本工具默认已留参照组。",
    },
)
