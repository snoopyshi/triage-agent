"""核心 Agent Loop：LLM 决策 → 执行工具 → 结果回填 → 再决策。"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from litellm.types.utils import Message

from .config import Settings, load_settings
from .llm import chat
from .prompts import SYSTEM_PROMPT
from .tools.base import ToolRegistry, default_registry

logger = logging.getLogger(__name__)

ChatFn = Callable[..., Awaitable[Message]]


class TriageAgent:
    def __init__(
        self,
        settings: Settings | None = None,
        registry: ToolRegistry | None = None,
        chat_fn: ChatFn | None = None,
    ) -> None:
        self.settings = settings or load_settings()
        self.registry = registry if registry is not None else default_registry
        self._chat = chat_fn or chat

    async def run(self, user_input: str) -> str:
        """执行诊断循环，返回最终诊断文本。"""
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_input},
        ]
        tools = self.registry.schemas() or None

        for step in range(1, self.settings.max_iterations + 1):
            message = await self._chat(self.settings, messages, tools=tools)
            messages.append(message.model_dump(exclude_none=True))

            if not message.tool_calls:
                logger.info("第 %d 轮：LLM 给出最终结论", step)
                return message.content or "(模型未返回内容)"

            for tc in message.tool_calls:
                name = tc.function.name
                logger.info("第 %d 轮：调用工具 %s(%s)", step, name, tc.function.arguments)
                result = await self._execute_tool(name, tc.function.arguments)
                logger.debug("工具 %s 返回: %s", name, result)
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": result})

        logger.warning("达到最大迭代轮数 %d", self.settings.max_iterations)
        return (
            f"[诊断未完成] 已达到最大排查轮数（{self.settings.max_iterations}），"
            "未能得出最终结论。请补充故障信息或调大 TRIAGE_MAX_ITERATIONS。"
        )

    async def _execute_tool(self, name: str, arguments: str) -> str:
        tool = self.registry.get(name)
        if tool is None:
            available = [t["function"]["name"] for t in self.registry.schemas()]
            return f"[工具执行错误] 未知工具: {name}，可用工具: {available}"
        return await tool.execute(arguments)
