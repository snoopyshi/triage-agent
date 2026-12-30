"""litellm 封装：统一的异步 LLM 调用入口。"""

from __future__ import annotations

from typing import Any

import litellm
from litellm.types.utils import Message

from .config import Settings

# 不同厂商支持的参数不同，丢弃不支持的参数而不是报错
litellm.drop_params = True


async def chat(
    settings: Settings,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
) -> Message:
    """调用 LLM，返回 assistant message（可能包含 tool_calls）。"""
    response = await litellm.acompletion(
        model=settings.model,
        messages=messages,
        tools=tools or None,
        temperature=settings.temperature,
        api_key=settings.api_key,
        api_base=settings.api_base,
        timeout=settings.request_timeout,
        num_retries=2,
    )
    return response.choices[0].message
