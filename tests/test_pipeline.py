"""流程测试：沙箱、教学链、课程材料、学习档案。

这些测试保证「能力边界」不被悄悄放宽：
- 沙箱必须真的断网、真的超时；
- 教学链在没有结果时不许给结论；
- 解读里的数字必须来自计算结果。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from finmetrics import runner
from finmetrics.dataio import load_dataframe, profile_dataframe, save_upload
from finmetrics.registry import estimate
from finmetrics.sandbox import run_script
from finmetrics.sampledata import ensure_samples, make_firm_panel
from finmetrics.schema import ModelSpec
from learning import store
from tutor import chain, materials, misconceptions

WORK = Path(__file__).resolve().parent.parent / "_scratch" / "tests"


# ---------------------------------------------------------------- 沙箱
def test_sandbox_blocks_network(tmp_path):
    out = run_script(
        """
import socket
try:
    socket.create_connection(("1.1.1.1", 80), timeout=2)
    print("NETWORK_ALLOWED")
except Exception as exc:
    print("BLOCKED", type(exc).__name__)
""",
        tmp_path / "net",
        timeout=20,
    )
    assert "BLOCKED" in out.stdout
    assert "NETWORK_ALLOWED" not in out.stdout


def test_sandbox_enforces_timeout(tmp_path):
    out = run_script("import time\ntime.sleep(30)\n", tmp_path / "slow", timeout=2)
    assert out.timed_out is True
    assert out.ok is False


# ---------------------------------------------------------------- 端到端
def _register_sample() -> str:
    files = ensure_samples()
    dataset_id, path = save_upload(files["firm_panel"].read_bytes(), "firm_panel.csv")
    df = load_dataframe(path)
    prof = profile_dataframe(df, dataset_id, "firm_panel.csv")
    store.init_db()
    store.save_dataset(prof)
    return dataset_id


def test_runner_writes_full_audit_trail():
    ds = _register_sample()
    spec = ModelSpec(
        model="panel_fe", y="roa", x=["growth", "leverage"], entity="firm_id", time="year", se="cluster", cluster="firm_id"
    )
    rec = runner.execute(ds, spec)
    assert rec.status == "ok", rec.error
    assert rec.result is not None
    assert rec.result.nobs == 475

    d = Path(rec.artifacts["dir"])
    for name in ("input.csv", "spec.json", "analysis.py", "stdout.log", "stderr.log", "result.json", "meta.json"):
        assert (d / name).exists(), f"缺少审计文件 {name}"
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    assert meta["dataset_sha256_16"]
    assert meta["returncode"] == 0
    assert "in-process" in meta["isolation"], "默认应走进程内快速模式"


def test_runner_defaults_to_inproc(monkeypatch):
    from finmetrics import runner

    monkeypatch.delenv("FIN_RUN_ISOLATION", raising=False)
    assert runner._isolation_mode() == "inproc"
    monkeypatch.setenv("FIN_RUN_ISOLATION", "process")
    assert runner._isolation_mode() == "process"


def test_runner_records_failure_instead_of_raising():
    ds = _register_sample()
    spec = ModelSpec(model="panel_fe", y="roa", x=["nope"], entity="firm_id", time="year")
    rec = runner.execute(ds, spec)
    assert rec.status == "failed"
    assert rec.error


# ---------------------------------------------------------------- 教学链
def test_chat_compares_standard_error_choices():
    """问「稳健 vs 普通标准误」时不能只讲异方差，要把三种口径和怎么选说清。"""
    reply = chain.respond("稳健标准误和普通标准误有什么区别？我的论文该用哪个？")
    assert reply.intent == "concept"
    assert "HC1" in reply.answer and "聚类" in reply.answer
    assert {c["key"] for c in reply.concepts} >= {"se", "hetero"}


def test_chain_gives_plan_instead_of_asking_back():
    """新版助手：没有数据也直接给方案，不再用反问拦住用户。"""
    reply = chain.respond("帮我跑个回归，直接给我结论")
    assert reply.intent == "empirical"
    assert reply.probe == ""
    assert "计量形式" in reply.answer or "模型与设定" in reply.answer


def test_chain_flags_misconception_and_asks_probe():
    store.init_db()
    reply = chain.respond("加了固定效应之后就没有内生性了吧？")
    assert reply.misconceptions
    assert reply.probe == "", "助手模式不再用反问收尾"
    assert reply.misconceptions[0]["key"] == "fe_endogeneity"
    assert "先停一下" in reply.answer, "仍然要指出误解，只是不再用反问收尾"


def test_result_explanation_uses_real_numbers():
    store.init_db()
    df = make_firm_panel()
    spec = ModelSpec(model="panel_fe", y="roa", x=["growth", "leverage"], entity="firm_id", time="year")
    res = estimate(df, spec)
    reply = chain.respond("这个结果怎么解读？", result=res, spec=spec)
    growth = [p for p in res.params if p.name == "growth"][0]
    assert f"{growth.coef:.4f}" in reply.answer
    assert "不能直接说因果" in reply.answer


def test_layered_teaching_respects_level():
    store.init_db()
    low = chain.respond("什么是固定效应", level="初级")
    high = chain.respond("什么是固定效应", level="高级")
    assert "$$" not in low.answer, "初级不应给公式"
    assert "$$" in high.answer, "高级应给公式"


# ---------------------------------------------------------------- 课程材料
def test_material_ingest_and_search(tmp_path, monkeypatch):
    # 隔离到临时目录：真实材料库里已经有课件，不能拿它当测试语料
    monkeypatch.setattr(materials, "MATERIAL_DIR", tmp_path)
    txt = "第三章 异方差。当误差项的方差随解释变量变化时，OLS 系数仍然无偏，但标准误不再可靠。"
    info = materials.ingest(txt.encode("utf-8"), "计量讲义_第三章.txt")
    hits = materials.search("异方差会影响系数吗")
    assert hits
    assert any(h["material_id"] == info["material_id"] for h in hits)


# ---------------------------------------------------------------- 误解库
@pytest.mark.parametrize(
    "text,key",
    [
        ("我的R2很高，所以模型应该没问题", "r2_goodness"),
        ("p值很小，说明效应很大", "pvalue_effect"),
        ("不显著所以说明没关系", "pvalue_null"),
        ("加了固定效应就没有内生性了", "fe_endogeneity"),
        ("用聚类标准误就能解决所有问题", "cluster_fix"),
        ("控制变量越多越好", "more_controls_better"),
        ("不显著我就换个样本试试", "p_hacking"),
        ("存在异方差，所以系数估计有偏", "hetero_biased"),
        ("价格直接拿来回归就行", "level_regression"),
        ("缺失值直接删掉就可以", "dropna_ok"),
        ("VIF 太高应该删掉一个变量", "multicollinearity_drop"),
        ("相关系数高说明有因果关系", "correlation_causal"),
    ],
)
def test_misconception_detection(text, key):
    assert any(h["key"] == key for h in misconceptions.detect(text))


@pytest.mark.parametrize(
    "text",
    ["什么是固定效应？", "固定效应会吸收不随时间变化的变量", "我用稳健标准误处理了异方差", "这个模型R2是0.35"],
)
def test_misconception_no_false_positive(text):
    assert misconceptions.detect(text) == []


# ---------------------------------------------------------------- 学习档案
def test_mastery_moves_with_evidence():
    store.init_db()
    before = {t["topic"]: t["mastery"] for t in store.profile_summary()["topics"]}.get("fe", 0.5)
    store.bump_mastery("fe", 0.0)
    after = {t["topic"]: t["mastery"] for t in store.profile_summary()["topics"]}["fe"]
    assert after <= before + 1e-9


def test_paper_table_reports_actual_se():
    """表格里的标准误说明必须跟着设定走，不能一律写「聚类」。"""
    from paper.pipeline import _se_label

    panel = ModelSpec(
        model="panel_fe", y="roa", x=["growth"], entity="firm_id", time="year",
        se="cluster", cluster="firm_id",
    )
    assert _se_label(panel) == "聚类（firm_id）"
    assert "HC1" in _se_label(ModelSpec(model="ols", y="roa", x=["growth"], se="robust"))
