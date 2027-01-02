"""会话级注册器回归测试：同进程连续多次 triage_session，MCP 工具必须始终可用。

背景：全局注册器曾残留绑定已关闭 manager 的僵尸工具，导致第二次运行起
所有 MCP 调用 KeyError（2026-12-31 baseline 评测全灭的根因）。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from triage_agent.app import triage_session

SERVER_SCRIPT = """
from mcp.server.mcpserver import MCPServer

mcp = MCPServer("regression")

@mcp.tool()
def ping() -> str:
    \"\"\"连通性测试\"\"\"
    return "pong"

mcp.run()
"""


@pytest.fixture
def mcp_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    script = tmp_path / "server.py"
    script.write_text(SERVER_SCRIPT, encoding="utf-8")
    config = tmp_path / "mcp.json"
    config.write_text(
        json.dumps({"mcpServers": {"reg": {"command": sys.executable, "args": [str(script)]}}}),
        encoding="utf-8",
    )
    monkeypatch.setenv("TRIAGE_MCP_CONFIG", str(config))
    return config


async def test_consecutive_sessions_tools_stay_alive(mcp_config: Path):
    tool_name = "mcp__reg__ping"

    async with triage_session("第一次") as (agent1, _):
        assert agent1.registry.get(tool_name) is not None
        assert await agent1.registry.get(tool_name).execute({}) == "pong"

    # 第二次会话：旧 manager 已关闭，工具必须绑定新 manager 而非僵尸闭包
    async with triage_session("第二次") as (agent2, _):
        tool = agent2.registry.get(tool_name)
        assert tool is not None
        result = await tool.execute({})
        assert result == "pong", f"第二次会话工具失效（僵尸闭包回归）: {result}"

    # 第三次再验证一遍
    async with triage_session("第三次") as (agent3, _):
        assert await agent3.registry.get(tool_name).execute({}) == "pong"


async def test_session_registries_are_isolated(mcp_config: Path):
    async with triage_session("a") as (agent1, _):
        async with triage_session("b") as (agent2, _):
            assert agent1.registry is not agent2.registry
            # 嵌套会话各自持有独立工具实例，互不影响
            assert await agent1.registry.get("mcp__reg__ping").execute({}) == "pong"
            assert await agent2.registry.get("mcp__reg__ping").execute({}) == "pong"


async def test_error_message_recorded(tmp_path: Path, mcp_config: Path):
    """工具失败时 error_message 必须落盘（排障不再只有 result_chars）。"""

    async with triage_session("x") as (agent, recorder):
        result = await agent._execute_tool("not_exist_tool", "{}")
        assert result.startswith("[工具执行错误]")
        # 直接构造一轮记录验证字段
        from litellm.types.utils import Message

        from triage_agent.llm import LLMResult

        recorder.record_round(
            1,
            LLMResult(message=Message(role="assistant", content="")),
            [
                {
                    "tool": "not_exist_tool",
                    "arguments": "{}",
                    "ms": 0,
                    "error": True,
                    "unknown": True,
                    "result_chars": len(result),
                    "error_message": result[:500],
                }
            ],
        )
        record = recorder.finish("final_answer", "")
        tc = record["rounds"][0]["tool_calls"][0]
        assert "未知工具" in tc["error_message"]
