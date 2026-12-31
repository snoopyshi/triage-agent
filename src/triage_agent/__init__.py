"""Triage Agent：基于 Python 的故障诊断 Agent。"""

from __future__ import annotations

import argparse
import asyncio
import logging

logger = logging.getLogger(__name__)


async def _run(description: str) -> str:
    """连接 MCP（如有配置）→ 注册工具 → 执行诊断 → 清理连接。"""
    # 延迟导入：确保本地工具完成注册后再构建 Agent
    from . import tools  # noqa: F401
    from .agent import TriageAgent
    from .config import load_settings
    from .mcp_client import MCPManager, load_mcp_config
    from .stats import RunRecorder
    from .tools.base import default_registry

    settings = load_settings()
    manager: MCPManager | None = None
    mcp_config = load_mcp_config()
    if mcp_config and mcp_config.mcpServers:
        manager = MCPManager(mcp_config)
        for tool in await manager.connect():
            try:
                default_registry.register(tool)
            except ValueError as e:
                logger.warning("MCP 工具注册跳过: %s", e)

    recorder = RunRecorder(
        description,
        settings,
        default_registry,
        mcp_servers=manager.server_status if manager else {},
    )
    try:
        result = await TriageAgent(settings=settings, recorder=recorder).run(description)
        print("\n" + "=" * 60 + "\n诊断结果\n" + "=" * 60)
        print(result)
        print("\n" + recorder.summary_line())
        return result
    finally:
        if manager is not None:
            await manager.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="故障诊断 Agent")
    parser.add_argument("description", nargs="*", help="故障描述（缺省则进入交互输入）")
    parser.add_argument("-v", "--verbose", action="store_true", help="输出排查过程日志")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    description = " ".join(args.description).strip()
    if not description:
        description = input("请描述故障现象: ").strip()
    if not description:
        parser.error("故障描述不能为空")

    asyncio.run(_run(description))


if __name__ == "__main__":
    main()
