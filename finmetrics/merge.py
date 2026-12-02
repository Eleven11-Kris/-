"""多数据源合并：先判断能不能拼，再决定怎么拼，最后说清代价。

三条原则，都是踩过坑之后写下来的：

1. **检测和合并必须共用同一套规范化。** 旧版检测时把整数年份和字符串年份统一
   比较，真正 merge 却用原始列 —— 于是「能匹配」是假的，合并直接失败。
   现在键在进入 pandas 之前就先规范化成同一个 `__join_key`。
2. **匹配率按完整组合键算。** 企业面板里 firm_id 可能 100% 命中，
   但 firm_id + year 才是真正的观测单位。只看第一个键会把覆盖率抬高。
3. **删掉的东西要能点名。** 内连接丢样本不是问题，说不清丢了谁才是问题。

语义候选键（firm_id ↔ stock_code）只作建议，`needs_confirmation=True`，不自动执行。
"""

from __future__ import annotations

from functools import reduce

import pandas as pd

# 不同命名但同一概念的键，只作候选建议，必须人工确认
_SEMANTIC = {
    "entity": (
        "firm_id", "stock_code", "company_id", "secu_code", "ticker", "symbol", "code",
        "企业代码", "公司代码", "股票代码", "证券代码", "上市公司代码",
    ),
    "time": (
        "year", "fiscal_year", "report_year", "period", "date", "ann_date", "year_end",
        "会计年度", "报告年度", "统计年度", "公告日期", "报告期",
    ),
}

JOIN = "__join_key"
SEP = "\x1f"


def _norm(s: pd.Series) -> pd.Series:
    """键规范化：去空格、去掉浮点尾巴、统一成字符串。检测与合并共用这一个函数。"""
    out = s.astype("string").str.strip()
    return out.str.replace(r"\.0$", "", regex=True)


def _join_key(df: pd.DataFrame, keys: list[str]) -> pd.Series:
    """组合键：多列规范化后拼成一列，这样组合覆盖率才可计算、可比较。"""
    parts = [_norm(df[k]) for k in keys]
    if len(parts) == 1:
        return parts[0]
    return reduce(lambda x, y: x.str.cat(y, sep=SEP), parts)


def _pairs(keys, a: pd.DataFrame, b: pd.DataFrame) -> list[tuple[str, str]]:
    """把 list[str] / list[dict] 统一成 [(a 列, b 列)]，兼容旧调用。"""
    out: list[tuple[str, str]] = []
    for k in keys or []:
        if isinstance(k, str):
            out.append((k, k))
        else:
            out.append((k["a"], k.get("b") or k["a"]))
    bad = [f"{x}/{y}" for x, y in out if x not in a.columns or y not in b.columns]
    if bad:
        raise ValueError(f"这些键不在两张表里：{bad}")
    if not out:
        raise ValueError("至少需要一个连接键")
    return out


def _stats(s: pd.Series) -> dict:
    v = _norm(s).dropna()
    return {"unique": int(v.nunique()), "is_unique": bool(v.is_unique), "missing": int(s.isna().sum())}


def _overlap(sa: pd.Series, sb: pd.Series) -> dict:
    va, vb = set(_norm(sa).dropna()), set(_norm(sb).dropna())
    if not va or not vb:
        return {"overlap": 0.0, "matched": 0}
    inter = va & vb
    return {"overlap": round(len(inter) / min(len(va), len(vb)), 4), "matched": len(inter)}


def _is_time(s: pd.Series) -> bool:
    if pd.api.types.is_datetime64_any_dtype(s):
        return True
    if not pd.api.types.is_numeric_dtype(s):
        return False
    v = pd.to_numeric(s, errors="coerce").dropna()
    return bool(len(v) and v.between(1900, 2100).mean() > 0.9)


def _verdict(one_to_one: bool, overlap: float) -> str:
    if one_to_one and overlap > 0.9:
        return "一对一，最可靠"
    if overlap > 0.9:
        return "重叠高但存在重复，合并会扩行"
    if overlap > 0.3:
        return "部分重叠，只能保留交集"
    return "重叠很低，可能不是同一个概念"


def _candidate(label: str, keys_a: list[str], keys_b: list[str], a: pd.DataFrame, b: pd.DataFrame, **extra) -> dict:
    ja, jb = _join_key(a, keys_a), _join_key(b, keys_b)
    ov = _overlap(ja, jb)
    one_to_one = bool(ja.is_unique and jb.is_unique)
    return {
        "column": label,
        "a": keys_a[0],
        "b": keys_b[0],
        "keys_a": keys_a,
        "keys_b": keys_b,
        "a_unique": int(ja.nunique()),
        "b_unique": int(jb.nunique()),
        "a_is_unique": bool(ja.is_unique),
        "b_is_unique": bool(jb.is_unique),
        **ov,
        "one_to_one": one_to_one,
        "verdict": _verdict(one_to_one, ov["overlap"]),
        "sample": [str(x) for x in ja.dropna().head(3).tolist()],
        "missing": {"a": int(a[keys_a].isna().any(axis=1).sum()), "b": int(b[keys_b].isna().any(axis=1).sum())},
        "semantic": False,
        "needs_confirmation": False,
        **extra,
    }


def detect_keys(a: pd.DataFrame, b: pd.DataFrame, limit: int = 6) -> list[dict]:
    """候选连接键：单列 → 组合键 → 语义同名。组合键才是面板数据的正确粒度。"""
    shared = [c for c in a.columns if c in b.columns]
    singles = [_candidate(c, [c], [c], a, b) for c in shared if _overlap(a[c], b[c])["matched"]]

    out: list[dict] = []
    ent = next((c for c in shared if not _stats(a[c])["is_unique"] and _stats(a[c])["unique"] >= 2), None)
    tim = next((c for c in shared if _is_time(a[c]) and c != ent), None)
    if ent and tim:
        out.append(_candidate(f"{ent} + {tim}", [ent, tim], [ent, tim], a, b, composite=True))

    for c in shared:
        ca = next((k for k in singles if k["column"] == c), None)
        if ca:
            out.append(ca)

    for family, aliases in _SEMANTIC.items():
        ca = next((c for c in a.columns if str(c).lower() in aliases), None)
        cb = next((c for c in b.columns if str(c).lower() in aliases), None)
        if not ca or not cb or ca == cb:
            continue
        if not _overlap(a[ca], b[cb])["matched"] or _overlap(a[ca], b[cb])["overlap"] < 0.3:
            continue
        out.append(
            _candidate(
                f"{ca} ↔ {cb}", [ca], [cb], a, b,
                verdict=f"不同名但同属「{family}」，仅作建议，需人工确认",
                semantic=True,
                needs_confirmation=True,
            )
        )

    out.sort(key=lambda r: (r["semantic"], not r.get("composite"), not r["one_to_one"], -r["overlap"]))
    return out[:limit]


def _loss(a: pd.DataFrame, ak: pd.Series, inter: set, keys: list[str]) -> dict:
    """被排除的样本长什么样：行数、涉及多少个体、多少时期，各举几个例子。"""
    drop = a[~ak.isin(inter)]
    out: dict = {"rows": int(len(drop)), "share": round(len(drop) / len(a), 4) if len(a) else 0.0}
    for col in keys[:2]:
        if col not in a.columns or drop.empty:
            continue
        vc = drop[col].astype(str).value_counts()
        out[col] = {
            "distinct": int(vc.size),
            "top": [{"value": k, "rows": int(v)} for k, v in vc.head(5).items()],
        }
    return out


def preview(a: pd.DataFrame, b: pd.DataFrame, ka: list[str], kb: list[str] | None = None, how: str = "inner") -> dict:
    """合并预览：执行前先把匹配率、样本损失、粒度变化摆出来。"""
    kb = kb or ka
    ak, bk = _join_key(a, ka), _join_key(b, kb)
    inter = set(ak.dropna()) & set(bk.dropna())

    ca, cb = ak.value_counts(), bk.value_counts()
    common = ca.index.intersection(cb.index)
    pairs = len(common)
    rows_inner = int((ca[common] * cb[common]).sum())
    a_only = int(ak.notna().sum()) - int(ca[common].sum())
    b_only = int(bk.notna().sum()) - int(cb[common].sum())
    rows_after = {"inner": rows_inner, "left": rows_inner + a_only, "outer": rows_inner + a_only + b_only}.get(how, rows_inner)

    grain = (
        "合并后仍是一对一：键唯一，粒度不变"
        if rows_inner == pairs
        else f"合并后会扩行：{pairs} 个共同键对应 {rows_inner} 行，键在至少一边重复"
    )
    return {
        "how": how,
        "keys": ka,
        "a_rows": len(a),
        "b_rows": len(b),
        "rows_after": int(rows_after),
        "row_change": int(rows_after) - len(a),
        "key_coverage": round(len(inter) / len(set(ak.dropna())), 4) if ak.notna().any() else 0.0,
        "matched_keys": len(inter),
        "a_only_keys": len(set(ak.dropna()) - inter),
        "b_only_keys": len(set(bk.dropna()) - inter),
        "duplicate_keys": {"a": int(ak.duplicated().sum()), "b": int(bk.duplicated().sum())},
        "grain": grain,
        "loss": _loss(a, ak, inter, ka),
        # 样例挑一个「规范化真的改变了取值」的键，否则学生看不出转换发生在哪
        "normalized_sample": [
            {"raw": str(raw), "normalized": str(norm)}
            for raw, norm in list(zip(a[_sample_key(a, ka)], _norm(a[_sample_key(a, ka)])))[:3]
        ],
    }


def _sample_key(a: pd.DataFrame, keys: list[str]) -> str:
    for k in keys:
        raw = a[k].astype(str).str.strip().fillna("")
        if (_norm(a[k]).fillna("") != raw).any():
            return k
    return keys[-1]


def conflicts(a: pd.DataFrame, b: pd.DataFrame, ka: list[str], kb: list[str] | None = None) -> list[str]:
    """同名但非连接键的列：口径可能不同，不能默默丢掉。"""
    joined = set(ka) | set(kb or ka)
    return [c for c in b.columns if c in a.columns and c not in joined]


def plan(a: pd.DataFrame, b: pd.DataFrame, names: tuple[str, str] = ("A", "B")) -> dict:
    """合并方案：候选键 + 推荐键的预览 + 冲突列 + 建议。"""
    keys = detect_keys(a, b)
    best = keys[0] if keys else None
    clash = conflicts(a, b, best["keys_a"], best["keys_b"]) if best else []

    advice: list[str] = []
    prev = None
    if not best:
        advice.append("两张表没有可用的同名列，也没有语义相近的键。需要先构造一个共同键（如统一的企业代码）。")
    else:
        prev = preview(a, b, best["keys_a"], best["keys_b"], "inner")
        if best["overlap"] < 0.3:
            advice.append(
                f"「{best['column']}」的重叠率只有 {best['overlap']:.0%}，很可能不是同一个概念"
                "（比如都叫「年份」但一个是财年一个是自然年）。合并前请人工确认。"
            )
        if not best["one_to_one"]:
            advice.append(f"「{best['column']}」在至少一边不唯一，{prev['grain']}。")
        if prev["loss"]["rows"]:
            advice.append(
                f"按内连接会丢掉主表 {prev['loss']['rows']} 行（{prev['loss']['share']:.1%}），"
                "下方列出了涉及的个体与时期，确认这些样本是不是可以丢。"
            )
        if clash:
            advice.append(f"有 {len(clash)} 个同名列来自辅助表但会与主表冲突：{'、'.join(clash[:5])}。执行时可选择保留哪一边。")
        if best["semantic"]:
            advice.append("这个键名称不同，系统只把它当作候选，执行前请确认两者确实是同一个概念。")

    return {
        "a": {"name": names[0], "rows": len(a), "cols": a.shape[1]},
        "b": {"name": names[1], "rows": len(b), "cols": b.shape[1]},
        "keys": keys,
        "recommended": best["column"] if best else "",
        "preview": prev,
        "conflicts": clash,
        "advice": advice,
    }


def merge(
    a: pd.DataFrame,
    b: pd.DataFrame,
    keys,
    how: str = "inner",
    conflict_policy: str = "keep_left",
) -> tuple[pd.DataFrame, dict]:
    """按指定键合并。conflict_policy：keep_left / keep_right / rename_both。"""
    pairs = _pairs(keys, a, b)
    ka, kb = [x for x, _ in pairs], [y for _, y in pairs]

    left, right = a.copy(), b.copy()
    left[JOIN], right[JOIN] = _join_key(a, ka), _join_key(b, kb)

    # 同名列：非连接键才算冲突，按策略处理
    clash = conflicts(a, b, ka, kb)
    if conflict_policy == "keep_right":
        left = left.drop(columns=[c for c in clash if c not in ka])
    elif conflict_policy != "rename_both":
        right = right.drop(columns=clash)

    # 右表的键列改名，否则会与左表键列同名、被 suffixes 拆成两列
    ren = {y: f"__b_{y}" for _, y in pairs}
    right = right.rename(columns=ren)

    before = preview(a, b, ka, kb, how)
    out = left.merge(right, on=JOIN, how=how, suffixes=("", "_b"))

    # 只存在于辅助表的行（left/outer）在左表键列上是空的，用右表的值补回来
    for x, y in pairs:
        out[x] = out[x].fillna(out[ren[y]]) if x in out.columns else out[ren[y]]
        out = out.drop(columns=[ren[y]])
    out = out.drop(columns=[JOIN])

    summary = {
        **before,
        "keys": ka,
        "key_pairs": [{"a": x, "b": y} for x, y in pairs],
        "rows_before": {"a": len(a), "b": len(b)},
        "rows_after": len(out),
        "row_change": len(out) - len(a),
        "new_columns": [c for c in out.columns if c not in a.columns],
        "conflict_policy": conflict_policy,
        "conflict_columns": clash,
    }
    return out, summary


def chain(
    datasets: list[tuple[str, pd.DataFrame]],
    how: str = "inner",
    conflict_policy: str = "keep_left",
    overrides: dict[int, list[dict]] | None = None,
) -> tuple[pd.DataFrame, list[dict]]:
    """把多份数据按顺序合并到主表上，每一步都留预览。

    现实里的研究数据从来不止两份（财务 + 股权 + 宏观）。逐份合并比一次性
    N 表 join 更好解释：每一步都能单独回答「这一步匹配了多少、丢了什么、粒度变没变」。

    不在这一步落盘：调用方决定要不要把结果存成数据集。
    """
    label, cur = datasets[0]
    steps: list[dict] = []
    for i, (name, df) in enumerate(datasets[1:]):
        p = plan(cur, df, (label, name))
        pairs = overrides.get(i) if overrides and i in overrides else None
        if pairs is None:
            best = p["keys"][0] if p["keys"] else None
            if best is None:
                steps.append({"source": name, "ok": False, "reason": "没有可用的连接键，这份数据无法并入", "candidates": []})
                continue
            pairs = [{"a": x, "b": y} for x, y in zip(best["keys_a"], best["keys_b"])]

        cur, summary = merge(cur, df, pairs, how, conflict_policy)
        steps.append(
            {
                "source": name,
                "ok": True,
                "keys": pairs,
                "label": "+".join(x["a"] for x in pairs),
                "preview": summary,
                "candidates": p["keys"][:4],
                "advice": p["advice"],
            }
        )
    return cur, steps


def notes(summary: dict) -> list[str]:
    """把合并结果翻译成「有什么代价」。"""
    out: list[str] = []
    cov = summary.get("key_coverage", 0.0)
    keys = "+".join(summary.get("keys", []))
    if cov < 0.5:
        out.append(f"组合键 {keys} 只有 {cov:.0%} 的取值能在辅助表里找到，内连接会丢掉大部分样本。")
    elif cov < 0.9:
        out.append(f"组合键 {keys} 匹配 {cov:.0%}，未匹配的行已按 {summary.get('how', 'inner')} 处理。")
    if summary.get("row_change", 0) > 0:
        out.append(f"合并后行数增加 {summary['row_change']} 行：{summary.get('grain', '')}。做回归前先想清楚分析单位。")
    loss = summary.get("loss") or {}
    if loss.get("rows"):
        detail = "；".join(
            f"{col} 涉及 {info['distinct']} 个取值（如 {'、'.join(str(t['value']) for t in info['top'][:3])}）"
            for col, info in loss.items()
            if isinstance(info, dict) and "distinct" in info
        )
        # 只有内连接会真的丢行；左/外连接保留这些行，只是辅助表字段为空
        how = summary.get("how", "inner")
        head = (
            f"被排除 {loss['rows']} 行"
            if how == "inner"
            else f"有 {loss['rows']} 行在辅助表里找不到（{how} 连接会保留，辅助表字段为空）"
        )
        out.append(head + (f"：{detail}" if detail else "") + "。")
    if summary.get("conflict_columns"):
        policy = {"keep_left": "保留主表", "keep_right": "保留辅助表", "rename_both": "两份都保留"}.get(
            summary.get("conflict_policy", ""), "保留主表"
        )
        out.append(f"同名列 {'、'.join(summary['conflict_columns'][:6])} 已按「{policy}」处理。")
    if summary.get("b_only_keys") and cov >= 0.9:
        out.append(f"辅助表有 {summary['b_only_keys']} 个键在主表里没有，已按 {summary.get('how', 'inner')} 处理。")
    return out
