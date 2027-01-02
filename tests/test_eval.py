"""评测框架测试：案例加载、规则打分、裁判输出解析、聚合与对比。"""

from __future__ import annotations

from pathlib import Path

import pytest

from triage_agent.eval.compare import compare
from triage_agent.eval.judge import parse_judge_response
from triage_agent.eval.schema import EvalCase, load_cases
from triage_agent.eval.scoring import aggregate, rule_score

CASE_YAML = """
id: test-case
input: "排查 x"
ground_truth:
  root_cause: "标准根因"
  key_facts: ["trace-abc", "pod-xyz"]
  expected_tools: ["signoz"]
budget:
  max_rounds: 10
  max_cost_usd: 0.5
"""


@pytest.fixture
def case() -> EvalCase:
    return EvalCase.model_validate(
        {
            "id": "test-case",
            "input": "排查 x",
            "ground_truth": {
                "root_cause": "标准根因",
                "key_facts": ["trace-abc", "pod-xyz"],
                "expected_tools": ["signoz"],
            },
            "budget": {"max_rounds": 10, "max_cost_usd": 0.5},
        }
    )


def _record(report: str, *, termination="final_answer", rounds=3, cost=0.2, tool_args="") -> dict:
    return {
        "report": report,
        "metrics": {
            "termination": termination,
            "llm_rounds": rounds,
            "estimated_cost_usd": cost,
            "prompt_tokens_total": 1000,
            "wall_seconds": 30,
            "report_sections": 5,
        },
        "rounds": [{"tool_calls": [{"tool": "mcp__s__call", "arguments": tool_args}]}],
    }


def test_load_cases(tmp_path: Path):
    (tmp_path / "a.yaml").write_text(CASE_YAML, encoding="utf-8")
    cases = load_cases(tmp_path)
    assert len(cases) == 1
    assert cases[0].id == "test-case"
    assert cases[0].budget.max_rounds == 10


def test_load_cases_empty_dir(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        load_cases(tmp_path)


def test_rule_score_pass(case: EvalCase):
    record = _record("报告提到 trace-abc 和 pod-xyz", tool_args='{"tool": "signoz_search_logs"}')
    score = rule_score(case, record)
    assert score["passed"]
    assert score["fact_recall"] == 1.0
    assert score["tools_missing"] == []


def test_rule_score_missed_fact_and_tool(case: EvalCase):
    record = _record("报告只提到 trace-abc")  # 缺 pod-xyz，且没调 signoz
    score = rule_score(case, record)
    assert not score["passed"]
    assert score["fact_recall"] == 0.5
    assert score["facts_missed"] == ["pod-xyz"]
    assert score["tools_missing"] == ["signoz"]


def test_rule_score_not_completed(case: EvalCase):
    record = _record("trace-abc pod-xyz", termination="max_iterations")
    assert not rule_score(case, record)["passed"]


def test_rule_score_over_budget(case: EvalCase):
    record = _record("trace-abc pod-xyz", rounds=20, tool_args="signoz")
    score = rule_score(case, record)
    assert not score["within_budget"]


def test_parse_judge_response():
    ok = (
        '{"root_cause_correctness": 2, "evidence_quality": 1, "actionability": 0, "reasoning": "x"}'
    )
    parsed = parse_judge_response(ok)
    assert parsed["root_cause_correctness"] == 2
    # 带代码围栏也能解析
    assert parse_judge_response(f"```json\n{ok}\n```") is not None
    # 非法：分数越界 / 非 JSON
    assert parse_judge_response('{"root_cause_correctness": 5}') is None
    assert parse_judge_response("不是JSON") is None


def test_aggregate_and_compare(case: EvalCase):
    results = []
    for i in (1, 2):
        record = _record("trace-abc pod-xyz", rounds=3 + i, tool_args="signoz")
        results.append(
            {
                "case_id": case.id,
                "repeat": i,
                "metrics": record["metrics"],
                "score": rule_score(case, record),
            }
        )
    summary = aggregate(results)
    assert summary[0]["pass_rate"] == 1.0
    assert summary[0]["llm_rounds"] == 4.5  # (4+5)/2

    report_a = {"tag": "baseline", "summary": summary}
    better = [dict(s, llm_rounds=2.0, prompt_tokens_total=500) for s in summary]
    report_b = {"tag": "v2", "summary": better}
    md = compare(report_a, report_b)
    assert "baseline → v2" in md
    assert "-2.5" in md  # 轮次下降
