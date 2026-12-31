"""运行数据采集：指标 + 明细落盘 runs/，为基线积累与 prompt A/B 对比提供数据。

- 每次运行一个 JSON 文件（runs/ 已 gitignore，含业务敏感数据仅本地保存）
- prompt_version = system prompt + 工具 schema 的哈希，作为版本归因依据
- 采集失败不阻塞诊断主流程
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
import uuid
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import Settings
from .llm import LLMResult
from .prompts import SYSTEM_PROMPT
from .tools.base import ToolRegistry

logger = logging.getLogger(__name__)

_DEFAULT_RUNS_DIR = Path(__file__).resolve().parents[2] / "runs"
_REPORT_SECTIONS = ("故障摘要", "排查过程", "根因分析", "修复建议", "置信度")
ERROR_PREFIX = "[工具执行错误]"


class RunRecorder:
    """收集一次运行的配置、逐轮明细与汇总指标，结束时落盘。"""

    def __init__(
        self,
        input_text: str,
        settings: Settings,
        registry: ToolRegistry,
        mcp_servers: dict[str, str] | None = None,
        runs_dir: str | Path | None = None,
    ) -> None:
        self.run_id = uuid.uuid4().hex[:12]
        self.started_at = datetime.now().isoformat(timespec="seconds")
        self.last_record: dict[str, Any] | None = None

        self._input = input_text
        self._settings = settings
        self._mcp_servers = mcp_servers or {}
        self._runs_dir = Path(runs_dir or os.getenv("TRIAGE_RUNS_DIR") or _DEFAULT_RUNS_DIR)
        self._t0 = time.perf_counter()
        self._rounds: list[dict[str, Any]] = []
        self._seen_calls: set[tuple[str, str]] = set()
        self._redundant = 0
        self._unknown = 0
        self._tool_errors = 0

        schemas = registry.schemas()
        self._tool_names = [t["function"]["name"] for t in schemas]
        fingerprint = SYSTEM_PROMPT + json.dumps(schemas, sort_keys=True, ensure_ascii=False)
        self._prompt_version = hashlib.sha256(fingerprint.encode("utf-8")).hexdigest()[:8]

    def record_round(self, round_no: int, llm: LLMResult, tool_calls: list[dict[str, Any]]) -> None:
        """记录一轮：LLM 计量 + 该轮全部工具调用明细（arguments 完整保留）。"""
        for tc in tool_calls:
            key = (tc["tool"], tc["arguments"])
            if key in self._seen_calls:
                self._redundant += 1
            self._seen_calls.add(key)
            if tc.get("unknown"):
                self._unknown += 1
            if tc.get("error"):
                self._tool_errors += 1
        self._rounds.append(
            {
                "round": round_no,
                "llm_ms": llm.elapsed_ms,
                "prompt_tokens": llm.prompt_tokens,
                "completion_tokens": llm.completion_tokens,
                "cost_usd": llm.cost_usd,
                "tool_calls": tool_calls,
            }
        )

    def finish(self, termination: str, report: str) -> dict[str, Any]:
        """计算汇总指标并落盘。termination: final_answer / max_iterations / error。"""
        all_calls = [tc for r in self._rounds for tc in r["tool_calls"]]
        costs = [r["cost_usd"] for r in self._rounds if r["cost_usd"] is not None]
        metrics = {
            "wall_seconds": round(time.perf_counter() - self._t0, 1),
            "llm_rounds": len(self._rounds),
            "llm_seconds": round(sum(r["llm_ms"] for r in self._rounds) / 1000, 1),
            "tool_seconds": round(sum(tc["ms"] for tc in all_calls) / 1000, 1),
            "tool_calls": len(all_calls),
            "tool_calls_by_name": dict(Counter(tc["tool"] for tc in all_calls)),
            "parallel_rounds": sum(1 for r in self._rounds if len(r["tool_calls"]) > 1),
            "prompt_tokens_total": sum(r["prompt_tokens"] for r in self._rounds),
            "completion_tokens_total": sum(r["completion_tokens"] for r in self._rounds),
            "estimated_cost_usd": round(sum(costs), 4) if costs else None,
            "termination": termination,
            "tool_errors": self._tool_errors,
            "unknown_tool_calls": self._unknown,
            "redundant_calls": self._redundant,
            "report_chars": len(report),
            "report_sections": sum(1 for s in _REPORT_SECTIONS if s in report),
        }
        record = {
            "run_id": self.run_id,
            "started_at": self.started_at,
            "input": self._input,
            "config": {
                "model": self._settings.model,
                "temperature": self._settings.temperature,
                "max_iterations": self._settings.max_iterations,
                "prompt_version": self._prompt_version,
            },
            "tools_registered": self._tool_names,
            "mcp_servers": self._mcp_servers,
            "metrics": metrics,
            "rounds": self._rounds,
            "report": report,
        }
        try:
            self._runs_dir.mkdir(parents=True, exist_ok=True)
            path = self._runs_dir / f"{datetime.now():%Y%m%dT%H%M%S}-{self.run_id}.json"
            path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            record["saved_to"] = str(path)
        except Exception as e:  # noqa: BLE001 - 采集失败不阻塞诊断
            logger.warning("运行记录落盘失败（已忽略）: %s", e)
        self.last_record = record
        return record

    def summary_line(self) -> str:
        """CLI 结束时打印的一行摘要。"""
        if self.last_record is None:
            return ""
        m = self.last_record["metrics"]
        cost = m["estimated_cost_usd"]
        cost_str = f"${cost:.4f}" if cost is not None else "n/a"
        tokens = m["prompt_tokens_total"] + m["completion_tokens_total"]
        return (
            f"运行记录: 轮次 {m['llm_rounds']} | 工具 {m['tool_calls']}(错{m['tool_errors']}) | "
            f"token {tokens} | 耗时 {m['wall_seconds'] / 60:.1f}min | 成本 {cost_str} | "
            f"版本 {self.last_record['config']['prompt_version']} | "
            f"文件 {self.last_record.get('saved_to', '落盘失败')}"
        )
