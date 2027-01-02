"""评测运行器：批量跑案例 → 规则打分(+可选 LLM 评审) → 生成报告。"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
from datetime import date, datetime
from pathlib import Path
from typing import Any

from ..app import triage_session
from .judge import judge_report
from .schema import EvalCase, load_cases
from .scoring import aggregate, rule_score

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_CASES_DIR = _PROJECT_ROOT / "evals" / "cases"
_DEFAULT_REPORTS_DIR = _PROJECT_ROOT / "evals" / "reports"
_DATA_FRESH_DAYS = 6  # 日志保留 7 天，超龄案例提醒


def _check_freshness(case: EvalCase) -> None:
    if not case.created_at:
        return
    try:
        age = (date.today() - date.fromisoformat(case.created_at)).days
        if age > _DATA_FRESH_DAYS:
            logger.warning(
                "案例 %s 创建于 %d 天前，日志可能已过保留期，结果失效请更新案例", case.id, age
            )
    except ValueError:
        pass


async def run_eval(
    cases_dir: str | Path = _DEFAULT_CASES_DIR,
    repeat: int = 2,
    use_judge: bool = False,
    tag: str = "eval",
    case_filter: list[str] | None = None,
    reports_dir: str | Path = _DEFAULT_REPORTS_DIR,
) -> Path:
    cases = load_cases(cases_dir)
    if case_filter:
        cases = [c for c in cases if c.id in case_filter]
        if not cases:
            raise ValueError(f"--filter 未匹配任何案例: {case_filter}")

    results: list[dict[str, Any]] = []
    for case in cases:
        _check_freshness(case)
        for i in range(1, repeat + 1):
            print(f"[{case.id}] 第 {i}/{repeat} 次运行...", flush=True)
            async with triage_session(case.input) as (agent, recorder):
                try:
                    await agent.run(case.input)
                except Exception as e:  # noqa: BLE001 - 单案例失败不中断评测
                    logger.warning("案例 %s 运行异常: %s", case.id, e)
            record = recorder.last_record or {}
            score = rule_score(case, record)
            if use_judge and score["completed"]:
                score["judge"] = await judge_report(case, record.get("report", ""))
            results.append(
                {
                    "case_id": case.id,
                    "repeat": i,
                    "run_id": record.get("run_id"),
                    "saved_to": record.get("saved_to"),
                    "prompt_version": record.get("config", {}).get("prompt_version"),
                    "metrics": record.get("metrics", {}),
                    "score": score,
                }
            )
            m = record.get("metrics", {})
            print(
                f"  -> {'通过' if score['passed'] else '未通过'} | "
                f"事实命中 {score['fact_recall']:.0%} | 轮次 {m.get('llm_rounds')} | "
                f"成本 {m.get('estimated_cost_usd')}",
                flush=True,
            )

    report = {
        "tag": tag,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "repeat": repeat,
        "judge_enabled": use_judge,
        "summary": aggregate(results),
        "results": results,
    }
    reports_dir = Path(reports_dir)
    reports_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{datetime.now():%Y%m%dT%H%M%S}-{tag}"
    json_path = reports_dir / f"{stem}.json"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (reports_dir / f"{stem}.md").write_text(render_markdown(report), encoding="utf-8")
    print(f"\n评测报告: {json_path.with_suffix('.md')}")
    return json_path


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        f"# 评测报告: {report['tag']}",
        f"\n生成时间: {report['generated_at']} | repeat={report['repeat']} | "
        f"LLM评审: {'开' if report['judge_enabled'] else '关'}",
        "\n## 案例汇总（多次运行均值）\n",
        "| 案例 | 通过率 | 事实命中 | 根因分 | 证据分 | 建议分 | 轮次 | token | 成本$ | 耗时s |",
        "|------|--------|---------|--------|--------|--------|------|-------|-------|-------|",
    ]
    for s in report["summary"]:
        j = s.get("judge") or {}
        fmt = lambda v: "-" if v is None else v  # noqa: E731
        lines.append(
            f"| {s['case_id']} | {s['pass_rate']:.0%} | {fmt(s['fact_recall'])} | "
            f"{fmt(j.get('root_cause_correctness'))} | {fmt(j.get('evidence_quality'))} | "
            f"{fmt(j.get('actionability'))} | {fmt(s['llm_rounds'])} | "
            f"{fmt(s['prompt_tokens_total'])} | {fmt(s['estimated_cost_usd'])} | "
            f"{fmt(s['wall_seconds'])} |"
        )
    lines.append("\n## 逐次明细\n")
    for r in report["results"]:
        sc = r["score"]
        lines.append(
            f"### {r['case_id']} #{r['repeat']} — {'✅通过' if sc['passed'] else '❌未通过'}"
        )
        lines.append(
            f"- 事实命中: {sc['fact_recall']:.0%}，缺失: {sc['facts_missed'] or '无'}；"
            f"缺失工具: {sc['tools_missing'] or '无'}；预算内: {sc['within_budget']}"
        )
        lines.append(f"- 运行记录: `{r.get('saved_to')}`（prompt 版本 {r.get('prompt_version')}）")
        judge = sc.get("judge")
        if isinstance(judge, dict) and "reasoning" in judge:
            lines.append(
                f"- 评审: 根因{judge['root_cause_correctness']} "
                f"证据{judge['evidence_quality']} 建议{judge['actionability']} "
                f"— {judge['reasoning']}"
            )
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="运行诊断评测集")
    parser.add_argument("--cases", default=str(_DEFAULT_CASES_DIR), help="案例目录")
    parser.add_argument("--repeat", type=int, default=2, help="每案例运行次数（取均值）")
    parser.add_argument("--judge", action="store_true", help="启用 LLM 评审")
    parser.add_argument("--tag", default="eval", help="本批评测标签（如 baseline / prompt-v2）")
    parser.add_argument("--filter", nargs="*", help="只跑指定案例 id")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("LiteLLM").setLevel(logging.WARNING)
    _ = asyncio.run(
        run_eval(
            cases_dir=args.cases,
            repeat=args.repeat,
            use_judge=args.judge,
            tag=args.tag,
            case_filter=args.filter,
        )
    )
