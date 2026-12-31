"""MCP 支持：加载 mcp.json 配置，连接 server，把远端工具适配为本地 Tool。

- stdio：配置 command/args/env，Agent 拉起子进程，通过 stdin/stdout 通信
- Streamable HTTP：配置 url/headers，连接独立部署的 HTTP 服务
- 工具命名 mcp__{server}__{tool} 防冲突；allowed_tools 白名单过滤
- 单个 server 连接失败只记 warning 跳过，不影响诊断主流程
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import get_default_environment, stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client
from mcp.types import Tool as MCPTool
from pydantic import BaseModel, Field, model_validator

from .tools.base import Tool

logger = logging.getLogger(__name__)

_DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "mcp.json"
_CONNECT_TIMEOUT = 15.0
# 工具级超时须小于 HTTP read 超时（SDK 默认 300s，SSE 长流场景），否则底层先断
_CALL_TIMEOUT = 60.0
_ENV_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


# ---------------------------------------------------------------- 配置


class MCPServerConfig(BaseModel):
    """单个 MCP server 配置。command（stdio）与 url（http）二选一。"""

    command: str | None = None
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    url: str | None = None
    headers: dict[str, str] = Field(default_factory=dict)
    enabled: bool = True
    allowed_tools: list[str] | None = Field(
        default=None, description="工具白名单（原始工具名）；None 表示全部允许"
    )

    @model_validator(mode="after")
    def _check_transport(self) -> MCPServerConfig:
        if bool(self.command) == bool(self.url):
            raise ValueError("必须且只能配置 command(stdio) 或 url(streamable http) 之一")
        return self


class MCPConfig(BaseModel):
    mcpServers: dict[str, MCPServerConfig] = Field(default_factory=dict)


def _interpolate(value: Any) -> Any:
    """递归替换字符串中的 ${VAR} 为环境变量值（未定义则替换为空串）。"""
    if isinstance(value, str):
        return _ENV_RE.sub(lambda m: os.environ.get(m.group(1), ""), value)
    if isinstance(value, dict):
        return {k: _interpolate(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_interpolate(v) for v in value]
    return value


def load_mcp_config(path: str | Path | None = None) -> MCPConfig | None:
    """加载 MCP 配置。文件不存在返回 None（不启用 MCP，向后兼容）。"""
    load_dotenv()
    config_path = Path(path or os.getenv("TRIAGE_MCP_CONFIG") or _DEFAULT_CONFIG_PATH)
    if not config_path.exists():
        logger.debug("未找到 MCP 配置 %s，跳过 MCP", config_path)
        return None
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    return MCPConfig.model_validate(_interpolate(raw))


# ---------------------------------------------------------------- 连接管理


def _build_http_client(cfg: MCPServerConfig):
    """用 SDK 工厂创建客户端：自带推荐超时（connect/write/pool 30s，read 300s）。

    不要裸建 httpx AsyncClient——其默认 5s 读超时会提前掉断长耗时工具调用。
    """
    return create_mcp_http_client(headers=cfg.headers or None)


class MCPManager:
    """管理多个 MCP server 的连接生命周期，产出适配后的 Tool 列表。"""

    def __init__(self, config: MCPConfig) -> None:
        self.config = config
        self.server_status: dict[str, str] = {}  # connected / failed / disabled，供运行记录
        self._stack = AsyncExitStack()
        self._sessions: dict[str, ClientSession] = {}

    async def connect(self) -> list[Tool]:
        """连接所有启用的 server，返回可注册的工具。失败的 server 跳过。"""
        tools: list[Tool] = []
        for name, cfg in self.config.mcpServers.items():
            if not cfg.enabled:
                logger.info("MCP server %s 已禁用，跳过", name)
                self.server_status[name] = "disabled"
                continue
            try:
                tools.extend(await self._connect_server(name, cfg))
                self.server_status[name] = "connected"
            except Exception as e:  # noqa: BLE001 - 优雅降级，不影响主流程
                logger.warning("MCP server %s 连接失败，跳过: %s: %s", name, type(e).__name__, e)
                self.server_status[name] = "failed"
        return tools

    async def _connect_server(self, name: str, cfg: MCPServerConfig) -> list[Tool]:
        # 每个 server 独立 ExitStack：失败时单独清理，成功后并入总栈
        stack = AsyncExitStack()
        try:
            if cfg.command:
                params = StdioServerParameters(
                    command=cfg.command,
                    args=cfg.args,
                    env={**get_default_environment(), **cfg.env},
                )
                read, write = await stack.enter_async_context(stdio_client(params))
            else:
                assert cfg.url is not None
                # headers 经 httpx 客户端传入；用 SDK 工厂保证推荐超时不丢失
                http_client = await stack.enter_async_context(_build_http_client(cfg))
                read, write = await stack.enter_async_context(
                    streamable_http_client(cfg.url, http_client=http_client)
                )
            session = await stack.enter_async_context(ClientSession(read, write))
            await asyncio.wait_for(session.initialize(), _CONNECT_TIMEOUT)
            listed = await asyncio.wait_for(session.list_tools(), _CONNECT_TIMEOUT)
        except BaseException:
            await stack.aclose()
            raise

        await self._stack.enter_async_context(stack)
        self._sessions[name] = session

        tools = [
            self._adapt_tool(name, t)
            for t in listed.tools
            if cfg.allowed_tools is None or t.name in cfg.allowed_tools
        ]
        logger.info("MCP server %s 已连接，注册 %d 个工具", name, len(tools))
        return tools

    def _adapt_tool(self, server: str, remote: MCPTool) -> Tool:
        safe_server = re.sub(r"[^a-zA-Z0-9_-]", "-", server)
        full_name = f"mcp__{safe_server}__{remote.name}"[:64]  # OpenAI 函数名上限 64

        async def call(arguments: dict[str, Any]) -> str:
            return await self._call_tool(server, remote.name, arguments)

        return Tool(
            name=full_name,
            description=f"[MCP:{server}] {remote.description or ''}".strip(),
            parameters=remote.input_schema,
            func=call,
        )

    async def _call_tool(self, server: str, tool_name: str, arguments: dict[str, Any]) -> str:
        session = self._sessions[server]
        result = await asyncio.wait_for(session.call_tool(tool_name, arguments), _CALL_TIMEOUT)
        texts = [c.text for c in result.content if getattr(c, "type", None) == "text"]
        text = "\n".join(texts) if texts else "(MCP 未返回文本内容)"
        if result.is_error:
            return f"[工具执行错误] {text}"
        return text

    async def close(self) -> None:
        """关闭所有会话与子进程。清理失败只记 warning，不影响已完成的诊断结果。"""
        self._sessions.clear()
        try:
            await self._stack.aclose()
        except Exception as e:  # noqa: BLE001 - 含 ExceptionGroup；关门失败不应炸掉 CLI
            logger.warning("MCP 连接清理异常（已忽略）: %s: %s", type(e).__name__, e)

    async def __aenter__(self) -> MCPManager:
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.close()
