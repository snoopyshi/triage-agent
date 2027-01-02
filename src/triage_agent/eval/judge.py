"""LLM 评审：固定 rubric 对报告做语义打分（0~2 分 × 3 维度）。

裁判模型默认与被测模型相同，可用 EVAL_JUDGE_MODEL 环境变量指定更强模型。
裁判输出（含 reasoning）全部存档，供人工校准裁判本身。
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

import litellm

from ..config import load_settings
from .schema import EvalCase

logger = logging.getLogger(__name__)

JUDGE_SYSTEM = """\
你是严格的故障诊断评审专家。对照标准答案评审诊断报告，只输出 JSON，不要其他文字。

评分维度（各 0~2 分整数）：
- root_cause_correctness: 0=根因错误或未给出 1=方向对但不完整/含糊 2=与标准根因一致
- evidence_quality: 0=无证据支撑 1=有证据但链条不完整 2=关键证据齐全、时间线自洽
- actionability: 0=无建议或空泛 1=建议笼统 2=建议具体可执行

输出格式：
{"root_cause_correctness": 0, "evidence_quality": 0, "actionability": 0, "reasoning": "依据"}

注意：报告措辞与标准答案不同但语义一致应给满分；提到关键实体但归因错误不能给高分。
"""

_DIMS = ("root_cause_correctness", "evidence_quality", "actionability")


def build_judge_messages(case: EvalCase, report: str) -> list[dict[str, str]]:
    user = (
        f"## 故障输入\n{case.input}\n\n"
        f"## 标准根因\n{case.ground_truth.root_cause}\n\n"
        f"## 关键事实清单\n" + "\n".join(f"- {f}" for f in case.ground_truth.key_facts) + "\n\n"
        f"## 待评审报告\n{report}"
    )
    return [{"role": "system", "content": JUDGE_SYSTEM}, {"role": "user", "content": user}]


def parse_judge_response(text: str) -> dict[str, Any] | None:
    """解析裁判输出为结构化分数；非法输出返回 None（不阻塞评测）。"""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    if not all(isinstance(data.get(d), int) and 0 <= data[d] <= 2 for d in _DIMS):
        return None
    return {d: data[d] for d in _DIMS} | {"reasoning": str(data.get("reasoning", ""))}


async def judge_report(case: EvalCase, report: str, model: str | None = None) -> dict[str, Any]:
    settings = load_settings()
    model = model or os.getenv("EVAL_JUDGE_MODEL") or settings.model
    try:
        response = await litellm.acompletion(
            model=model,
            messages=build_judge_messages(case, report),
            temperature=0,
            api_key=settings.api_key,
            api_base=settings.api_base,
            response_format={"type": "json_object"},
            timeout=120,
        )
        parsed = parse_judge_response(response.choices[0].message.content or "")
        if parsed is None:
            return {"error": "裁判输出无法解析", "raw": response.choices[0].message.content}
        return parsed
    except Exception as e:  # noqa: BLE001 - 评审失败不阻塞评测
        logger.warning("LLM 评审失败: %s", e)
        return {"error": f"{type(e).__name__}: {e}"}
