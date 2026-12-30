# Triage Agent

基于 Python 的故障诊断 Agent（Fault Diagnosis Agent），用于对系统/服务故障进行自动化采集、分析与定位，辅助快速排障。

> 🚧 项目处于初始化阶段，功能规划中。

## 功能规划

- **信息采集**：接入日志、监控指标、告警等数据源，收集故障上下文
- **智能分析**：基于 LLM 对故障现象进行推理，定位可疑根因
- **诊断报告**：输出结构化的诊断结论与修复建议
- **工具扩展**：支持自定义诊断工具（如查询日志、执行探测命令等）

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

# 运行
uv run triage-agent
```

## 项目结构

```
triage-agent/
├── src/
│   └── triage_agent/       # 主包
│       └── __init__.py     # 入口（main）
├── pyproject.toml          # 项目配置与依赖
├── .python-version         # Python 版本声明
└── README.md
```

## 开发

```bash
# 添加依赖
uv add <package>

# 运行入口
uv run triage-agent
```

## License

待定
