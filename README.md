# Triage Agent

基于 Python 的故障诊断 Agent（Fault Diagnosis Agent），用于对系统/服务故障进行自动化采集、分析与定位，辅助快速排障。

> 🚧 M1 已完成：最小 Agent Loop（LLM 决策 → 工具执行 → 结果回填）+ MCP 工具接入（取证能力由 MCP 服务提供）。

## 功能规划

- **信息采集**：接入日志、监控指标、告警等数据源，收集故障上下文
- **智能分析**：基于 LLM 对故障现象进行推理，定位可疑根因
- **诊断报告**：输出结构化的诊断结论与修复建议
- **工具扩展**：支持自定义诊断工具（如查询日志、执行探测命令等）

## 技术方案

- 原生 Python 实现 ReAct 式 Tool-Calling Loop，不依赖 Agent 框架
- 通过 [LiteLLM](https://docs.litellm.ai/) 统一调用各家 LLM，换模型只改配置
- 工具参数用 pydantic 模型定义，自动生成 JSON Schema

## 环境要求

- Python >= 3.13
- [uv](https://docs.astral.sh/uv/)（包管理与构建工具）

## 快速开始

```bash
# 克隆项目
git clone <repo-url>
cd triage-agent

# 安装依赖（自动创建虚拟环境）
uv sync

# 配置模型与 API Key
cp .env.example .env   # 编辑 .env，填写 TRIAGE_MODEL / TRIAGE_API_KEY

# 运行（-v 查看排查过程日志）
uv run triage-agent -v "排查 trace_id=xxx 的异常"   # 需先在 mcp.json 配置取证类 MCP 服务

# 或不带参数，进入交互输入
uv run triage-agent
```

## MCP 支持

复制 `mcp.json.example` 为 `mcp.json` 即可接入 MCP server（文件不存在则不启用）：

- **stdio**：配 `command`/`args`/`env`，Agent 拉起本地子进程（如 `uvx mcp-server-fetch`）
- **Streamable HTTP**：配 `url`/`headers`，连接独立部署的 HTTP 服务
- `allowed_tools`：工具白名单（建议诊断场景只放行只读工具）；`enabled`：开关
- `${VAR}` 会替换为环境变量（密钥放 `.env`，配置文件可入库）
- MCP 工具以 `mcp__{server}__{tool}` 命名注册；单个 server 连接失败自动跳过，不影响诊断
- 配置路径可用 `TRIAGE_MCP_CONFIG` 覆盖

## 运行数据采集

每次运行自动记录指标与逐轮明细到 `runs/{时间戳}-{run_id}.json`（已 gitignore，仅本地）：

- **效率**：轮次、总耗时、LLM/工具耗时分离、按工具分布
- **成本**：逐轮累加 token、估算费用（litellm 无法估价的模型记 null）
- **过程质量**：终止原因、工具错误/未知工具/重复调用次数、报告五段式命中数
- **版本归因**：`prompt_version` = system prompt + 工具 schema 哈希，prompt/工具一变即新版本
- 结束时打印一行摘要；路径可用 `TRIAGE_RUNS_DIR` 覆盖；采集失败不阻塞诊断

用途：积累基线数据，prompt 优化前后按 `prompt_version` 分组对比。

## 评测框架

固定案例集 + 双层打分（规则断言 + 可选 LLM 评审），为 prompt 优化提供数据支撑：

```bash
uv run python evals/run_eval.py --tag baseline --judge    # 跑评测
uv run python evals/compare.py 基线.json 新版本.json       # 版本对比
```

详见 `EVALS.md`。案例与报告含业务敏感信息，仅本地保存（gitignore）。

## 项目结构

```
triage-agent/
├── src/triage_agent/
│   ├── __init__.py      # CLI 入口 main()
│   ├── config.py        # 配置加载（.env / 环境变量）
│   ├── llm.py           # litellm 异步调用封装
│   ├── agent.py         # 核心 Agent Loop
│   ├── prompts.py       # 诊断专家 System Prompt
│   ├── mcp_client.py    # MCP 配置加载 + 连接管理 + 工具适配
│   ├── stats.py         # 运行数据采集（指标 + 逐轮明细落盘 runs/）
│   └── tools/
│       └── base.py      # 工具注册器 + @tool 装饰器（pydantic → JSON Schema）
├── tests/               # 单元测试（fake LLM，不依赖真实 API）
├── .env.example         # 配置模板
└── pyproject.toml
```

## 开发

```bash
uv add <package>         # 添加依赖
uv run pytest            # 运行测试
uv run ruff check src tests   # 代码检查
uv run triage-agent -v "故障描述"  # 运行
```

### 添加新工具

```python
from pydantic import BaseModel, Field
from triage_agent.tools.base import tool

class MyArgs(BaseModel):
    target: str = Field(description="目标服务")

@tool(name="my_tool", description="工具用途说明")
def my_tool(args: MyArgs) -> str:
    return "结果文本"
```

在 `tools/__init__.py` 中导入新模块即完成注册。

## License

待定
