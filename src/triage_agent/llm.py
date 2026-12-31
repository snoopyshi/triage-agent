"""litellm 封装：统一的异步 LLM 调用入口，附带用量/耗时/成本采集。"""

from __future__ import annotations

import time
from dataclasses import dataclass

import litellm
from litellm.types.utils import Message

from .config import Settings

# 不同厂商支持的参数不同，丢弃不支持的参数而不是报错
litellm.drop_params = True


@dataclass
class LLMResult:
    """一次 LLM 调用的结果 + 计量数据。"""

    message: Message
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float | None = None  # 自定义模型可能无法估价，记 None
    elapsed_ms: int = 0


async def chat(
    settings: Settings,
    messages: list[dict],
    tools: list[dict] | None = None,
) -> LLMResult:
    """调用 LLM，返回 assistant message（可能包含 tool_calls）及计量数据。"""
    t0 = time.perf_counter()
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
    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    usage = getattr(response, "usage", None)
    cost = None
    try:
        cost = litellm.completion_cost(completion_response=response)
    except Exception:  # noqa: BLE001 - 未知模型无法估价，不影响主流程
        pass

    return LLMResult(
        message=response.choices[0].message,
        prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
        completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
        cost_usd=cost,
        elapsed_ms=elapsed_ms,
    )
