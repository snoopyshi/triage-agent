# 运行数据采集指标手册

> 对应实现：`src/triage_agent/stats.py`（RunRecorder）。
> 每次诊断运行（含异常中断）自动记录，默认开启，无需开关。
> 用途：积累基线数据，prompt/工具优化前后按版本对比，让每次改动有数据支撑。

## 一、存储位置与文件结构

```
runs/{时间戳}-{run_id}.json        # 项目根目录，一次运行一个文件
例: runs/20261231T121206-b095a04be5a2.json
```

- `runs/` 已加入 `.gitignore`：含单号、SQL 等业务敏感数据，**仅本地保存，不入库**
- 路径可用环境变量 `TRIAGE_RUNS_DIR` 覆盖
- 不自动清理，持续累积；采集/落盘失败只记 warning，不阻塞诊断

文件顶层结构：

```jsonc
{
  "run_id": "b095a04be5a2",        // 运行唯一 ID（uuid 前 12 位）
  "started_at": "2026-12-31T12:12:06",
  "input": "故障描述原文",
  "config": { ... },               // 见第二节：版本归因
  "tools_registered": [ ... ],     // 本次注册的全部工具名（含 MCP）
  "mcp_servers": { ... },          // 各 MCP server 状态: connected/failed/disabled
  "metrics": { ... },              // 见第三节：汇总指标
  "rounds": [ ... ],               // 见第四节：逐轮明细
  "report": "最终报告全文",
  "saved_to": "落盘路径"
}
```

## 二、配置与版本归因（config）

| 字段 | 说明 | 用途 |
|------|------|------|
| `model` | 模型名（如 openai/qwen4-max） | 排除模型差异干扰 |
| `temperature` | 采样温度 | 同上 |
| `max_iterations` | 最大轮数上限 | 判断截断是否因配置过小 |
| `prompt_version` | **system prompt + 全部工具 schema** 的 sha256 前 8 位 | **A/B 对比的分组依据**：prompt 或工具集任何变化都会产生新版本号 |

辅助归因字段（顶层）：

| 字段 | 说明 |
|------|------|
| `tools_registered` | 工具名列表。工具集变化也影响效果，对比时需确认一致 |
| `mcp_servers` | server 连接状态。排除"工具不可用导致效果差"的干扰 |

## 三、汇总指标（metrics）

### 3.1 效率类

| 指标 | 单位 | 定义 | 回答什么问题 |
|------|------|------|-------------|
| `wall_seconds` | 秒 | 端到端总耗时 | 用户体感 |
| `llm_rounds` | 次 | LLM 调用轮次（一轮可含多个工具调用） | 决策效率 |
| `llm_seconds` | 秒 | LLM 调用累计耗时 | **瓶颈在模型还是工具** |
| `tool_seconds` | 秒 | 工具执行累计耗时 | 同上（两者相加≈总耗时） |
| `tool_calls` | 次 | 工具调用总次数 | 取证动作量 |
| `tool_calls_by_name` | 分布 | 按工具名计数，如 `{"archery_mysql_readonly_query": 12}` | 哪个工具被过度使用（绕路分析） |
| `parallel_rounds` | 轮 | 一轮内发起 ≥2 个工具调用的轮数 | 并行利用程度 |

### 3.2 成本类

| 指标 | 单位 | 定义 | 回答什么问题 |
|------|------|------|-------------|
| `prompt_tokens_total` | token | **逐轮累加**的输入 token | 真实计费口径：每轮都携带全部历史，多轮消耗远大于单轮表象 |
| `completion_tokens_total` | token | 逐轮累加的输出 token | 同上 |
| `estimated_cost_usd` | 美元 | `litellm.completion_cost()` 逐轮求和 | 单次诊断成本；**litellm 不认识价格的模型记 null** |

### 3.3 过程质量信号（廉价启发式，不评语义）

| 指标 | 定义 | 回答什么问题 |
|------|------|-------------|
| `termination` | `final_answer` / `max_iterations` / `error` | 是否跑完。**对比质量时须剔除后两者**（截断/异常的报告没有可比性） |
| `tool_errors` | 返回 `[工具执行错误]` 前缀的次数 | 工具服务端质量（如命名不一致、授权问题） |
| `unknown_tool_calls` | LLM 调用不存在工具的次数 | 模型幻觉工具名的频率 |
| `redundant_calls` | 同工具+完全相同参数的重复调用次数 | 无效重试（prompt 明令禁止的行为是否发生） |
| `report_chars` | 报告字符数 | 异常短 = 可能没输出完整报告 |
| `report_sections` | 0~5 | 五段式小节命中数（故障摘要/排查过程/根因分析/修复建议/置信度） | 报告结构合规性 |

## 四、逐轮明细（rounds）

每轮一条记录，是分析"绕路"的原始证据：

```jsonc
{
  "round": 5,                      // 轮次序号
  "llm_ms": 3200,                  // 该轮 LLM 耗时（毫秒）
  "prompt_tokens": 12400,          // 该轮输入 token（含全部历史，看膨胀曲线）
  "completion_tokens": 180,        // 该轮输出 token
  "cost_usd": 0.031,               // 该轮估算成本（可能为 null）
  "tool_calls": [
    {
      "tool": "archery_mysql_readonly_query",
      "arguments": "完整参数原文，不截断",   // SQL/查询条件全量保留，可回放分析
      "ms": 1600,                  // 工具执行耗时
      "error": false,              // 是否返回错误前缀
      "unknown": false,            // 是否调用了不存在的工具
      "result_chars": 4200,        // 返回体积（只记大小不存全文，防文件爆炸）
      "error_message": "..."       // 仅错误时存在：错误文本前 500 字符（排障看服务端/异常原话）
    }
  ]
}
```

**`result_chars` 特别说明**：工具返回体积 = 注入上下文的量，是后续每轮 token 膨胀的直接原因
（某次查询返回 50KB，之后每轮都背着它）。优化上下文压缩时看这个字段定位"大户"。

**最后一轮** `tool_calls` 为空数组 = LLM 直接给出结论。

## 五、查询与分析示例

### jq 快速查看

```bash
jq '.metrics' runs/xxx.json                          # 单次全部指标
jq '.metrics | {llm_rounds, prompt_tokens_total, estimated_cost_usd}' runs/*.json
jq 'select(.metrics.termination != "final_answer") | .input' runs/*.json   # 未跑完的
jq -r '.rounds[] | "第\(.round)轮: " + ([.tool_calls[].tool] | join(", "))' runs/xxx.json
```

### 按 prompt 版本对比（A/B 核心用法）

```bash
jq -r '[.config.prompt_version, .metrics.termination, .metrics.llm_rounds,
        .metrics.prompt_tokens_total, .metrics.wall_seconds,
        .metrics.estimated_cost_usd] | @tsv' runs/*.json
```

```python
# pandas 版
import json, glob, pandas as pd
rows = []
for f in glob.glob("runs/*.json"):
    d = json.load(open(f))
    rows.append({"version": d["config"]["prompt_version"], **d["metrics"]})
df = pd.DataFrame(rows)
df = df[df.termination == "final_answer"]            # 剔除截断/异常
print(df.groupby("version")[["llm_rounds", "prompt_tokens_total", "wall_seconds"]].mean())
```

## 六、使用注意

1. **基线先行**：优化 prompt 前，先用当前版本在目标案例上跑出基线记录
2. **同案例同配置对比**：input、model、工具集一致，只变 prompt_version，结论才可信
3. **非确定性**：temperature=0 仍有波动，重要对比跑 2~3 次取均值
4. **成本口径**：`estimated_cost_usd` 是 litellm 估价，自定义网关模型可能为 null，
   此时用 token 数对比（token 是硬数据）
5. **数据时效**：记录中的日志证据受 7 天保留期限制，跨周对比同一案例时注意数据源可能已变化

## 七、后续规划（未实现）

- 评测集（evals/cases/*.yaml）：固定案例 + ground truth + 评分规则
- 评测运行器：批量跑案例 → 规则断言 + LLM 评审 → 版本对比报表
- 届时本手册的指标将作为评测报表的效率/成本列直接复用
