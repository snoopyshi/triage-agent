"""评测案例 schema 与加载。"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field


class GroundTruth(BaseModel):
    """标准答案（人工确认）。key_facts 用客观实体（trace_id/pod名/异常类名），避免措辞依赖。"""

    root_cause: str
    key_facts: list[str] = Field(default_factory=list)
    expected_tools: list[str] = Field(
        default_factory=list, description="应使用的取证工具（子串匹配工具名或调用参数）"
    )


class Budget(BaseModel):
    max_rounds: int = 40
    max_cost_usd: float | None = None


class EvalCase(BaseModel):
    id: str
    created_at: str | None = None  # 用于数据时效提醒（日志保留期有限）
    input: str
    ground_truth: GroundTruth
    budget: Budget = Field(default_factory=Budget)


def load_cases(directory: str | Path) -> list[EvalCase]:
    directory = Path(directory)
    paths = sorted(directory.glob("*.yaml")) + sorted(directory.glob("*.yml"))
    if not paths:
        raise FileNotFoundError(f"案例目录无 YAML 文件: {directory}")
    return [EvalCase.model_validate(yaml.safe_load(p.read_text(encoding="utf-8"))) for p in paths]
