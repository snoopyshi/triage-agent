"""规则断言打分：客观、免费、每次必跑。语义质量由 judge.py 补充。"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from .schema import EvalCase

FACT_RECALL_PASS = 0.8  # 关键事实命中率及格线


def _tool_used(expected: str, record: dict[str, Any]) -> bool:
    """子串匹配工具名或调用参数（兼容 MCP 元工具包装：真实工具名在 arguments 里）。"""
    for r in record.get("rounds", []):
        for tc in r.get("tool_calls", []):
            if expected in tc.get("tool", "") or expected in tc.get("arguments", ""):
                return True
    return False


def rule_score(case: EvalCase, record: dict[str, Any]) -> dict[str, Any]:
    m = record["metrics"]
    report = record.get("report", "")
    facts = case.ground_truth.key_facts
    hits = [f for f in facts if f.lower() in report.lower()]
    recall = len(hits) / len(facts) if facts else 1.0
    tools_missing = [t for t in case.ground_truth.expected_tools if not _tool_used(t, record)]
    completed = m["termination"] == "final_answer"
    cost = m.get("estimated_cost_usd")
    within_budget = m["llm_rounds"] <= case.budget.max_rounds and (
        case.budget.max_cost_usd is None or cost is None or cost <= case.budget.max_cost_usd
    )
    return {
        "passed": completed and recall >= FACT_RECALL_PASS and not tools_missing,
        "completed": completed,
        "fact_recall": round(recall, 3),
        "facts_hit": hits,
        "facts_missed": [f for f in facts if f not in hits],
        "tools_missing": tools_missing,
        "within_budget": within_budget,
        "report_sections": m.get("report_sections", 0),
    }


def _mean(values: list[float]) -> float | None:
    vals = [v for v in values if v is not None]
    return round(sum(vals) / len(vals), 3) if vals else None


def aggregate(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按案例聚合多次运行：通过率 + 质量/效率/成本均值。"""
    by_case: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in results:
        by_case[r["case_id"]].append(r)

    summary = []
    for case_id, runs in by_case.items():
        scores = [r["score"] for r in runs]
        metrics = [r["metrics"] for r in runs]
        judges = [s["judge"] for s in scores if isinstance(s.get("judge"), dict)]
        judge_dims = ("root_cause_correctness", "evidence_quality", "actionability")
        summary.append(
            {
                "case_id": case_id,
                "runs": len(runs),
                "pass_rate": round(sum(1 for s in scores if s["passed"]) / len(runs), 3),
                "fact_recall": _mean([s["fact_recall"] for s in scores]),
                "judge": {d: _mean([j[d] for j in judges if d in j]) for d in judge_dims}
                if judges
                else None,
                "llm_rounds": _mean([m["llm_rounds"] for m in metrics]),
                "prompt_tokens_total": _mean([m["prompt_tokens_total"] for m in metrics]),
                "estimated_cost_usd": _mean([m.get("estimated_cost_usd") for m in metrics]),
                "wall_seconds": _mean([m["wall_seconds"] for m in metrics]),
            }
        )
    return summary
