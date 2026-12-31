"""MCP 支持测试：stdio 用真实子进程（FastMCP），配置解析用临时文件。"""

from __future__ import annotations

import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from pydantic import ValidationError

from triage_agent.mcp_client import (
    _CALL_TIMEOUT,
    MCPConfig,
    MCPManager,
    MCPServerConfig,
    _build_http_client,
    load_mcp_config,
)

# 测试用 MCP server：两个工具，add 用于调用验证，secret 用于白名单过滤验证
SERVER_SCRIPT = """
from mcp.server.mcpserver import MCPServer

mcp = MCPServer("test-server")

@mcp.tool()
def add(a: int, b: int) -> int:
    \"\"\"两数相加\"\"\"
    return a + b

@mcp.tool()
def secret() -> str:
    \"\"\"应被白名单过滤\"\"\"
    return "secret"

mcp.run()
"""


@pytest.fixture
def server_script(tmp_path: Path) -> Path:
    script = tmp_path / "test_server.py"
    script.write_text(SERVER_SCRIPT, encoding="utf-8")
    return script


def _stdio_cfg(script: Path, **kwargs) -> MCPServerConfig:
    return MCPServerConfig(command=sys.executable, args=[str(script)], **kwargs)


# ---------------------------------------------------------------- 配置


def test_config_requires_exactly_one_transport():
    with pytest.raises(ValidationError):
        MCPServerConfig()  # 都没有
    with pytest.raises(ValidationError):
        MCPServerConfig(command="x", url="https://y")  # 都有


def test_load_config_missing_file_returns_none(tmp_path: Path):
    assert load_mcp_config(tmp_path / "not-exist.json") is None


def test_load_config_env_interpolation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("TEST_MCP_TOKEN", "tok-123")
    path = tmp_path / "mcp.json"
    path.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "kb": {
                        "url": "https://kb.example.com/mcp",
                        "headers": {"Authorization": "Bearer ${TEST_MCP_TOKEN}"},
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    config = load_mcp_config(path)
    assert config is not None
    assert config.mcpServers["kb"].headers["Authorization"] == "Bearer tok-123"


# ---------------------------------------------------------------- 连接与调用


async def test_connect_and_call(server_script: Path):
    manager = MCPManager(MCPConfig(mcpServers={"calc": _stdio_cfg(server_script)}))
    try:
        tools = await manager.connect()
        names = [t.name for t in tools]
        assert "mcp__calc__add" in names
        assert "mcp__calc__secret" in names

        add = next(t for t in tools if t.name == "mcp__calc__add")
        assert add.parameters["properties"]["a"]["type"] == "integer"
        assert "[MCP:calc]" in add.description

        result = await add.execute({"a": 1, "b": 2})
        assert "3" in result
    finally:
        await manager.close()


async def test_allowed_tools_filter(server_script: Path):
    cfg = _stdio_cfg(server_script, allowed_tools=["add"])
    manager = MCPManager(MCPConfig(mcpServers={"calc": cfg}))
    try:
        tools = await manager.connect()
        assert [t.name for t in tools] == ["mcp__calc__add"]
    finally:
        await manager.close()


async def test_disabled_server_skipped(server_script: Path):
    cfg = _stdio_cfg(server_script, enabled=False)
    manager = MCPManager(MCPConfig(mcpServers={"calc": cfg}))
    try:
        assert await manager.connect() == []
    finally:
        await manager.close()


async def test_bad_server_degrades_gracefully(server_script: Path):
    config = MCPConfig(
        mcpServers={
            "broken": MCPServerConfig(command="definitely-not-exist-cmd-xyz"),
            "calc": _stdio_cfg(server_script),
        }
    )
    manager = MCPManager(config)
    try:
        tools = await manager.connect()
        # broken 失败被跳过，calc 正常注册
        assert [t.name for t in tools] == ["mcp__calc__add", "mcp__calc__secret"]
    finally:
        await manager.close()


async def test_call_error_returns_error_text(server_script: Path):
    manager = MCPManager(MCPConfig(mcpServers={"calc": _stdio_cfg(server_script)}))
    try:
        tools = await manager.connect()
        add = next(t for t in tools if t.name == "mcp__calc__add")
        result = await add.execute({"a": "not-a-number", "b": 2})
        assert result.startswith("[工具执行错误]")
    finally:
        await manager.close()


# ---------------------------------------------------------------- 回归：超时与清理


async def test_http_client_uses_mcp_recommended_timeouts():
    """回归：裸建 httpx 客户端默认 5s 读超时，会提前掉断长耗时工具调用。"""
    cfg = MCPServerConfig(url="https://x.example.com/mcp", headers={"Authorization": "Bearer t"})
    async with _build_http_client(cfg) as client:
        assert client.timeout.read >= _CALL_TIMEOUT  # read 超时必须大于工具级超时
        assert client.timeout.connect >= 10
        assert client.headers["Authorization"] == "Bearer t"


async def test_close_swallows_cleanup_errors():
    """回归：清理阶段异常（如 task group 积压的 ReadTimeout）不应炸掉 CLI。"""
    manager = MCPManager(MCPConfig())

    @asynccontextmanager
    async def failing_resource():
        yield
        raise RuntimeError("cleanup boom")

    await manager._stack.enter_async_context(failing_resource())
    await manager.close()  # 不应抛出
