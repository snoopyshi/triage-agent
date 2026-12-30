"""工具定义与注册：pydantic 参数模型自动生成 JSON Schema。"""

from __future__ import annotations

import inspect
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, get_type_hints

from pydantic import BaseModel

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args_model: type[BaseModel]
    func: Callable[[BaseModel], str]

    def schema(self) -> dict[str, Any]:
        """生成 litellm/OpenAI 格式的 tool schema。"""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.args_model.model_json_schema(),
            },
        }

    def execute(self, arguments: str | dict[str, Any]) -> str:
        """解析参数并执行。异常不抛出，返回错误文本供 LLM 自行调整。"""
        try:
            raw = json.loads(arguments) if isinstance(arguments, str) else arguments
            args = self.args_model.model_validate(raw)
            result = self.func(args)
            return result if isinstance(result, str) else str(result)
        except Exception as e:  # noqa: BLE001 - 工具错误需回传给 LLM
            logger.warning("工具 %s 执行失败: %s", self.name, e)
            return f"[工具执行错误] {type(e).__name__}: {e}"


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"工具名重复: {tool.name}")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def schemas(self) -> list[dict[str, Any]]:
        return [t.schema() for t in self._tools.values()]

    def __len__(self) -> int:
        return len(self._tools)


# 全局默认注册器
default_registry = ToolRegistry()


def tool(name: str, description: str, registry: ToolRegistry | None = None):
    """装饰器：从函数第一个参数的 pydantic 模型注解推断参数 schema。

    用法::

        class QueryLogsArgs(BaseModel):
            service: str = Field(description="服务名")

        @tool(name="query_logs", description="查询服务日志")
        def query_logs(args: QueryLogsArgs) -> str:
            ...
    """

    def decorator(func: Callable[[BaseModel], str]) -> Callable[[BaseModel], str]:
        hints = get_type_hints(func)
        params = list(inspect.signature(func).parameters)
        if not params:
            raise TypeError(f"工具函数 {func.__name__} 必须有一个 pydantic 参数模型")
        args_model = hints.get(params[0])
        if not (isinstance(args_model, type) and issubclass(args_model, BaseModel)):
            raise TypeError(f"工具函数 {func.__name__} 的第一个参数必须是 BaseModel 子类")
        target = default_registry if registry is None else registry
        target.register(Tool(name=name, description=description, args_model=args_model, func=func))
        return func

    return decorator
