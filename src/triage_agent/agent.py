"""核心 Agent Loop：LLM 决策 → 执行工具 → 结果回填 → 再决策。"""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from .config import Settings, load_settings
from .llm import LLMResult, chat
from .prompts import SYSTEM_PROMPT
from .stats import ERROR_PREFIX, RunRecorder
from .tools.base import ToolRegistry, default_registry

logger = logging.getLogger(__name__)

ChatFn = Callable[..., Awaitable[LLMResult]]


class TriageAgent:
    def __init__(
        self,
        settings: Settings | None = None,
        registry: ToolRegistry | None = None,
        chat_fn: ChatFn | None = None,
        recorder: RunRecorder | None = None,
    ) -> None:
        self.settings = settings or load_settings()
        self.registry = registry if registry is not None else default_registry
        self._chat = chat_fn or chat
        self._recorder = recorder

    async def run(self, user_input: str) -> str:
        """执行诊断循环，返回最终诊断文本。"""
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_input},
        ]
        tools = self.registry.schemas() or None
        termination = "max_iterations"
        report = ""

        try:
            for step in range(1, self.settings.max_iterations + 1):
                llm = await self._chat(self.settings, messages, tools=tools)
                message = llm.message
                messages.append(message.model_dump(exclude_none=True))

                if not message.tool_calls:
                    logger.info("第 %d 轮：LLM 给出最终结论", step)
                    report = message.content or "(模型未返回内容)"
                    termination = "final_answer"
                    self._record(step, llm, [])
                    break

                tool_records = []
                for tc in message.tool_calls:
                    name = tc.function.name
                    logger.info("第 %d 轮：调用工具 %s(%s)", step, name, tc.function.arguments)
                    t0 = time.perf_counter()
                    result = await self._execute_tool(name, tc.function.arguments)
                    elapsed_ms = int((time.perf_counter() - t0) * 1000)
                    logger.debug("工具 %s 返回: %s", name, result)
                    messages.append({"role": "tool", "tool_call_id": tc.id, "content": result})
                    tool_record = {
                        "tool": name,
                        "arguments": tc.function.arguments,  # 完整保留
                        "ms": elapsed_ms,
                        "error": result.startswith(ERROR_PREFIX),
                        "unknown": self.registry.get(name) is None,
                        "result_chars": len(result),
                    }
                    if result.startswith(ERROR_PREFIX):
                        # 错误文本截断保存，排障时能看到服务端/异常原话
                        tool_record["error_message"] = result[:500]
                    tool_records.append(tool_record)
                self._record(step, llm, tool_records)
            else:
                logger.warning("达到最大迭代轮数 %d", self.settings.max_iterations)
                report = (
                    f"[诊断未完成] 已达到最大排查轮数（{self.settings.max_iterations}），"
                    "未能得出最终结论。请补充故障信息或调大 TRIAGE_MAX_ITERATIONS。"
                )
            return report
        except Exception:
            termination = "error"
            raise
        finally:
            if self._recorder is not None:
                self._recorder.finish(termination, report)

    def _record(self, step: int, llm: LLMResult, tool_calls: list[dict[str, Any]]) -> None:
        if self._recorder is not None:
            self._recorder.record_round(step, llm, tool_calls)

    async def _execute_tool(self, name: str, arguments: str) -> str:
        tool = self.registry.get(name)
        if tool is None:
            available = [t["function"]["name"] for t in self.registry.schemas()]
            return f"[工具执行错误] 未知工具: {name}，可用工具: {available}"
        return await tool.execute(arguments)
