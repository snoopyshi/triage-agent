# 评测框架使用手册

> 对应实现：`src/triage_agent/eval/`。目的：让每次 prompt/工具优化都有数据支撑——
> 固定案例 + 标准答案 + 双层打分，优化前后跑同一评测集对比。

## 一、目录结构

```
evals/
├── cases/               # 真实案例（gitignore，含业务敏感信息）
├── case.example.yaml    # 案例模板（入库）
├── run_eval.py          # 评测入口
├── compare.py           # 两批报告对比入口
└── reports/             # 评测报告 .md + .json（gitignore）

src/triage_agent/eval/
├── schema.py            # 案例 schema（pydantic）+ YAML 加载
├── scoring.py           # 规则断言打分 + 按案例聚合
├── judge.py             # LLM 评审（固定 rubric，0~2 分 × 3 维度）
├── runner.py            # 批量运行 + 报告生成
└── compare.py           # 版本对比
```

## 二、快速开始

```bash
# 跑全量评测（每案例 2 次取均值，含 LLM 评审）
uv run python evals/run_eval.py --tag baseline --judge

# 只跑单个案例、1 次（冒烟/调试）
uv run python evals/run_eval.py --tag smoke --repeat 1 --filter feign-timeout

# 优化 prompt 后重跑，对比两批
uv run python evals/run_eval.py --tag prompt-v2 --judge
uv run python evals/compare.py evals/reports/*-baseline.json evals/reports/*-prompt-v2.json
```

参数：`--cases` 案例目录 | `--repeat` 次数(默认2) | `--judge` 启用评审 |
`--tag` 批次标签 | `--filter` 指定案例 id。

每次运行的原始明细仍落 `runs/`（含完整 arguments），评测报告引用其路径可回放。

## 三、案例格式

见 `evals/case.example.yaml`。要点：

- `ground_truth.root_cause`：标准根因，**必须人工确认**（标准答案错了评测全错）
- `key_facts`：用客观实体（trace_id / pod 名 / 异常类名 / 单号），避免措辞依赖
- `expected_tools`：子串匹配工具名**或调用参数**（兼容 MCP 元工具包装，
  真实工具名在 `zhishu_call_tool` 的 arguments 里）
- `budget`：效率预算，超预算记 `within_budget=False`（软信号，不直接判死）
- `created_at`：数据时效提醒——日志保留 7 天，超 6 天的案例运行器会 warning

## 四、打分机制（两层）

### 规则层（免费、客观、必跑）

| 检查 | 判定 |
|------|------|
| 完成度 | `termination == final_answer` |
| 事实命中率 | key_facts 在报告中命中比例，**≥80% 及格** |
| 取证路径 | expected_tools 全部被调用 |
| 预算 | 轮次/成本 ≤ budget（软信号） |
| 结构 | 五段式命中数 |

`passed = 完成 且 事实命中≥80% 且 工具齐全`。

### LLM 评审层（--judge，评语义）

固定 rubric，三维度各 0~2 分：根因正确性 / 证据链质量 / 建议可执行性。
裁判模型默认与被测相同，`EVAL_JUDGE_MODEL` 可指定更强模型。
裁判的 reasoning 全部存档——**定期人工抽查裁判打分是否靠谱**（校准裁判本身）。

## 五、A/B 工作流

```
① 当前版本跑评测 → --tag baseline（基线）
② 改 prompt / 工具（prompt_version 自动变化）
③ 同案例同 repeat 重跑 → --tag prompt-v2
④ compare.py 对比：质量（通过率/事实命中/评审分）不降为前提，
   效率（轮次/token/成本/耗时）下降为收益 → 采纳或回滚
```

注意：input、model、工具集保持一致；重要决策 repeat=3；
`termination != final_answer` 的运行质量不可比。

## 六、现实约束

1. **数据时效**：日志 7 天滚动、signoz 有保留期，案例会过期。失效后从新故障补充，
   保持评测集是"活"的。本期不做证据快照
2. **成本**：全量评测（3案例×2次+judge）约 $5~10 / 20~40 分钟（视 MCP 返回体积），
   按需手动跑，不进 CI
3. **非确定性**：temperature=0 仍有波动，repeat≥2 取均值

## 七、首个实战发现（2026-12-31 冒烟）

feign-timeout 案例：质量满分（事实 100%、评审 2/2/2），但 **11 轮消耗 211 万 token / $3.2**。
逐轮明细定位：第 7 轮 `zhishu_call_tool`（signoz trace 详情）返回 **141 万字符**，
此后每轮输入 token 从 1.3 万暴涨到 51 万——MCP 工具结果无体积保护，全量进入历史。

结论：下一个优化点明确——**工具返回体积截断/摘要**（本地工具曾有此保护，MCP 通道缺失）。
优化后用本评测集验证：质量不降 + token 大幅下降即为成功。

## 八、无效基线事件（2026-12-31，已修复）

首次 baseline（20261231T165907）5/6 运行失败，**非质量问题，数据作废**：
全局注册器残留绑定已关闭 MCP manager 的僵尸工具，同进程第二次运行起所有
MCP 调用报 `KeyError: 'example-http'`。已改为会话级注册器根治（tests/test_session.py
回归保护），并补采 error_message 字段。教训：

1. 工具链瘫痪的运行应视为无效样本，不能当质量 0 分计入基线
2. 错误文本必须采集，否则无法归因（本次排障曾被 result_chars-only 卡住）
