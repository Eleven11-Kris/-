"""数据结构判定与模型适用性测试。

这里守的是评审里最重的一条：**不能让不具备条件的数据继续跑面板回归**。
核心场景是「一份政策文本库被当成面板数据」，用合成数据复现。
"""

from __future__ import annotations

import pandas as pd
import pytest

from finmetrics import eligibility
from finmetrics.dataio import load_dataframe
from finmetrics.sampledata import ensure_samples
from pathlib import Path


def _policy_corpus(n: int = 300) -> pd.DataFrame:
    """模拟政策文本库：常量列、长文本、日期字符串、URL、只有 1 个数值变量。"""
    orgs = [f"机关{i % 40}" for i in range(n)]
    base = pd.Timestamp("2024-01-01")
    dates = [(base + pd.Timedelta(days=i % 60)).strftime("%Y-%m-%d") for i in range(n)]
    return pd.DataFrame(
        {
            "网站": ["中国政府网"] * n,
            "栏目": ["其他文件", "国务院文件", "部门文件"] * (n // 3) + ["其他文件"] * (n % 3),
            "标题": [f"关于印发第{i}号文件的通知" for i in range(n)],
            "发文机关": orgs,
            "发布日期": dates,
            "摘要": ["新华社北京电 " + "内容" * 80 + str(i) for i in range(n)],
            "正文": ["正文内容 " + "段落" * 200 + str(i) for i in range(n)],
            "字数": [600 + (i * 37) % 90 for i in range(n)],
            "链接": [f"https://www.gov.cn/zhengce/content_{i}.htm" for i in range(n)],
        }
    )


def _firm_panel() -> pd.DataFrame:
    return load_dataframe(ensure_samples()["firm_panel"])


def _cross_section() -> pd.DataFrame:
    return load_dataframe(ensure_samples()["cross_section"])


# ---------------------------------------------------------------- 结构判定

def test_policy_corpus_is_text_not_panel():
    el = eligibility.analyse(_policy_corpus())
    assert el.structure == "text"
    assert el.numeric_count == 1


def test_policy_corpus_blocks_every_regression_model():
    el = eligibility.analyse(_policy_corpus())
    assert eligibility.allowed_models(el) == set()
    assert el.blockers, "必须给出阻断原因"


def test_policy_corpus_reports_actionable_advice():
    el = eligibility.analyse(_policy_corpus())
    joined = " ".join(el.advice)
    assert "文本" in joined
    assert "常量列" in joined


def test_firm_panel_allows_all_models():
    el = eligibility.analyse(_firm_panel())
    assert el.structure == "panel"
    assert eligibility.allowed_models(el) == {"ols", "panel_pooled", "panel_fe", "panel_re"}


def test_cross_section_allows_only_ols():
    el = eligibility.analyse(_cross_section())
    assert el.structure == "cross_section"
    assert eligibility.allowed_models(el) == {"ols"}


def test_panel_requires_unique_entity_time_pairs():
    df = _firm_panel()
    dup = pd.concat([df, df.head(60)], ignore_index=True)  # 制造重复的个体—时间
    el = eligibility.analyse(dup)
    assert el.structure != "panel"
    assert "panel_fe" not in eligibility.allowed_models(el)
    fe = next(m for m in el.models if m.model == "panel_fe")
    assert "不构成标准面板" in fe.reason


# ---------------------------------------------------------------- 变量分类

def test_constant_column_is_marked_constant():
    df = _policy_corpus()
    info = eligibility.classify(df, "网站")
    assert info.kind == "constant"
    assert "没有任何信息量" in info.role_hint


def test_long_text_is_marked_text():
    df = _policy_corpus()
    assert eligibility.classify(df, "正文").kind == "text"


def test_url_column_is_marked_url():
    df = _policy_corpus()
    assert eligibility.classify(df, "链接").kind == "url"


def test_date_string_is_parsed_as_datetime():
    df = _policy_corpus()
    assert eligibility.classify(df, "发布日期").kind == "datetime"


def test_continuous_float_is_numeric_not_id():
    df = _cross_section()
    # 每行都不同的浮点变量不能被当成标识
    assert eligibility.classify(df, "return_annual").kind == "numeric"


def test_unique_string_is_id():
    df = _policy_corpus()
    assert eligibility.classify(df, "标题").kind == "id"


# ---------------------------------------------------------------- 候选识别

def test_numeric_variable_is_never_an_entity_candidate():
    el = eligibility.analyse(_policy_corpus())
    names = {c.name for c in el.entity_candidates}
    assert "字数" not in names, "连续数值变量不能被选成个体标识"


def test_constant_column_is_never_an_entity_candidate():
    el = eligibility.analyse(_policy_corpus())
    names = {c.name for c in el.entity_candidates}
    assert "网站" not in names


def test_time_candidates_come_from_datetime_columns():
    el = eligibility.analyse(_policy_corpus())
    names = {c.name for c in el.time_candidates}
    assert "发布日期" in names


def test_inferred_role_always_needs_confirmation():
    el = eligibility.analyse(_policy_corpus())
    assert all(v.needs_confirmation for v in el.variables)
