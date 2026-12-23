"""数据读取与体检。

原则：原始文件永不修改，只在读取时生成诊断结果；
所有清洗动作都必须显式记录，供复现使用。
"""

from __future__ import annotations

import hashlib
import io
import os
import re
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from .schema import ColumnProfile, DatasetProfile, PanelGuess

# 运行产物落盘位置。测试与多实例通过环境变量隔离，否则会写进项目里的真实数据目录。
UPLOAD_DIR = Path(os.environ.get("FIN_UPLOAD_DIR", Path(__file__).resolve().parent.parent / "data" / "uploads"))
SUPPORTED = {".csv", ".txt", ".tsv", ".xlsx", ".xls", ".dta"}

_ID_EXACT = re.compile(r"(^|_)(id|code|ticker|symbol|entity|firm_id|stock_code)$", re.I)
_ID_HINT = re.compile(r"(id|code|ticker|symbol|firm|stock|entity|company|secu)", re.I)
_TIME_EXACT = re.compile(r"(^|_)(date|dt|time|year|month|quarter|period|ym|fyear)$", re.I)
_TIME_HINT = re.compile(r"(date|year|month|quarter|period|time)", re.I)
_Y_HINT = re.compile(r"(ret|return|yield|growth|roa|roe|spread|price|vol|sigma|y$)", re.I)


def _read_any(raw: bytes, suffix: str) -> pd.DataFrame:
    suffix = suffix.lower()
    if suffix in {".xlsx", ".xls"}:
        return pd.read_excel(io.BytesIO(raw))
    if suffix == ".dta":
        return pd.read_stata(io.BytesIO(raw))
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:  # pragma: no cover
        raise ValueError("无法识别文件编码，请另存为 UTF-8 CSV")
    sep = "\t" if suffix == ".tsv" else None
    if sep is None:
        head = "\n".join(text.splitlines()[:5])
        sep = max([",", ";", "\t", "|"], key=head.count) if head else ","
    return pd.read_csv(io.StringIO(text), sep=sep)


def load_dataframe(path: Path) -> pd.DataFrame:
    raw = Path(path).read_bytes()
    df = _read_any(raw, Path(path).suffix)
    df.columns = [str(c).strip() for c in df.columns]
    return df


def save_upload(raw: bytes, filename: str) -> tuple[str, Path]:
    """保存上传文件，返回 (dataset_id, 路径)。同名文件内容一致时复用 id。"""
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED:
        raise ValueError(f"不支持的格式 {suffix}，目前支持 CSV / Excel / Stata DTA")
    digest = hashlib.sha1(raw).hexdigest()[:10]
    stem = re.sub(r"[^A-Za-z0-9\u4e00-\u9fa5_-]", "_", Path(filename).stem)[:40]
    dataset_id = f"{stem}_{digest}"
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    target = UPLOAD_DIR / f"{dataset_id}{suffix}"
    if not target.exists():
        target.write_bytes(raw)
    return dataset_id, target


def resolve_dataset(dataset_id: str) -> Path:
    for p in sorted(UPLOAD_DIR.glob(f"{dataset_id}.*")):
        if p.suffix.lower() in SUPPORTED:
            return p
    raise FileNotFoundError(f"找不到数据集 {dataset_id}")


def _entity_score(s: pd.Series) -> Optional[float]:
    """个体列打分。核心判断：ID 通常是整数或字符串，浮点连续变量不能当 ID。"""
    n = len(s)
    nun = int(s.nunique(dropna=True))
    name = str(s.name)
    if nun < 2 or nun > n * 0.7:
        return None

    is_float = pd.api.types.is_float_dtype(s)
    if is_float:
        # 浮点列只有在名字明确是 ID、且取值全是整数时才可能是个体标识
        vals = s.dropna()
        if not (_ID_EXACT.search(name) and len(vals) and np.allclose(np.mod(vals.to_numpy(dtype=float), 1), 0)):
            return None
        score = 0.0
    else:
        score = 1.0

    if _ID_EXACT.search(name):
        score += 3.0
    elif _ID_HINT.search(name):
        score += 0.5
    if not pd.api.types.is_numeric_dtype(s):
        score += 0.5
    return score


def _time_score(s: pd.Series) -> Optional[float]:
    n = len(s)
    nun = int(s.nunique(dropna=True))
    name = str(s.name)
    if nun < 2:
        return None
    if pd.api.types.is_datetime64_any_dtype(s):
        return 4.0
    if pd.api.types.is_numeric_dtype(s):
        vals = s.dropna()
        if len(vals) and float(vals.between(1900, 2101).mean()) > 0.9 and nun < max(3, n * 0.5):
            return 3.0 + (1.0 if _TIME_EXACT.search(name) else 0.0)
        if _TIME_EXACT.search(name) and nun < n * 0.5:
            return 2.0
        return None
    if _TIME_EXACT.search(name):
        return 1.5
    if _TIME_HINT.search(name):
        return 1.0
    return None


def guess_panel(df: pd.DataFrame) -> Optional[PanelGuess]:
    n = len(df)
    if n < 6:
        return None

    entity_cands: list[tuple[float, str]] = []
    time_cands: list[tuple[float, str]] = []
    for col in df.columns:
        s = df[col]
        ts = _time_score(s)
        if ts is not None:
            time_cands.append((ts, col))
            continue
        es = _entity_score(s)
        if es is not None:
            entity_cands.append((es, col))

    if not entity_cands or not time_cands:
        return None

    entity_col = max(entity_cands)[1]
    time_col = max(time_cands)[1]
    if entity_col == time_col:
        return None

    sub = df[[entity_col, time_col]].dropna()
    n_ent = int(sub[entity_col].nunique())
    n_per = int(sub[time_col].nunique())
    if n_ent < 2 or n_per < 2:
        return None

    obs_ratio = len(sub) / (n_ent * n_per) if n_ent * n_per else 0.0
    notes: list[str] = []
    balanced = obs_ratio > 0.98

    time_is_regular = True
    try:
        if pd.api.types.is_numeric_dtype(sub[time_col]):
            periods = np.sort(sub[time_col].unique())
            if len(periods) > 2:
                diffs = np.diff(periods.astype(float))
                time_is_regular = bool(np.allclose(diffs, diffs[0]))
        elif pd.api.types.is_datetime64_any_dtype(sub[time_col]):
            periods = np.sort(sub[time_col].unique())
            if len(periods) > 2:
                deltas = pd.Series(periods).diff().dropna().dt.days.to_numpy()
                time_is_regular = bool(np.allclose(deltas, deltas[0]))
    except Exception:  # pragma: no cover - 仅诊断用
        time_is_regular = True

    if not balanced:
        notes.append(
            f"面板不平衡：实际观测 {len(sub)} 条，满格应为 {n_ent * n_per} 条"
            f"（覆盖率 {obs_ratio:.1%}），可能存在退出/停牌/缺失。"
        )
    if not time_is_regular:
        notes.append("时间间隔不均匀，做时间序列模型前需要先处理频率。")
    if n_ent > n * 0.9:
        notes.append("个体数接近样本量，面板维度可能识别有误。")

    return PanelGuess(
        entity_col=entity_col,
        time_col=time_col,
        n_entities=n_ent,
        n_periods=n_per,
        balanced=balanced,
        obs_ratio=round(obs_ratio, 4),
        time_is_regular=time_is_regular,
        notes=notes,
    )


_PLACEHOLDERS = {"", "—", "-", "－", "−", "--", "na", "n/a", "nan", "none", "null"}


def looks_numeric_text(s: pd.Series) -> bool:
    """看起来是数值、只是被 %、千分位或占位符弄成了字符串。

    不靠列名猜：去掉符号后至少 80% 能转成数字，才算「数值列混进了符号」；
    真正的分类列（行业、评级）不会命中。
    """
    vals = s.dropna().astype(str).str.strip()
    if len(vals) < 3:
        return False
    if not vals.str.contains(r"[%％,，]|^[—\-－−]+$", regex=True).any():
        return False
    # 占位符本来就是缺失，不该拉低「像数值」的比例
    placeholder = vals.str.lower().isin(_PLACEHOLDERS) | vals.str.match(r"^[—\-－−_]+$")
    check = vals[~placeholder]
    if check.empty:
        return False
    cleaned = check.str.replace(r"[%％,，\s]", "", regex=True).str.lower()
    cleaned = cleaned.where(~cleaned.isin(_PLACEHOLDERS), np.nan)
    return bool(pd.to_numeric(cleaned, errors="coerce").notna().mean() >= 0.8)


def profile_dataframe(df: pd.DataFrame, dataset_id: str, filename: str) -> DatasetProfile:
    n = len(df)
    cols: list[ColumnProfile] = []
    for col in df.columns:
        s = df[col]
        missing = int(s.isna().sum())
        is_num = bool(pd.api.types.is_numeric_dtype(s))
        is_dt = bool(pd.api.types.is_datetime64_any_dtype(s))
        cp = ColumnProfile(
            name=str(col),
            dtype=str(s.dtype),
            non_null=int(n - missing),
            missing=missing,
            missing_rate=round(missing / n, 4) if n else 0.0,
            nunique=int(s.nunique(dropna=True)),
            is_numeric=is_num,
            is_datetime=is_dt,
            sample_values=[str(v) for v in s.dropna().head(3).tolist()],
        )
        if is_num and s.notna().any():
            cp.mean = _safe_float(s.mean())
            cp.std = _safe_float(s.std())
            cp.min = _safe_float(s.min())
            cp.max = _safe_float(s.max())
        cols.append(cp)

    warnings: list[str] = []
    dup = int(df.duplicated().sum())
    if dup:
        warnings.append(f"存在 {dup} 行完全重复的观测，可能是同一记录被重复录入。")

    const_cols = [c.name for c in cols if c.nunique <= 1]
    if const_cols:
        warnings.append(f"常量列（无变异，不能进模型）：{', '.join(const_cols[:5])}")

    high_missing = [c.name for c in cols if c.missing_rate > 0.3]
    if high_missing:
        warnings.append(f"缺失率超过 30% 的变量：{', '.join(high_missing[:5])}，删除样本前需谨慎。")

    dirty = [c.name for c in cols if not c.is_numeric and looks_numeric_text(df[c.name])]
    if dirty:
        warnings.append(
            f"这些列看起来是数值，但含 %、千分位逗号或「—」等占位符：{', '.join(dirty[:5])}。"
            "可先用「构造指标 → 清洗为数值」转换。"
        )

    panel = guess_panel(df)

    numeric = [c.name for c in cols if c.is_numeric and c.nunique > 2]
    suggested_y = None
    for name in numeric:
        if _Y_HINT.search(name.lower()):
            suggested_y = name
            break
    if suggested_y is None and numeric:
        suggested_y = numeric[-1]
    suggested_x = [c for c in numeric if c != suggested_y][:4]

    return DatasetProfile(
        dataset_id=dataset_id,
        filename=filename,
        n_rows=n,
        n_cols=len(df.columns),
        columns=cols,
        duplicate_rows=dup,
        panel=panel,
        warnings=warnings,
        suggested_y=suggested_y,
        suggested_x=suggested_x,
    )


def _safe_float(v) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if not np.isfinite(f) else round(f, 6)


def build_model_frame(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """只取建模需要的列，保证顺序稳定。"""
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise KeyError(f"数据集中不存在列：{missing}")
    return df[cols].copy()
