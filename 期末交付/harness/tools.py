"""把 finmetrics 包装成 LLM 可调用的工具。

设计原则：
- 工具只负责计算与结构化输出，不替模型写结论；
- 所有工具都返回紧凑 JSON，避免一次把整张表塞进上下文；
- 计算失败时返回 ok=false + 人话错误，让模型自己改参数重试。
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

from finmetrics import describe as describe_mod
from finmetrics import effects, merge as merge_mod, planner, precheck, registry
from finmetrics.dataio import guess_panel
from finmetrics.schema import EstimateResult, ModelSpec


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, (pd.Timestamp,)):
        return value.isoformat()
    return value


def _compact_result(res: EstimateResult) -> dict:
    return {
        "estimator": res.estimator_label,
        "formula": res.formula,
        "nobs": res.nobs,
        "n_entities": res.n_entities,
        "n_periods": res.n_periods,
        "params": [
            {
                "name": c.name,
                "coef": round(c.coef, 6),
                "se": round(c.se, 6),
                "p": round(c.pvalue, 6),
                "ci": [round(c.ci_low, 6), round(c.ci_high, 6)],
            }
            for c in res.params
        ],
        "r2": res.r2,
        "r2_within": res.r2_within,
        "diagnostics": [
            {
                "key": d.key,
                "label": d.label,
                "value": d.value,
                "stat": d.statistic,
                "p": d.pvalue,
                "verdict": d.verdict,
                "message": d.message,
            }
            for d in res.diagnostics
        ],
        "warnings": res.warnings[:4],
        "sample_filter": res.sample_filter,
    }


def _compact_body(body: dict) -> dict:
    steps = []
    for step in body.get("steps") or []:
        result = step.get("result") or {}
        steps.append(
            {
                "label": step.get("label"),
                "result": {
                    "estimator": result.get("estimator_label"),
                    "formula": result.get("formula"),
                    "nobs": result.get("nobs"),
                    "params": [
                        {
                            "name": p.get("name"),
                            "coef": round(float(p.get("coef", 0)), 6),
                            "se": round(float(p.get("se", 0)), 6),
                            "p": round(float(p.get("pvalue", 0)), 6),
                        }
                        for p in result.get("params") or []
                    ],
                    "diagnostics": [
                        {
                            "key": d.get("key"),
                            "label": d.get("label"),
                            "value": d.get("value"),
                            "stat": d.get("statistic"),
                            "p": d.get("pvalue"),
                            "verdict": d.get("verdict"),
                        }
                        for d in result.get("diagnostics") or []
                    ],
                },
            }
        )
    extra = {
        k: v
        for k, v in body.items()
        if k
        not in {
            "kind",
            "title",
            "steps",
            "facts",
            "cautions",
            "params",
            "derived",
            "code",
        }
    }
    return _jsonable(
        {
            "kind": body.get("kind"),
            "title": body.get("title"),
            "facts": body.get("facts"),
            "cautions": body.get("cautions"),
            "params": body.get("params"),
            "steps": steps,
            "extra": extra,
        }
    )


def _fn(name: str, description: str, properties: dict, required: list[str] | None = None) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required or [],
            },
        },
    }


TOOL_SPECS = [
    _fn(
        "profile_data",
        "查看当前数据：行列数、列名与类型、缺失、重复、面板结构猜测。做任何分析前先调用。",
        {},
    ),
    _fn(
        "describe",
        "对指定列做描述统计（均值、标准差、分位数、异常值个数）。",
        {"columns": {"type": "array", "items": {"type": "string"}}},
        ["columns"],
    ),
    _fn(
        "planner",
        "根据 y 与候选 x 推荐模型，并给出前提与需要先检查的事项。",
        {
            "y": {"type": "string"},
            "x": {"type": "array", "items": {"type": "string"}},
            "entity": {"type": "string"},
            "time": {"type": "string"},
        },
        ["y", "x"],
    ),
    _fn(
        "precheck",
        "在估计前检查变量角色、缺失、共线性、面板结构等硬问题。",
        {
            "y": {"type": "string"},
            "x": {"type": "array", "items": {"type": "string"}},
            "model": {"type": "string", "enum": ["ols", "panel_pooled", "panel_fe", "panel_re"]},
            "entity": {"type": "string"},
            "time": {"type": "string"},
        },
        ["y", "x", "model"],
    ),
    _fn(
        "estimate",
        "执行 OLS / 混合面板 / 固定效应 / 随机效应估计，返回系数、标准误、p 值与诊断。"
        "可选 sample_years：只保留时间列落在这些年份的样本（如「只用 2015–2016 两期」的题）。",
        {
            "y": {"type": "string"},
            "x": {"type": "array", "items": {"type": "string"}},
            "model": {"type": "string", "enum": ["ols", "panel_pooled", "panel_fe", "panel_re"]},
            "entity": {"type": "string"},
            "time": {"type": "string"},
            "entity_effects": {"type": "boolean"},
            "time_effects": {"type": "boolean"},
            "se": {"type": "string", "enum": ["nonrobust", "robust", "cluster"]},
            "cluster": {"type": "string"},
            "sample_years": {"type": "array", "items": {"type": "number"}},
        },
        ["y", "x", "model"],
    ),
    _fn(
        "iv",
        "两阶段最小二乘（面板设定下先组内变换，即 FE-2SLS）。自动报告弱工具、过度识别与 DWH。",
        {
            "y": {"type": "string"},
            "exog": {"type": "array", "items": {"type": "string"}},
            "endog": {"type": "array", "items": {"type": "string"}},
            "instruments": {"type": "array", "items": {"type": "string"}},
            "model": {"type": "string", "enum": ["ols", "panel_fe"]},
            "entity": {"type": "string"},
            "time": {"type": "string"},
            "entity_effects": {"type": "boolean"},
            "time_effects": {"type": "boolean"},
            "se": {"type": "string", "enum": ["nonrobust", "robust", "cluster"]},
            "cluster": {"type": "string"},
        },
        ["y", "exog", "endog", "instruments", "model"],
    ),
    _fn(
        "did",
        "双重差分：treat × post。要求四格齐全，并提示平行趋势风险。"
        "可选 policy_time：以「时间列 ≥ policy_time」重新构造 post（用于伪政策/安慰剂检验）；"
        "可选 sample_max_year：只保留时间列 ≤ 该值的样本（用于把样本截到真政策前）。",
        {
            "y": {"type": "string"},
            "treat": {"type": "string"},
            "post": {"type": "string"},
            "x": {"type": "array", "items": {"type": "string"}},
            "model": {"type": "string", "enum": ["ols", "panel_pooled", "panel_fe", "panel_re"]},
            "entity": {"type": "string"},
            "time": {"type": "string"},
            "entity_effects": {"type": "boolean"},
            "time_effects": {"type": "boolean"},
            "se": {"type": "string", "enum": ["nonrobust", "robust", "cluster"]},
            "cluster": {"type": "string"},
            "policy_time": {"type": "number"},
            "sample_max_year": {"type": "number"},
        },
        ["y", "treat", "model"],
    ),
    _fn(
        "event_study",
        "事件研究：逐期 treat × 相对期系数，自动加时间固定效应并做前置期联合检验。",
        {
            "y": {"type": "string"},
            "treat": {"type": "string"},
            "policy_time": {"type": "number"},
            "x": {"type": "array", "items": {"type": "string"}},
            "window": {"type": "array", "items": {"type": "integer"}},
            "base": {"type": "integer"},
            "entity": {"type": "string"},
            "time": {"type": "string"},
            "se": {"type": "string", "enum": ["nonrobust", "robust", "cluster"]},
            "cluster": {"type": "string"},
        },
        ["y", "treat", "policy_time", "entity", "time"],
    ),
    _fn(
        "rd",
        "断点回归（sharp RD）：局部线性拟合，返回断点跳跃、带宽敏感性与协变量连续性。",
        {
            "y": {"type": "string"},
            "running": {"type": "string"},
            "cutoff": {"type": "number"},
            "bandwidth": {"type": "number"},
            "order": {"type": "integer"},
            "covars": {"type": "array", "items": {"type": "string"}},
            "se": {"type": "string", "enum": ["nonrobust", "robust", "cluster"]},
        },
        ["y", "running", "cutoff"],
    ),
    _fn(
        "complete_rows",
        "统计指定列同时非缺失的行数（整行删除后会剩多少样本）。",
        {"columns": {"type": "array", "items": {"type": "string"}}},
        ["columns"],
    ),
    _fn(
        "duplicate_rows",
        "统计按指定列组合的重复行数，例如 firm_id + year。",
        {"columns": {"type": "array", "items": {"type": "string"}}},
        ["columns"],
    ),
    _fn(
        "count_between",
        "统计某一列落在 [low, high] 区间内的观测数，用于断点附近的分布/堆积检查。",
        {
            "column": {"type": "string"},
            "low": {"type": "number"},
            "high": {"type": "number"},
        },
        ["column", "low", "high"],
    ),
    _fn(
        "cross_tab",
        "对两列做交叉计数（例如 treat×post 四个格子各有多少观测），用于 DID 四格检查。",
        {"column_a": {"type": "string"}, "column_b": {"type": "string"}},
        ["column_a", "column_b"],
    ),
    _fn(
        "winsorized_estimate",
        "先对指定列做分位数缩尾（winsorize），再做 OLS/面板估计；用于异常值敏感性。",
        {
            "y": {"type": "string"},
            "x": {"type": "array", "items": {"type": "string"}},
            "column": {"type": "string"},
            "lower": {"type": "number"},
            "upper": {"type": "number"},
            "se": {"type": "string", "enum": ["nonrobust", "robust"]},
        },
        ["y", "x", "column"],
    ),
    _fn(
        "merge_preview",
        "预览两份数据的合并：键匹配率、丢失行数、粒度变化。只读，不落盘。",
        {
            "left_file": {"type": "string"},
            "right_file": {"type": "string"},
            "left_keys": {"type": "array", "items": {"type": "string"}},
            "right_keys": {"type": "array", "items": {"type": "string"}},
            "how": {"type": "string", "enum": ["inner", "left", "outer"]},
        },
        ["left_file", "right_file"],
    ),
    _fn(
        "load_dataset",
        "切换到当前目录下的另一个数据文件（跨文件题目用）。返回新文件的形状与列名。",
        {"file": {"type": "string", "description": "文件名，例如 panel.csv"}},
        ["file"],
    ),
    _fn(
        "submit_answer",
        "提交最终答案。必须包含 answer、values、method、diagnostics、interpretation 五个字段。",
        {
            "answer": {"type": "string", "description": "结论摘要"},
            "values": {
                "type": "object",
                "description": "按题目 answer_keys 给出的数值，键名必须一致",
            },
            "method": {"type": "string", "description": "用了什么模型/估计量/标准误"},
            "diagnostics": {"type": "array", "items": {"type": "string"}},
            "interpretation": {"type": "string", "description": "经济/统计解释，含边界"},
        },
        ["answer", "values", "method", "diagnostics", "interpretation"],
    ),
]


@dataclass
class Toolbox:
    data_path: Path
    data_dir: Path | None = None

    def __post_init__(self) -> None:
        self.data_path = Path(self.data_path)
        self.data_dir = Path(self.data_dir or self.data_path.parent)
        self._df: pd.DataFrame | None = None
        self._cache: dict[str, dict] = {}

    @property
    def df(self) -> pd.DataFrame:
        if self._df is None:
            self._df = pd.read_csv(self.data_path)
        return self._df

    def tool_specs(self) -> list[dict]:
        return TOOL_SPECS

    def call(self, name: str, arguments: dict) -> dict:
        args = arguments or {}
        key = name + ":" + json.dumps(args, sort_keys=True, ensure_ascii=False)
        if key in self._cache:
            return self._cache[key]
        handler: Callable[[dict], dict] | None = getattr(self, f"_tool_{name}", None)
        if handler is None:
            return {"ok": False, "error": f"未知工具：{name}"}
        try:
            result = handler(args)
            result = {"ok": True, **_jsonable(result)}
        except Exception as exc:
            result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        self._cache[key] = result
        return result

    # ---- 工具实现 ----

    def _tool_load_dataset(self, args: dict) -> dict:
        name = Path(str(args["file"])).name
        path = self.data_dir / name
        if not path.exists():
            raise ValueError(f"文件不存在：{name}")
        self._df = pd.read_csv(path)
        self.data_path = path
        self._cache.clear()  # 数据集变了，按「工具+参数」键的缓存全部失效
        return {
            "file": name,
            "shape": [int(self._df.shape[0]), int(self._df.shape[1])],
            "columns": [str(c) for c in self._df.columns],
        }

    def _tool_profile_data(self, args: dict) -> dict:
        df = self.df
        panel = guess_panel(df)
        columns = [
            {
                "name": c,
                "dtype": str(df[c].dtype),
                "missing": int(df[c].isna().sum()),
                "unique": int(df[c].nunique(dropna=True)),
            }
            for c in df.columns
        ]
        return {
            "file": self.data_path.name,
            "shape": [int(df.shape[0]), int(df.shape[1])],
            "columns": columns,
            "duplicate_rows": int(df.duplicated().sum()),
            "panel": panel.model_dump() if panel else None,
            "head": _jsonable(df.head(3).to_dict(orient="records")),
        }

    def _tool_describe(self, args: dict) -> dict:
        columns = [str(c) for c in args.get("columns") or []]
        return {"stats": describe_mod.profile(self.df, columns)}

    def _tool_planner(self, args: dict) -> dict:
        df = self.df
        panel = guess_panel(df)
        plan = planner.recommend(
            df,
            y=str(args["y"]),
            x=[str(c) for c in args.get("x") or []],
            panel=panel,
        )
        return {"plan": plan.model_dump()}

    def _tool_precheck(self, args: dict) -> dict:
        spec = self._spec(args)
        items = precheck.run(self.df, spec)
        return {"items": [i.model_dump() for i in items], "summary": precheck.summary(items)}

    def _tool_estimate(self, args: dict) -> dict:
        frame = self._sample_frame(args)
        spec = self._spec(args)
        return {"result": _compact_result(registry.estimate(frame, spec))}

    def _sample_frame(self, args: dict) -> pd.DataFrame:
        years = args.get("sample_years")
        time = args.get("time")
        if years and time:
            keep = [float(y) for y in years]
            return self.df[self.df[time].astype(float).isin(keep)]
        return self.df

    def _tool_iv(self, args: dict) -> dict:
        spec = self._spec(
            {
                **args,
                "x": [*(args.get("exog") or []), *(args.get("endog") or [])],
            }
        )
        body = effects.iv(
            self.df,
            spec,
            endog=[str(c) for c in args.get("endog") or []],
            instruments=[str(c) for c in args.get("instruments") or []],
        )
        return {"analysis": _compact_body(body)}

    def _tool_did(self, args: dict) -> dict:
        frame = self.df
        time = args.get("time")
        sample_max_year = args.get("sample_max_year")
        if sample_max_year is not None and time:
            if not pd.api.types.is_numeric_dtype(frame[time]):
                raise ValueError(f"{time} 不是数值型年份，无法按 sample_max_year 筛样本")
            frame = frame[frame[time].astype(float) <= float(sample_max_year)]
        policy_time = args.get("policy_time")
        treat = str(args["treat"])
        post = str(args.get("post") or "post")
        if policy_time is not None:
            if not time:
                raise ValueError("policy_time 需要同时提供 time 列")
            if not pd.api.types.is_numeric_dtype(frame[time]):
                raise ValueError(f"{time} 不是数值型年份，无法按 policy_time 构造 post")
            frame = frame.copy()
            frame[post] = (frame[time].astype(float) >= float(policy_time)).astype(int)
        spec = self._spec(args)
        body = effects.did(frame, spec, treat=treat, post=post)
        return {"analysis": _compact_body(body)}

    def _tool_event_study(self, args: dict) -> dict:
        spec = self._spec({**args, "model": "panel_fe", "entity_effects": True})
        window = args.get("window") or [-3, 3]
        if len(window) != 2:
            raise ValueError("window 必须是 [左, 右] 两个整数")
        body = effects.event_study(
            self.df,
            spec,
            treat=str(args["treat"]),
            policy_time=float(args["policy_time"]),
            window=(int(window[0]), int(window[1])),
            base=int(args.get("base", -1)),
        )
        return {"analysis": _compact_body(body)}

    def _tool_rd(self, args: dict) -> dict:
        spec = self._spec(
            {
                "y": args["y"],
                "x": args.get("covars") or [],
                "model": "ols",
                "se": args.get("se", "robust"),
            }
        )
        body = effects.rd(
            self.df,
            spec,
            running=str(args["running"]),
            cutoff=float(args["cutoff"]),
            bandwidth=args.get("bandwidth"),
            order=int(args.get("order", 1)),
            covars=[str(c) for c in args.get("covars") or []],
        )
        return {"analysis": _compact_body(body)}

    def _tool_complete_rows(self, args: dict) -> dict:
        columns = [str(c) for c in args.get("columns") or []]
        return {"rows": int(len(self.df[columns].dropna())), "total": int(len(self.df))}

    def _tool_duplicate_rows(self, args: dict) -> dict:
        columns = [str(c) for c in args.get("columns") or []]
        return {"duplicates": int(self.df.duplicated(columns).sum()), "total": int(len(self.df))}

    def _tool_cross_tab(self, args: dict) -> dict:
        column_a = str(args["column_a"])
        column_b = str(args["column_b"])
        table = pd.crosstab(self.df[column_a], self.df[column_b])
        return {
            "table": {str(a): {str(b): int(v) for b, v in row.items()} for a, row in table.iterrows()},
            "total": int(len(self.df)),
        }

    def _tool_count_between(self, args: dict) -> dict:
        column = str(args["column"])
        low, high = float(args["low"]), float(args["high"])
        mask = self.df[column].between(low, high, inclusive="both")
        return {"count": int(mask.sum()), "total": int(len(self.df))}

    def _tool_winsorized_estimate(self, args: dict) -> dict:
        column = str(args["column"])
        lower = float(args.get("lower", 0.01))
        upper = float(args.get("upper", 0.99))
        lo, hi = self.df[column].quantile(lower), self.df[column].quantile(upper)
        frame = self.df.copy()
        frame[column] = frame[column].clip(lo, hi)
        spec = self._spec({**args, "model": "ols"})
        result = _compact_result(registry.estimate(frame, spec))
        result["winsor"] = {"column": column, "lower": lo, "upper": hi}
        return {"result": result}

    def _tool_merge_preview(self, args: dict) -> dict:
        left_name = Path(str(args["left_file"])).name
        right_name = Path(str(args["right_file"])).name
        left = pd.read_csv(self.data_dir / left_name)
        right = pd.read_csv(self.data_dir / right_name)
        left_keys = [str(c) for c in args.get("left_keys") or []]
        right_keys = [str(c) for c in args.get("right_keys") or []]
        if not left_keys:
            return {"candidates": merge_mod.detect_keys(left, right)}
        if not right_keys:
            right_keys = left_keys
        result = merge_mod.preview(
            left,
            right,
            left_keys,
            right_keys,
            how=str(args.get("how", "inner")),
        )
        return {"preview": result}

    def _tool_submit_answer(self, args: dict) -> dict:
        # 参数解析失败时（JSON 破损/截断）LLM 客户端会把原文塞进 _raw：
        # 这里抢救一次，尽量把 answer/values 等字段还原出来。
        if "_raw" in args and isinstance(args.get("_raw"), str):
            raw = args["_raw"]
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    args = {**parsed, **{k: v for k, v in args.items() if k != "_raw"}}
            except Exception:
                # 截断的 JSON：先抠 values 子对象（平衡括号），再抠 answer 字符串
                match = re.search(r'"values"\s*:\s*\{', raw)
                if match:
                    start = match.end() - 1
                    depth = 0
                    for i in range(start, len(raw)):
                        if raw[i] == "{":
                            depth += 1
                        elif raw[i] == "}":
                            depth -= 1
                            if depth == 0:
                                try:
                                    parsed_values = json.loads(raw[start : i + 1])
                                    if isinstance(parsed_values, dict):
                                        args["values"] = parsed_values
                                except Exception:
                                    pass
                                break
                match = re.search(r'"answer"\s*:\s*"((?:[^"\\]|\\.)*)"', raw)
                if match and not args.get("answer"):
                    args["answer"] = match.group(1)
        return {
            "submitted": True,
            "answer": str(args.get("answer", "")),
            "values": args.get("values") or {},
            "method": str(args.get("method", "")),
            "diagnostics": [str(x) for x in (args.get("diagnostics") or [])],
            "interpretation": str(args.get("interpretation", "")),
        }

    def _spec(self, args: dict) -> ModelSpec:
        model = str(args.get("model", "ols"))
        entity = args.get("entity")
        time = args.get("time")
        se = str(args.get("se", "nonrobust"))
        cluster = args.get("cluster")
        if model in {"panel_pooled", "panel_fe", "panel_re"}:
            if not entity:
                raise ValueError("面板模型必须提供 entity 列")
            if not time:
                raise ValueError("面板模型必须提供 time 列")
        if se == "cluster" and not cluster:
            cluster = entity
        return ModelSpec(
            model=model,  # type: ignore[arg-type]
            y=str(args["y"]),
            x=[str(c) for c in args.get("x") or []],
            entity=str(entity) if entity else None,
            time=str(time) if time else None,
            entity_effects=bool(args.get("entity_effects", model == "panel_fe")),
            time_effects=bool(args.get("time_effects", False)),
            se=se,  # type: ignore[arg-type]
            cluster=str(cluster) if cluster else None,
            drop_na=True,
        )
