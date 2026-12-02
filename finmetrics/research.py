"""研究方案：把「AI 读一遍数据给段建议」换成一份可执行、可确认的方案。

旧流程的产出是一段文字，学生还得自己翻译成研究动作。这里改成结构化输出：
用哪份数据、哪个变量当 Y、键是什么、合并会丢多少行、合并后还是不是面板。

**方案由规则算出来，模型只在末尾补一段话。** 学生要确认的是决策，不是读文字。
"""

from __future__ import annotations

from finmetrics import eligibility
from finmetrics import merge as datamerge
from finmetrics import roles as rolemod
from finmetrics.dataio import load_dataframe, profile_dataframe, resolve_dataset
from learning import store


def _facts(dataset_id: str) -> dict:
    df = load_dataframe(resolve_dataset(dataset_id))
    prof = store.get_profile(dataset_id) or profile_dataframe(df, dataset_id, "data.csv")
    el = eligibility.analyse(df, prof)
    return {"id": dataset_id, "df": df, "profile": prof, "eligibility": el, "roles": rolemod.recommend(df, prof)}


def _why(v: dict) -> str:
    """一个变量被选中的依据：只列算得出来的事实。"""
    ev = v.get("evidence") or {}
    bits = [{"numeric": "数值", "datetime": "时间", "categorical": "分类", "id": "标识", "text": "文本"}.get(v["kind"], v["kind"])]
    if ev.get("missing_rate") is not None:
        bits.append(f"缺失 {ev['missing_rate']:.0%}")
    if ev.get("within_share") is not None:
        bits.append(f"组内变异 {ev['within_share']:.0%}")
    if ev.get("n_unique"):
        bits.append(f"{ev['n_unique']} 个取值")
    return "，".join(bits)


def _grain(f: dict, rows: int | None = None) -> dict:
    panel = f["profile"].panel
    return {
        "structure": f["eligibility"].structure,
        "rows": rows if rows is not None else len(f["df"]),
        "cols": int(f["df"].shape[1]),
        "entities": getattr(panel, "n_entities", None),
        "periods": getattr(panel, "n_periods", None),
        "balanced": getattr(panel, "balanced", None),
        "entity": getattr(panel, "entity_col", None),
        "time": getattr(panel, "time_col", None),
    }


def build(dataset_ids: list[str], question: str = "") -> dict:
    """给出一份研究方案：变量角色、键、合并预览、粒度、下一步。"""
    facts = [_facts(d) for d in dataset_ids[:5]]
    # 主表选有面板结构、且数值变量最多的那份；其余作为辅助表
    primary = max(facts, key=lambda f: (f["eligibility"].structure == "panel", f["eligibility"].numeric_count))
    sug = primary["roles"]["suggested"]
    others = [f for f in facts if f["id"] != primary["id"]]

    grain = _grain(primary)
    # 个体键与时间键不是解释变量：把它们放进右边，模型会变成「线性趋势」或被吸收
    skip = {sug.get("y"), grain["entity"], grain["time"]}
    numeric = [v["name"] for v in primary["roles"]["variables"] if v["kind"] == "numeric"]
    y = sug.get("y") or ""
    xs = [c for c in numeric if c not in skip][:1]
    # 组内没有变异的变量在 FE 下估不出来，不该默认塞进控制变量
    absorbed = {
        v["name"]: r["why"]
        for v in primary["roles"]["variables"]
        for r in v["roles"]
        if r["role"] == "exclude" and "固定效应" in r["why"]
    }
    controls = [c for c in numeric if c not in skip and c not in xs and c not in absorbed][:4]
    excluded = primary["roles"]["excluded"] + list(absorbed)

    merge_plan = None
    if others:
        frames = [(primary["profile"].filename, primary["df"])] + [(o["profile"].filename, o["df"]) for o in others]
        _, steps = datamerge.chain(frames)
        merge_plan = {
            "steps": steps,
            "recommended": " → ".join(s["label"] for s in steps if s["ok"]),
            "preview": steps[-1]["preview"] if steps and steps[-1]["ok"] else None,
            "aux_ids": [o["id"] for o in others],
        }

    if merge_plan and merge_plan.get("preview"):
        grain["after_merge_rows"] = merge_plan["preview"]["rows_after"]
        # 粒度说明只对单步合并无歧义；多步时每一步的粒度写在各自的 step 里
        grain["after_merge_grain"] = merge_plan["preview"]["grain"] if len(merge_plan["steps"]) == 1 else ""

    actions = [
        {"label": "确认变量角色", "hint": f"Y={y or '未定'}；核心 X={'、'.join(xs) or '未定'}；控制变量 {len(controls)} 个"},
    ]
    if merge_plan and merge_plan.get("preview"):
        ok = [s for s in merge_plan["steps"] if s["ok"]]
        actions.append(
            {
                "label": "确认合并方案",
                "hint": f"{len(ok)} 份辅助表逐步并入，最终 {merge_plan['preview']['rows_after']} 行"
                + (f"（第一步 {ok[0]['label']} 覆盖 {ok[0]['preview']['key_coverage']:.0%}）" if ok else ""),
            }
        )
    actions += [
        {"label": "生成分析数据集", "hint": "合并结果会存为新数据集并记录血缘"},
        {"label": "进入计量页", "hint": "先看预检查，再跑基准回归"},
    ]

    return {
        "question": question,
        "primary": {"id": primary["id"], "filename": primary["profile"].filename},
        "datasets": [
            {
                "id": f["id"],
                "filename": f["profile"].filename,
                "role": "主表" if f["id"] == primary["id"] else "辅助表",
                "rows": len(f["df"]),
                "cols": int(f["df"].shape[1]),
                "structure": f["eligibility"].structure,
            }
            for f in facts
        ],
        "variables": {"y": y, "x": xs, "controls": controls, "excluded": excluded},
        "keys": {"entity": grain["entity"], "time": grain["time"], "merge": merge_plan["recommended"] if merge_plan else ""},
        "grain": grain,
        "merge": merge_plan,
        "blockers": primary["eligibility"].blockers,
        # 供「按问题推荐变量」使用：真实列名 + 会被吸收的列，不额外再读一遍数据
        "pool": [{"name": v["name"], "kind": v["kind"]} for v in primary["roles"]["variables"]],
        "absorbed": list(absorbed),
        # 每个变量「凭什么被选上」：缺失率、组内变异、取值数，全部来自计算
        "variable_why": {v["name"]: _why(v) for v in primary["roles"]["variables"]},
        "next_actions": actions,
        "evidence": [
            f"结构判定：{primary['eligibility'].structure}（{primary['eligibility'].structure_reason}）",
            f"数值变量 {primary['eligibility'].numeric_count} 个，排除 {len(excluded)} 列（常量 / 长文本 / 组内无变异）",
        ]
        + ([f"合并预览：{merge_plan['preview']['grain']}"] if merge_plan and merge_plan.get("preview") else []),
    }
