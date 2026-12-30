"""Trace 日志读取工具：按 trace_id 读取 erp-error-logs 中的全链路日志。

目录结构: {log_dir}/{YYYY-MM-DD}/{trace_id}.log，一个文件即一次请求链路。
单文件可能上千条日志（>1MB），因此默认只返回 ERROR/FATAL 条目，
并支持关键字过滤、条数上限与单条截断，避免撑爆 LLM 上下文。
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from pydantic import BaseModel, Field

from .base import tool

_SEPARATOR = "-" * 100
_LEVEL_RE = re.compile(r"^\[[^\]]+\] \[([A-Z]+)\]")
_TRACE_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_DEFAULT_LOG_DIR = Path(__file__).resolve().parents[3] / "erp-error-logs"


class ReadTraceLogsArgs(BaseModel):
    trace_id: str = Field(
        description="链路 ID，32 位十六进制字符串，如 00f56962eb759434df4f1301ecd2fe6f"
    )
    level: str = Field(
        default="ERROR",
        description=(
            "日志级别过滤：ERROR(默认，含FATAL) / WARN / INFO / ALL。"
            "诊断时建议先用 ERROR，无结果再放宽"
        ),
    )
    keyword: str | None = Field(
        default=None, description="关键字过滤（不区分大小写），如异常类名、接口路径"
    )
    max_entries: int = Field(default=20, ge=1, le=100, description="最多返回的日志条目数")
    max_chars_per_entry: int = Field(
        default=2000,
        ge=200,
        le=20000,
        description="单条日志最大字符数，超出部分截断（堆栈过长时保护上下文）",
    )


def _log_dir() -> Path:
    return Path(os.getenv("TRIAGE_LOG_DIR") or _DEFAULT_LOG_DIR)


def _find_files(trace_id: str) -> list[Path]:
    """跨日期目录查找 trace 文件（同一 trace 理论上只属于一天，防御性返回全部匹配）。"""
    return sorted(_log_dir().glob(f"*/{trace_id}.log"))


def _parse_entries(text: str) -> tuple[list[str], list[str]]:
    """拆分文件为 (头部摘要行, 日志条目列表)。"""
    header: list[str] = []
    entries: list[str] = []
    current: list[str] = []
    for line in text.splitlines():
        if line.startswith("=" * 20):
            continue
        if line == _SEPARATOR:
            if current:
                entries.append("\n".join(current))
                current = []
            continue
        if not entries and not current and line.startswith("#"):
            header.append(line)
            continue
        current.append(line)
    if current:
        entries.append("\n".join(current))
    return header, entries


def _entry_level(entry: str) -> str:
    m = _LEVEL_RE.match(entry)
    return m.group(1) if m else "UNKNOWN"


def _match_level(entry_level: str, wanted: str) -> bool:
    if wanted == "ALL":
        return True
    if wanted == "ERROR":
        return entry_level in ("ERROR", "FATAL")
    return entry_level == wanted


@tool(
    name="read_trace_logs",
    description=(
        "根据 trace_id 读取一次请求链路的全链路日志（近7天）。"
        "默认只返回 ERROR/FATAL 条目；返回内容包含文件头部统计摘要。"
        "若无 ERROR 条目，可用 level=WARN/INFO/ALL 放宽过滤，或用 keyword 定位特定内容。"
    ),
)
def read_trace_logs(args: ReadTraceLogsArgs) -> str:
    trace_id = args.trace_id.strip().lower()
    if not _TRACE_ID_RE.match(trace_id):
        return "[参数错误] trace_id 必须是 32 位十六进制字符串（不含连字符/空格）"

    files = _find_files(trace_id)
    if not files:
        return (
            f"未找到 trace_id={trace_id} 的日志文件（检索范围: {_log_dir()} 下近7天日期目录）。"
            "请确认 trace_id 是否正确、是否超出日志保留期。"
        )

    wanted = args.level.strip().upper()
    parts: list[str] = []
    for path in files:
        header, entries = _parse_entries(path.read_text(encoding="utf-8", errors="replace"))
        levels: dict[str, int] = {}
        for e in entries:
            lv = _entry_level(e)
            levels[lv] = levels.get(lv, 0) + 1
        level_summary = ", ".join(f"{k}: {v}" for k, v in sorted(levels.items()))

        matched = [e for e in entries if _match_level(_entry_level(e), wanted)]
        if args.keyword:
            kw = args.keyword.lower()
            matched = [e for e in matched if kw in e.lower()]

        parts.append(f"## 文件: {path.parent.name}/{path.name}")
        parts.extend(header)
        parts.append(
            f"级别统计: {level_summary} | 过滤条件: level={wanted}, keyword={args.keyword}"
        )

        if not matched:
            parts.append(
                f"无匹配条目（全文件共 {len(entries)} 条）。"
                "可尝试 level=ALL 或调整 keyword 重新查询。"
            )
            continue

        shown = matched[: args.max_entries]
        omitted = len(matched) - len(shown)
        summary = f"匹配 {len(matched)} 条，展示 {len(shown)} 条"
        parts.append(summary + (f"（省略 {omitted} 条）" if omitted else ""))
        for e in shown:
            if len(e) > args.max_chars_per_entry:
                e = e[: args.max_chars_per_entry] + "\n...[条目过长，已截断]"
            parts.append(e)
            parts.append(_SEPARATOR)

    return "\n".join(parts)
