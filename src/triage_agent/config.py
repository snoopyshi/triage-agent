"""配置加载：从环境变量 / .env 读取。"""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    model: str = "deepseek/deepseek-chat"
    api_key: str | None = None
    api_base: str | None = None
    max_iterations: int = 10
    temperature: float = 0.0
    request_timeout: float = 60.0


def load_settings() -> Settings:
    """加载 .env 并构建配置。litellm 也会自行读取各厂商的标准环境变量
    （如 OPENAI_API_KEY / DEEPSEEK_API_KEY），TRIAGE_API_KEY 为显式覆盖项。"""
    load_dotenv()
    return Settings(
        model=os.getenv("TRIAGE_MODEL", Settings.model),
        api_key=os.getenv("TRIAGE_API_KEY") or None,
        api_base=os.getenv("TRIAGE_API_BASE") or None,
        max_iterations=int(os.getenv("TRIAGE_MAX_ITERATIONS", str(Settings.max_iterations))),
        temperature=float(os.getenv("TRIAGE_TEMPERATURE", str(Settings.temperature))),
        request_timeout=float(os.getenv("TRIAGE_REQUEST_TIMEOUT", str(Settings.request_timeout))),
    )
