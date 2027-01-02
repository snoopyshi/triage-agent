"""对比两批评测报告：输出逐案例差异表（质量不降 + 效率提升 → 采纳）。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def _delta(new: float | None, old: float | None) -> str:
    if new is None or old is None:
        return "-"
    d = new - old
    return f"{d:+.3g}"


def compare(report_a: dict[str, Any], report_b: dict[str, Any]) -> str:
    """A=基线，B=新版本。"""
    sa = {s["case_id"]: s for s in report_a["summary"]}
    sb = {s["case_id"]: s for s in report_b["summary"]}
    lines = [
        f"# 评测对比: {report_a['tag']} → {report_b['tag']}",
        "\n| 案例 | 通过率 | 事实命中 | 轮次Δ | tokenΔ | 成本Δ | 耗时Δ |",
        "|------|--------|---------|-------|--------|-------|-------|",
    ]
    for case_id in sorted(sa.keys() | sb.keys()):
        a, b = sa.get(case_id), sb.get(case_id)
        if a is None or b is None:
            lines.append(f"| {case_id} | 仅存在于一侧，无法对比 | | | | | |")
            continue
        lines.append(
            f"| {case_id} | {a['pass_rate']:.0%}→{b['pass_rate']:.0%} | "
            f"{a['fact_recall']}→{b['fact_recall']} | "
            f"{_delta(b['llm_rounds'], a['llm_rounds'])} | "
            f"{_delta(b['prompt_tokens_total'], a['prompt_tokens_total'])} | "
            f"{_delta(b['estimated_cost_usd'], a['estimated_cost_usd'])} | "
            f"{_delta(b['wall_seconds'], a['wall_seconds'])} |"
        )
    lines.append("\n判读：事实命中/通过率不降为前提，轮次/token/成本/耗时下降为收益。")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="对比两批评测报告（A=基线 B=新版本）")
    parser.add_argument("report_a", help="基线报告 JSON")
    parser.add_argument("report_b", help="新版本报告 JSON")
    args = parser.parse_args()
    a = json.loads(Path(args.report_a).read_text(encoding="utf-8"))
    b = json.loads(Path(args.report_b).read_text(encoding="utf-8"))
    print(compare(a, b))
