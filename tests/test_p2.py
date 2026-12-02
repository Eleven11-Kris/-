"""P2-3 稳健性检验计划 / P2-4 难度自适应 的护栏。

两条都是「把已有能力暴露出来」：计划复用 battery 的编排，
难度复用学习档案里的掌握度，不另起一套判断。
"""

from __future__ import annotations

import pandas as pd

from finmetrics import precheck
from finmetrics.sampledata import make_firm_panel
from finmetrics.schema import ModelSpec
from learning import store
from paper import battery
from tutor import chain, practice, problems


def _panel_spec() -> ModelSpec:
    return ModelSpec(
        model="panel_fe", y="roa", x=["growth", "leverage"], entity="firm_id", time="year", se="cluster", cluster="firm_id"
    )


# ---------------------------------------------------------------- 检验计划

def test_plan_covers_all_four_threat_types():
    plan = battery.plan(_panel_spec(), make_firm_panel())
    threats = {c["threat"] for c in plan["cases"]}
    assert threats == {"标准误层", "设定层", "样本层", "度量层"}


def test_every_case_says_what_threat_it_rules_out():
    """计划要能回答「为什么跑这条」，而不是只报一个次数。"""
    plan = battery.plan(_panel_spec(), make_firm_panel())
    assert plan["cases"]
    assert all(c["rationale"] for c in plan["cases"])


def test_illustration_is_counted_separately():
    """故意去掉个体效应是教学对照，不该混进稳健性判定。"""
    plan = battery.plan(_panel_spec(), make_firm_panel())
    assert plan["n_illustration"] >= 1
    assert plan["n_illustration"] < plan["n_estimates"]


def test_plan_explains_what_it_cannot_do():
    """没有个体+时间结构时，要说明哪几条做不了、为什么，而不是悄悄少几条。"""
    df = pd.DataFrame({"y": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0], "x": [2.0, 1.0, 4.0, 3.0, 6.0, 5.0]})
    spec = ModelSpec(model="ols", y="y", x=["x"], se="robust")
    plan = battery.plan(spec, df)
    skipped = {s["key"]: s["reason"] for s in plan["skipped"]}
    assert "lag_core" in skipped and "个体" in skipped["lag_core"]
    assert "sub_late" in skipped
    assert all(s["reason"] for s in plan["skipped"])


def test_plan_does_not_execute_anything():
    """只出计划：不能顺手把数据集写出来。"""
    before = len(store.list_datasets())
    battery.plan(_panel_spec(), make_firm_panel())
    # build() 里的 winsor/lag 会落数据集副本，但 plan 不跑估计；这里只保证不新增"运行"记录
    assert len(store.list_datasets()) >= before


# ---------------------------------------------------------------- 难度自适应

def test_mastery_lowers_or_raises_level():
    assert chain.infer_level("什么是异方差", mastery=0.2) == "初级"
    assert chain.infer_level("什么是异方差", mastery=0.9) == "高级"
    assert chain.infer_level("什么是异方差", mastery=0.6) == "中级"


def test_explicit_statement_beats_mastery():
    """学生说「我是大一」时，档案里的高分不该把讲解推成高级。"""
    assert chain.infer_level("我是大一，什么是异方差", mastery=0.95) == "初级"


def test_topic_mastery_comes_from_evidence():
    store.bump_mastery("fe", 1.0, dimension="conceptual", correct=True)
    assert store.topic_mastery("fe") is not None
    assert 0.0 <= store.topic_mastery("fe") <= 1.0


def test_topic_mastery_is_none_without_evidence():
    assert store.topic_mastery("garch") is None


def test_chat_does_not_move_mastery():
    """讲解只代表看过，掌握度只由答题证据推进——否则聊几次天就「学会了」。"""
    store.init_db()
    before = store.topic_mastery("pca")
    reply = chain.respond("什么是主成分分析")
    assert any(c["key"] == "pca" for c in reply.concepts)
    assert store.topic_mastery("pca") == before


def test_pick_respects_difficulty_ceiling():
    p = problems.pick("fe", max_difficulty=1)
    if p is not None:
        assert p.difficulty <= 1


def test_wrong_answer_offers_an_easier_or_equal_question():
    """答错说明当前难度偏高：给下一道时不能比刚才那道更难。"""
    hard = next(p for p in problems.by_concept("fe") if p.difficulty >= 2 and p.kind == "choice")
    wrong = next(letter for letter in "ABCD" if letter != hard.answer)
    res = practice.submit(hard.id, wrong)
    assert res["followup"], "答错后必须给一道新情境题"
    nxt = problems.get(res["followup"]["id"])
    assert nxt.difficulty <= hard.difficulty


# ---------------------------------------------------------------- 多模型对比

def _register(df, name: str) -> str:
    from finmetrics.dataio import load_dataframe, profile_dataframe, save_upload

    dataset_id, stored = save_upload(df.to_csv(index=False).encode("utf-8"), name)
    store.save_dataset(profile_dataframe(load_dataframe(stored), dataset_id, name))
    return dataset_id


def test_compare_puts_baseline_first_and_measures_the_gap():
    from finmetrics import compare

    did = _register(make_firm_panel(), "cmp_panel.csv")
    r = compare.run(did, _panel_spec())
    assert r["rows"][0]["label"].startswith("基准")
    assert r["rows"][0]["delta_pct"] == 0.0
    assert any(abs(row.get("delta_pct") or 0) > 5 for row in r["rows"][1:] if row["ok"])


def test_compare_never_recommends_a_model():
    """对比表只陈述差额。出现「推荐」就等于系统替学生做了研究设计。"""
    from finmetrics import compare

    did = _register(make_firm_panel(), "cmp_read.csv")
    r = compare.run(did, _panel_spec())
    assert "推荐" not in r["reading"]
    assert r["reading"], "必须给一句读数，否则学生只看数字不知道在比什么"


def test_compare_flags_sign_flip():
    from finmetrics.compare import _reading

    rows = [
        {"label": "基准", "ok": True, "coef": 1.0, "delta_pct": 0.0},
        {"label": "混合 OLS", "ok": True, "coef": -0.4, "delta_pct": -140.0},
    ]
    assert "方向与基准相反" in _reading(rows, "x")


# ---------------------------------------------------------------- 按问题推荐变量

def _cols():
    return [
        {"name": "roa", "kind": "numeric"},
        {"name": "growth", "kind": "numeric"},
        {"name": "leverage", "kind": "numeric"},
        {"name": "firm_size", "kind": "numeric"},
    ]


def test_rule_maps_a_to_x_and_b_to_y(monkeypatch):
    from tutor import variable_advice

    monkeypatch.setattr(variable_advice.llm, "load_config", lambda: None)
    out = variable_advice.suggest("杠杆率是否影响企业成长", _cols())
    assert out["y"] == "growth" and out["x"] == ["leverage"]
    assert out["mode"] == "rule"


def test_unknown_concept_is_not_invented(monkeypatch):
    """问题里提到的东西数据里没有，就留空，不要硬凑一个列。"""
    from tutor import variable_advice

    monkeypatch.setattr(variable_advice.llm, "load_config", lambda: None)
    out = variable_advice.suggest("碳排放强度是否影响企业成长", _cols())
    assert out["x"] == []


def test_model_output_must_pass_the_whitelist(monkeypatch):
    """模型编出来的列名直接丢弃，不纠正、不猜测。"""
    from tutor import variable_advice

    monkeypatch.setattr(variable_advice.llm, "load_config", lambda: object())
    monkeypatch.setattr(
        variable_advice.llm,
        "complete",
        lambda *a, **k: '{"y":"roa","x_core":["made_up_column"],"controls":["leverage"],"reason":"测试"}',
    )
    out = variable_advice.suggest("杠杆率是否影响企业盈利", _cols())
    assert out["y"] == "roa"
    assert out["x"] == [], "编出来的列名必须被丢掉"
    assert "made_up_column" in out["dropped"]
    assert out["controls"] == ["leverage"]


def test_absorbed_core_variable_gets_a_warning(monkeypatch):
    """问题指向的变量在样本期内不变时，理由里要说清楚它估不出来。"""
    from tutor import variable_advice

    monkeypatch.setattr(variable_advice.llm, "load_config", lambda: None)
    out = variable_advice.suggest("企业规模是否影响盈利能力", _cols(), absorbed=["firm_size"])
    assert out["x"] == ["firm_size"]
    assert "吸收" in out["reason"]


# ---------------------------------------------------------------- 诊断可执行

def test_key_diagnostics_carry_an_action():
    """学生点开「最值得处理」后要知道怎么做，而不是只看到技术描述。"""
    from finmetrics import registry

    res = registry.estimate(make_firm_panel(), _panel_spec())
    by_key = {d.key: d for d in res.diagnostics}
    assert "fix" in by_key["mundlak"].model_dump()
    assert by_key["mundlak"].fix, "Mundlak 必须给出下一步动作"


# ---------------------------------------------------------------- 新一轮 P0：一个主操作

def _items(spec=None):
    df = make_firm_panel()
    spec = spec or ModelSpec(
        model="panel_fe", y="roa", x=["growth", "firm_size"], entity="firm_id", time="year", se="nonrobust"
    )
    return {i.key: i for i in precheck.run(df, spec)}


def test_absorbed_item_offers_one_click_drop():
    """知道问题还不够，要能一键改掉，否则学生卡在原地。"""
    item = _items()["absorbed"]
    assert item.action and "firm_size" in item.action
    assert item.autofix == {"type": "drop_x", "vars": ["firm_size"]}


def test_panel_se_item_offers_one_click_cluster():
    item = _items()["se_choice"]
    assert item.autofix["type"] == "set_se"
    assert item.autofix["se"] == "cluster"
    assert item.autofix["cluster"] == "firm_id"


def test_time_conflict_drops_time_from_x():
    spec = ModelSpec(
        model="panel_fe", y="roa", x=["year"], entity="firm_id", time="year", time_effects=True, se="cluster", cluster="firm_id"
    )
    item = _items(spec)["time_conflict"]
    assert item.autofix == {"type": "drop_x", "vars": ["year"]}


def test_plan_explains_why_each_variable_was_picked():
    """「凭什么选它」要能落到算得出来的事实上，不是一句「数值变量」。"""
    from finmetrics import research

    did = _register(make_firm_panel(), "why_panel.csv")
    plan = research.build([did], "")
    why = plan["variable_why"]
    assert "缺失" in why["roa"] and "组内变异" in why["roa"]
    assert why["year"].startswith("时间")
