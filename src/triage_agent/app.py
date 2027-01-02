"""运行装配：MCP 连接 + 工具注册 + 数据采集。CLI 与评测运行器共用。"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from .agent import TriageAgent
from .config import load_settings
from .mcp_client import MCPManager, load_mcp_config
from .stats import RunRecorder
from .tools.base import ToolRegistry, default_registry

logger = logging.getLogger(__name__)


@asynccontextmanager
async def triage_session(description: str) -> AsyncIterator[tuple[TriageAgent, RunRecorder]]:
    """装配一次运行：连接 MCP → 注册工具 → 产出 (agent, recorder)，退出时清理连接。

    使用会话级注册器：MCP 工具闭包绑定本次 manager，避免同进程多次运行时
    全局注册器残留已关闭 manager 的僵尸工具（KeyError 故障）。
    """
    from . import tools  # noqa: F401  确保本地工具完成注册

    settings = load_settings()
    registry = ToolRegistry()
    for t in default_registry.tools():  # 本地工具（@tool 注册在全局）
        registry.register(t)

    manager: MCPManager | None = None
    mcp_config = load_mcp_config()
    if mcp_config and mcp_config.mcpServers:
        manager = MCPManager(mcp_config)
        for tool in await manager.connect():
            try:
                registry.register(tool)
            except ValueError as e:
                logger.warning("MCP 工具注册跳过: %s", e)

    recorder = RunRecorder(
        description,
        settings,
        registry,
        mcp_servers=manager.server_status if manager else {},
    )
    try:
        yield TriageAgent(settings=settings, registry=registry, recorder=recorder), recorder
    finally:
        if manager is not None:
            await manager.close()
