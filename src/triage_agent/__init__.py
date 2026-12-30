"""Triage Agent：基于 Python 的故障诊断 Agent。"""

from __future__ import annotations

import argparse
import asyncio
import logging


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

    # 延迟导入：确保工具完成注册后再构建 Agent
    from . import tools  # noqa: F401
    from .agent import TriageAgent

    agent = TriageAgent()
    result = asyncio.run(agent.run(description))
    print("\n" + "=" * 60 + "\n诊断结果\n" + "=" * 60)
    print(result)


if __name__ == "__main__":
    main()
