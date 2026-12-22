import json
from pathlib import Path

from benchmark.scorer import score_answer
from eval.baselines import code_interpreter_answer, direct_answer
from harness.agent import Agent
from harness.llm import LLMResponse, ProviderConfig, ToolCall, Usage
from harness.tools import Toolbox

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "benchmark" / "data"
QUESTIONS = ROOT / "benchmark" / "questions.jsonl"


def load_questions():
    return [json.loads(line) for line in QUESTIONS.read_text(encoding="utf-8").splitlines() if line.strip()]


class ScriptedClient:
    """按脚本返回响应的假客户端，用来测 Agent 循环而不消耗 API。"""

    def __init__(self, responses):
        self.responses = list(responses)
        self.config = ProviderConfig(name="mock", base_url="", api_key="", model="mock")

    def chat(self, messages, **kwargs):
        if not self.responses:
            raise AssertionError("脚本已用完")
        return self.responses.pop(0)


def _usage() -> Usage:
    return Usage(prompt_tokens=10, completion_tokens=5, total_tokens=15)


def test_benchmark_has_100_questions_and_data():
    questions = load_questions()
    assert len(questions) == 100
    assert len({q["id"] for q in questions}) == 100
    for q in questions:
        assert (DATA / q["data"]).exists(), q["data"]
        assert q["rubric"]["criteria"], q["id"]


def test_question_tools_within_harness_capabilities():
    """每道标注 tools 的题，其所需工具必须都在 harness 工具箱里——保证可解。"""
    from harness.tools import Toolbox

    available = {spec["function"]["name"] for spec in Toolbox(DATA / "panel.csv").tool_specs()}
    for q in load_questions():
        for tool in q.get("tools") or []:
            assert tool in available, (q["id"], tool)


def test_gold_answers_score_full_marks():
    for q in load_questions():
        values = {}
        text = []
        for criterion in q["rubric"]["criteria"]:
            if criterion["type"] in {"numeric", "choice"}:
                values[criterion["id"]] = criterion["value"]
            else:
                options = criterion.get("any") or []
                for group in criterion.get("all") or []:
                    options = [*options, *(group if isinstance(group, list) else [group])]
                text.extend(options)
        answer = {
            "answer": " ".join(text),
            "values": values,
            "method": " ".join(text),
            "diagnostics": text,
            "interpretation": " ".join(text),
        }
        scored = score_answer(q, answer)
        assert scored["score"] >= 99.5, (q["id"], scored)


def test_toolbox_runs_core_tools():
    toolbox = Toolbox(DATA / "panel.csv", data_dir=DATA)
    profile = toolbox.call("profile_data", {})
    assert profile["ok"] and profile["shape"] == [4000, 20]

    estimate = toolbox.call(
        "estimate",
        {
            "y": "investment",
            "x": ["cf", "q"],
            "model": "panel_fe",
            "entity": "firm_id",
            "time": "year",
            "se": "cluster",
            "cluster": "firm_id",
        },
    )
    assert estimate["ok"]
    assert any(p["name"] == "cf" for p in estimate["result"]["params"])

    did = toolbox.call(
        "did",
        {
            "y": "investment",
            "treat": "treat",
            "post": "post",
            "model": "panel_fe",
            "entity": "firm_id",
            "time": "year",
            "time_effects": True,
            "se": "cluster",
            "cluster": "firm_id",
        },
    )
    assert did["ok"]
    assert toolbox.call("count_between", {"column": "leverage", "low": 0.3, "high": 0.5})["ok"]
    assert toolbox.call("complete_rows", {"columns": ["leverage", "q"]})["rows"] > 0
    assert toolbox.call("duplicate_rows", {"columns": ["firm_id", "year"]})["duplicates"] == 0


def test_agent_tool_protocol():
    question = next(q for q in load_questions() if q["id"] == "q01")
    gold = {c["id"]: c["value"] for c in question["rubric"]["criteria"] if c["type"] == "numeric"}
    client = ScriptedClient(
        [
            LLMResponse(
                tool_calls=[ToolCall(id="1", name="profile_data", arguments={})],
                usage=_usage(),
            ),
            LLMResponse(
                tool_calls=[
                    ToolCall(
                        id="2",
                        name="estimate",
                        arguments={"y": "y", "x": ["x1", "x3"], "model": "ols", "se": "robust"},
                    )
                ],
                usage=_usage(),
            ),
            LLMResponse(
                tool_calls=[
                    ToolCall(
                        id="3",
                        name="submit_answer",
                        arguments={
                            "answer": "x1 系数见 values",
                            "values": {"x1_coef": gold["x1_coef"], "x1_se": gold["x1_se"]},
                            "method": "OLS + HC1",
                            "diagnostics": ["遗漏 x2 会导致偏误"],
                            "interpretation": "不能直接解释为边际效应",
                        },
                    )
                ],
                usage=_usage(),
            ),
        ]
    )
    agent = Agent(client, Toolbox(DATA / "cross_section.csv", data_dir=DATA), max_steps=4)
    result = agent.run(question)
    assert result.error is None
    assert result.answer["values"]["x1_coef"] == gold["x1_coef"]
    assert result.usage["total_tokens"] == 45
    assert result.steps == 3


def test_agent_json_protocol():
    question = next(q for q in load_questions() if q["id"] == "q03")
    gold = {c["id"]: c["value"] for c in question["rubric"]["criteria"] if c["type"] == "numeric"}
    client = ScriptedClient(
        [
            LLMResponse(content='{"action":"profile_data","action_input":{}}', usage=_usage()),
            LLMResponse(
                content=json.dumps(
                    {
                        "action": "estimate",
                        "action_input": {
                            "y": "log_y",
                            "x": ["log_size", "x1", "x2"],
                            "model": "ols",
                            "se": "robust",
                        },
                    },
                    ensure_ascii=False,
                ),
                usage=_usage(),
            ),
            LLMResponse(
                content=json.dumps(
                    {
                        "action": "submit_answer",
                        "action_input": {
                            "answer": "log_size 系数约为 0.1",
                            "values": {"log_size_coef": gold["log_size_coef"]},
                            "method": "双对数 OLS + HC1",
                            "diagnostics": ["异方差"],
                            "interpretation": "弹性约 0.1",
                        },
                    },
                    ensure_ascii=False,
                ),
                usage=_usage(),
            ),
        ]
    )
    agent = Agent(
        client,
        Toolbox(DATA / "cross_section.csv", data_dir=DATA),
        max_steps=4,
        protocol="json",
    )
    result = agent.run(question)
    assert result.error is None
    assert result.answer["values"]["log_size_coef"] == gold["log_size_coef"]


def test_direct_baseline_parses_json():
    question = next(q for q in load_questions() if q["id"] == "q01")
    gold = {c["id"]: c["value"] for c in question["rubric"]["criteria"] if c["type"] == "numeric"}
    client = ScriptedClient(
        [
            LLMResponse(
                content=json.dumps(
                    {
                        "answer": "x1 系数",
                        "values": gold,
                        "method": "OLS",
                        "diagnostics": ["遗漏 x2"],
                        "interpretation": "有偏",
                    },
                    ensure_ascii=False,
                ),
                usage=_usage(),
            )
        ]
    )
    result = direct_answer(question, client, DATA)
    assert result["error"] is None
    assert result["answer"]["values"]["x1_coef"] == gold["x1_coef"]


def test_code_baseline_runs_sandbox():
    question = next(q for q in load_questions() if q["id"] == "q01")
    gold = {c["id"]: c["value"] for c in question["rubric"]["criteria"] if c["type"] == "numeric"}
    code = """import pandas as pd, statsmodels.api as sm
df = pd.read_csv('data.csv')
X = sm.add_constant(df[['x1', 'x3']])
fit = sm.OLS(df['y'], X).fit(cov_type='HC1')
print({'x1_coef': fit.params['x1'], 'x1_se': fit.bse['x1']})
"""
    client = ScriptedClient(
        [
            LLMResponse(content=json.dumps({"action": "run", "code": code}), usage=_usage()),
            LLMResponse(
                content=json.dumps(
                    {
                        "action": "final",
                        "answer": "x1 系数",
                        "values": gold,
                        "method": "OLS + HC1",
                        "diagnostics": ["遗漏 x2"],
                        "interpretation": "有偏",
                    },
                    ensure_ascii=False,
                ),
                usage=_usage(),
            ),
        ]
    )
    result = code_interpreter_answer(question, client, DATA, max_steps=2)
    assert result["error"] is None
    assert result["trace"][0]["ok"] is True

