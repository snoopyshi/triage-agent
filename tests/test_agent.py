"""M1 单元测试：不依赖真实 LLM，用 fake chat 验证循环逻辑。"""

from __future__ import annotations

import json
from typing import Any

import pytest
from litellm.types.utils import ChatCompletionMessageToolCall, Function, Message
from pydantic import BaseModel, Field

from triage_agent.agent import TriageAgent
from triage_agent.config import Settings
from triage_agent.llm import LLMResult
from triage_agent.tools.base import ToolRegistry, tool


class EchoArgs(BaseModel):
    text: str = Field(description="要回显的文本")


@pytest.fixture
def registry() -> ToolRegistry:
    reg = ToolRegistry()

    @tool(name="echo", description="回显文本", registry=reg)
    def echo(args: EchoArgs) -> str:
        return f"echo: {args.text}"

    return reg


def _tool_call(
    name: str, arguments: dict[str, Any], call_id: str = "call_1"
) -> ChatCompletionMessageToolCall:
    return ChatCompletionMessageToolCall(
        id=call_id,
        type="function",
        function=Function(name=name, arguments=json.dumps(arguments)),
    )


def _llm(message: Message) -> LLMResult:
    return LLMResult(message=message, prompt_tokens=100, completion_tokens=20, elapsed_ms=5)


def test_tool_schema_generation(registry: ToolRegistry):
    schemas = registry.schemas()
    assert len(schemas) == 1
    fn = schemas[0]["function"]
    assert fn["name"] == "echo"
    assert fn["parameters"]["properties"]["text"]["description"] == "要回显的文本"
    assert fn["parameters"]["required"] == ["text"]


async def test_tool_execute_invalid_args_returns_error(registry: ToolRegistry):
    result = await registry.get("echo").execute("{}")  # 缺少必填参数
    assert result.startswith("[工具执行错误]")


@pytest.mark.asyncio
async def test_agent_loop_tool_then_final(registry: ToolRegistry):
    calls: list[list[dict[str, Any]]] = []

    async def fake_chat(settings, messages, tools=None):
        calls.append(messages)
        if len(calls) == 1:
            return _llm(
                Message(
                    role="assistant",
                    content=None,
                    tool_calls=[_tool_call("echo", {"text": "hello"})],
                )
            )
        return _llm(Message(role="assistant", content="诊断结论：一切正常"))

    agent = TriageAgent(settings=Settings(), registry=registry, chat_fn=fake_chat)
    result = await agent.run("服务报错")

    assert result == "诊断结论：一切正常"
    assert len(calls) == 2
    # 第二轮消息中应包含工具执行结果
    tool_msgs = [m for m in calls[1] if m.get("role") == "tool"]
    assert len(tool_msgs) == 1
    assert tool_msgs[0]["content"] == "echo: hello"
    assert tool_msgs[0]["tool_call_id"] == "call_1"


@pytest.mark.asyncio
async def test_agent_unknown_tool(registry: ToolRegistry):
    calls = 0

    async def fake_chat(settings, messages, tools=None):
        nonlocal calls
        calls += 1
        if calls == 1:
            return _llm(
                Message(
                    role="assistant",
                    tool_calls=[_tool_call("not_exist", {})],
                )
            )
        return _llm(Message(role="assistant", content="已调整方案"))

    agent = TriageAgent(settings=Settings(), registry=registry, chat_fn=fake_chat)
    result = await agent.run("x")
    assert result == "已调整方案"


@pytest.mark.asyncio
async def test_agent_max_iterations(registry: ToolRegistry):
    async def fake_chat(settings, messages, tools=None):
        return _llm(
            Message(
                role="assistant",
                tool_calls=[_tool_call("echo", {"text": "loop"})],
            )
        )

    agent = TriageAgent(settings=Settings(max_iterations=3), registry=registry, chat_fn=fake_chat)
    result = await agent.run("x")
    assert "最大排查轮数" in result
