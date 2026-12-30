"""日志查询工具（M1 为 mock 数据，M4 接入真实数据源）。"""

from __future__ import annotations

from pydantic import BaseModel, Field

from .base import tool


class QueryLogsArgs(BaseModel):
    service: str = Field(description="服务名，如 order-service")
    time_range: str = Field(default="最近30分钟", description="时间范围，如 最近30分钟")
    keyword: str | None = Field(default=None, description="过滤关键字，如 ERROR、timeout")
    limit: int = Field(default=20, ge=1, le=100, description="返回条数上限")


_MOCK_LOGS = [
    "2026-12-30 16:02:11 INFO  [order-service] request received path=/api/orders",
    "2026-12-30 16:02:13 ERROR [order-service] db connection timeout after 3000ms "
    "host=mysql-primary:3306",
    "2026-12-30 16:02:13 ERROR [order-service] failed to create order: "
    "ConnectionPoolExhausted (pool_size=20, active=20)",
    "2026-12-30 16:02:14 WARN  [order-service] retry 1/3 for db connection",
    "2026-12-30 16:02:17 ERROR [order-service] retry exhausted, returning 503 to client",
    "2026-12-30 16:02:20 INFO  [order-service] health check: DEGRADED",
]


@tool(
    name="query_logs",
    description="查询指定服务的日志，支持关键字过滤。用于收集故障相关日志证据。",
)
def query_logs(args: QueryLogsArgs) -> str:
    logs = _MOCK_LOGS
    if args.keyword:
        logs = [line for line in logs if args.keyword.lower() in line.lower()]
    logs = logs[: args.limit]
    if not logs:
        return f"未查询到 {args.service} 在 {args.time_range} 内匹配 '{args.keyword}' 的日志。"
    header = f"[mock 数据] {args.service} / {args.time_range} / 共 {len(logs)} 条:\n"
    return header + "\n".join(logs)
