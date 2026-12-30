"""read_trace_logs 工具测试：临时目录构造日志文件。"""

from __future__ import annotations

from pathlib import Path

import pytest

from triage_agent.tools.trace import ReadTraceLogsArgs, read_trace_logs

TRACE = "a" * 32
SEP = "-" * 100

SAMPLE = f"""# trace_id: {TRACE}
# 日期: 2026-12-30  全链路日志条数: 3  其中 INFO: 1  WARN: 1  ERROR/FATAL: 1
====================================================================================================
[2026-12-30 10:00:00.000] [INFO] [trace_id={TRACE}] [span_id=s1] [pod=p1] [thread=t1]
  at com.demo.Controller.handle:10
  请求开始 uri=/api/demo
{SEP}
[2026-12-30 10:00:01.000] [WARN] [trace_id={TRACE}] [span_id=s1] [pod=p1] [thread=t1]
  at com.demo.Client.call:20
  下游响应缓慢 cost=2900ms
{SEP}
[2026-12-30 10:00:02.000] [ERROR] [trace_id={TRACE}] [span_id=s1] [pod=p1] [thread=t1]
  at com.demo.Service.save:30
  保存失败
  exception: java.util.concurrent.TimeoutException
  stacktrace:
    java.util.concurrent.TimeoutException
    \tat com.demo.Service.save(Service.java:30)
"""


@pytest.fixture
def log_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    day = tmp_path / "2026-12-30"
    day.mkdir()
    (day / f"{TRACE}.log").write_text(SAMPLE, encoding="utf-8")
    monkeypatch.setenv("TRIAGE_LOG_DIR", str(tmp_path))
    return tmp_path


def test_default_returns_error_only(log_dir: Path):
    result = read_trace_logs(ReadTraceLogsArgs(trace_id=TRACE))
    assert "TimeoutException" in result
    assert "请求开始" not in result  # INFO 被过滤
    assert "下游响应缓慢" not in result  # WARN 被过滤
    assert "级别统计" in result and "ERROR: 1" in result


def test_level_all(log_dir: Path):
    result = read_trace_logs(ReadTraceLogsArgs(trace_id=TRACE, level="ALL"))
    assert "请求开始" in result and "下游响应缓慢" in result and "TimeoutException" in result


def test_keyword_filter(log_dir: Path):
    result = read_trace_logs(ReadTraceLogsArgs(trace_id=TRACE, level="ALL", keyword="响应缓慢"))
    assert "下游响应缓慢" in result
    assert "请求开始" not in result


def test_no_match_hints_relax_filter(log_dir: Path):
    result = read_trace_logs(ReadTraceLogsArgs(trace_id=TRACE, keyword="不存在的关键字"))
    assert "无匹配条目" in result and "level=ALL" in result


def test_trace_not_found(log_dir: Path):
    result = read_trace_logs(ReadTraceLogsArgs(trace_id="b" * 32))
    assert "未找到" in result


def test_invalid_trace_id(log_dir: Path):
    result = read_trace_logs(ReadTraceLogsArgs(trace_id="../../etc/passwd"))
    assert "参数错误" in result


def test_truncation(log_dir: Path):
    result = read_trace_logs(ReadTraceLogsArgs(trace_id=TRACE, max_chars_per_entry=200))
    assert "已截断" in result


def test_max_entries(log_dir: Path):
    result = read_trace_logs(ReadTraceLogsArgs(trace_id=TRACE, level="ALL", max_entries=1))
    assert "匹配 3 条，展示 1 条（省略 2 条）" in result
