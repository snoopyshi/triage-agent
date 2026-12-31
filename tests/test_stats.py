"""运行数据采集测试：fake chat 驱动，验证指标计算与落盘。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from litellm.types.utils import ChatCompletionMessageToolCall, Function, Message
from pydantic import BaseModel, Field

from triage_agent.agent import TriageAgent
from triage_agent.config import Settings
from triage_agent.llm import LLMResult
from triage_agent.stats import RunRecorder
from triage_agent.tools.base import ToolRegistry, tool

REPORT = "## 故障摘要\nx\n## 排查过程\nx\n## 根因分析\nx\n## 修复建议\nx\n## 置信度\n高"


class EchoArgs(BaseModel):
    text: str = Field(description="文本")


@pytest.fixture
def registry() -> ToolRegistry:
    reg = ToolRegistry()

    @tool(name="echo", description="回显", registry=reg)
    def echo(args: EchoArgs) -> str:
        return f"echo: {args.text}"

    return reg


def _tc(name: str, arguments: str, call_id: str = "c1") -> ChatCompletionMessageToolCall:
    return ChatCompletionMessageToolCall(
        id=call_id, type="function", function=Function(name=name, arguments=arguments)
    )


def _llm(message: Message) -> LLMResult:
    return LLMResult(message=message, prompt_tokens=100, completion_tokens=20, elapsed_ms=5)


async def test_run_record_written_with_metrics(tmp_path: Path, registry: ToolRegistry):
    calls = 0

    async def fake_chat(settings, messages, tools=None):
        nonlocal calls
        calls += 1
        if calls == 1:
            return _llm(Message(role="assistant", tool_calls=[_tc("echo", '{"text": "hello"}')]))
        return _llm(Message(role="assistant", content=REPORT))

    recorder = RunRecorder("测试输入", Settings(), registry, runs_dir=tmp_path)
    agent = TriageAgent(
        settings=Settings(), registry=registry, chat_fn=fake_chat, recorder=recorder
    )
    await agent.run("测试输入")

    files = list(tmp_path.glob("*.json"))
    assert len(files) == 1
    data = json.loads(files[0].read_text(encoding="utf-8"))

    m = data["metrics"]
    assert m["llm_rounds"] == 2
    assert m["tool_calls"] == 1
    assert m["prompt_tokens_total"] == 200  # 逐轮累加
    assert m["completion_tokens_total"] == 40
    assert m["termination"] == "final_answer"
    assert m["report_sections"] == 5
    assert m["tool_errors"] == 0
    assert data["config"]["prompt_version"]
    assert data["input"] == "测试输入"
    # arguments 完整保留
    assert data["rounds"][0]["tool_calls"][0]["arguments"] == '{"text": "hello"}'
    assert "运行记录" in recorder.summary_line()


async def test_redundant_and_unknown_and_error_counters(tmp_path: Path, registry: ToolRegistry):
    calls = 0

    async def fake_chat(settings, messages, tools=None):
        nonlocal calls
        calls += 1
        if calls == 1:
            return _llm(
                Message(
                    role="assistant",
                    tool_calls=[
                        _tc("echo", '{"text": "a"}', "c1"),
                        _tc("echo", '{"text": "a"}', "c2"),  # 重复调用
                        _tc("ghost", "{}", "c3"),  # 未知工具
                        _tc("echo", "{}", "c4"),  # 参数错误
                    ],
                )
            )
        return _llm(Message(role="assistant", content="结论"))

    recorder = RunRecorder("x", Settings(), registry, runs_dir=tmp_path)
    agent = TriageAgent(
        settings=Settings(), registry=registry, chat_fn=fake_chat, recorder=recorder
    )
    await agent.run("x")

    m = recorder.last_record["metrics"]
    assert m["redundant_calls"] == 1
    assert m["unknown_tool_calls"] == 1
    assert m["tool_errors"] == 2  # 未知工具 + 参数错误
    assert m["parallel_rounds"] == 1


async def test_max_iterations_termination(tmp_path: Path, registry: ToolRegistry):
    async def fake_chat(settings, messages, tools=None):
        return _llm(Message(role="assistant", tool_calls=[_tc("echo", '{"text": "loop"}')]))

    recorder = RunRecorder("x", Settings(max_iterations=2), registry, runs_dir=tmp_path)
    agent = TriageAgent(
        settings=Settings(max_iterations=2), registry=registry, chat_fn=fake_chat, recorder=recorder
    )
    await agent.run("x")
    assert recorder.last_record["metrics"]["termination"] == "max_iterations"


async def test_error_termination_still_records(tmp_path: Path, registry: ToolRegistry):
    async def fake_chat(settings, messages, tools=None):
        raise RuntimeError("llm boom")

    recorder = RunRecorder("x", Settings(), registry, runs_dir=tmp_path)
    agent = TriageAgent(
        settings=Settings(), registry=registry, chat_fn=fake_chat, recorder=recorder
    )
    with pytest.raises(RuntimeError):
        await agent.run("x")
    assert recorder.last_record["metrics"]["termination"] == "error"
    assert list(tmp_path.glob("*.json"))  # 异常也落盘


async def test_prompt_version_changes_with_prompt(tmp_path: Path, registry: ToolRegistry):
    r1 = RunRecorder("x", Settings(), registry, runs_dir=tmp_path)
    reg2 = ToolRegistry()

    @tool(name="other", description="不同工具集", registry=reg2)
    def other(args: EchoArgs) -> str:
        return "x"

    r2 = RunRecorder("x", Settings(), reg2, runs_dir=tmp_path)
    assert r1._prompt_version != r2._prompt_version
