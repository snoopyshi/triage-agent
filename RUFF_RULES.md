# Ruff 规则手册

> 基于本项目使用的 ruff 0.17.8 整理。ruff 内置 50+ 规则族、800+ 条规则，
> 本文按用途分类梳理，并给出本项目的启用现状与演进建议。
>
> 权威查询方式（比任何文档都准）：
> ```bash
> uv run ruff linter          # 列出所有规则族
> uv run ruff rule E501       # 查看单条规则的详细说明与示例
> uv run ruff rule --all      # 输出全部规则文档（很长）
> ```

## 一、规则代码的构成

每条规则 = **族前缀 + 编号**，如 `E501`：

- `E` → pycodestyle 风格族
- `501` → 该族内的具体条目（行超长）

配置时可以用族前缀整族启用（`select = ["E"]`），也可以精确到单条（`"E501"`）。

## 二、本项目当前启用的规则（pyproject.toml）

```toml
[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]
```

### E — pycodestyle（风格错误）

| 规则 | 说明 |
|------|------|
| E501 | 行超过 line-length（本项目 100） |
| E402 | import 不在文件顶部 |
| E711/E712 | 与 None/True 比较用了 `==`（应为 `is`） |
| E722 | 裸 `except:`（应指明异常类型） |
| E741 | 变量名有歧义（如 `l`、`O`） |

注：E1/E2/E3 缩进空行类规则与 formatter 冲突，ruff format 场景下默认不生效。

### F — Pyflakes（逻辑问题，最有价值的一族）

| 规则 | 说明 |
|------|------|
| F401 | 导入未使用（副作用导入用 `# noqa: F401` 豁免） |
| F811 | 重复定义（同名函数/变量覆盖） |
| F821 | 使用了未定义的名字 |
| F841 | 局部变量赋值后未使用 |
| F541 | f-string 没有占位符 |
| F601 | 字典字面量重复 key |
| F632 | 用 `is` 比较字符串/数字字面量 |

### I — isort（import 排序）

| 规则 | 说明 |
|------|------|
| I001 | import 块未排序/未分组（标准库 → 三方 → 本地，可 `--fix` 自动修） |
| I002 | 缺少必需的 import（如 `from __future__ import annotations`，需配置） |

### UP — pyupgrade（过时写法升级）

| 规则 | 说明 |
|------|------|
| UP006/UP035 | `typing.List` → `list`、`typing.Callable` → `collections.abc.Callable` |
| UP007 | `Union[X, Y]` → `X \| Y` |
| UP015 | 多余的 open 模式参数（如 `"r"`） |
| UP032 | `.format()` → f-string |
| UP038 | `isinstance(x, (A, B))` → `isinstance(x, A \| B)` |

### B — flake8-bugbear（易错模式）

| 规则 | 说明 |
|------|------|
| B006 | 可变默认参数（`def f(x=[])`，经典陷阱） |
| B008 | 默认参数里调用函数（`def f(x=Field(...))` 类场景常需豁免） |
| B017 | 测试断言过宽（`assertRaises(Exception)`） |
| B904 | `except` 内 `raise` 未用 `from`（丢失异常链） |
| B905 | `zip()` 未指定 `strict=` |

## 三、全部规则族总览（按用途分组）

### 1. 正确性 / 缺陷预防

| 族 | 来源 | 查什么 |
|----|------|--------|
| F | Pyflakes | 未定义/未使用/重复定义等硬伤 ✅已启用 |
| B | flake8-bugbear | 易错模式与陷阱 ✅已启用 |
| PLE/PLW/PLC/PLR | Pylint | 错误/警告/约定/重构四类（如 PLW0602 全局变量、PLR0913 参数过多） |
| PGH | pygrep-hooks | 粗糙写法（如 `# type: ignore` 不带错误码） |
| RUF | ruff 自有 | 补充规则（如 RUF001 易混淆 Unicode 字符、RUF012 可变类属性） |
| YTT | flake8-2020 | `sys.version` 误用 |
| SLOT | flake8-slots | 不可变类应定义 `__slots__` |
| FBT | flake8-boolean-trap | 位置布尔参数（`f(True)` 可读性差） |

### 2. 代码风格 / 一致性

| 族 | 来源 | 查什么 |
|----|------|--------|
| E/W | pycodestyle | PEP8 风格 ✅E已启用 |
| I | isort | import 排序 ✅已启用 |
| N | pep8-naming | 命名规范（类 CapWords、函数 snake_case） |
| Q | flake8-quotes | 引号单双一致性（与 formatter 配合） |
| COM | flake8-commas | 尾逗号（多与 formatter 冲突，慎开） |
| ISC | flake8-implicit-str-concat | 隐式字符串拼接（易漏逗号造成 bug） |
| ICN | flake8-import-conventions | 惯用别名（`import numpy as np`） |
| A | flake8-builtins | 变量名遮蔽内置名（`list = [...]`） |
| PIE | flake8-pie | 冗余代码（多余的 pass、重复字段） |
| ERA | eradicate | 注释掉的死代码 |
| CPY | flake8-copyright | 文件头版权声明 |
| EXE | flake8-executable | shebang 与可执行权限 |
| INP | flake8-no-pep420 | 目录缺 `__init__.py`（隐式命名空间包） |

### 3. 简化 / 可读性

| 族 | 来源 | 查什么 |
|----|------|--------|
| SIM | flake8-simplify | 可简化逻辑（嵌套 if 合并、`if x: return True else False`） |
| RET | flake8-return | return 写法（多余的 else-return、不一致的返回） |
| C4 | flake8-comprehensions | 推导式优化（`list(map(...))` → 推导式） |
| C90 | mccabe | 圈复杂度（函数分支太多，默认阈值 10） |
| FLY | flynt | 字符串拼接 → f-string |
| FURB | refurb | 现代化改写（如 `Path.read_text()` 替代 open） |
| RSE | flake8-raise | 多余的 raise 括号 |
| TID | flake8-tidy-imports | 禁用相对导入/指定模块导入 |
| TC | flake8-type-checking | 仅类型用的 import 移入 `TYPE_CHECKING` 块 |

### 4. 类型注解 / 文档

| 族 | 来源 | 查什么 |
|----|------|--------|
| UP | pyupgrade | 过时写法 ✅已启用 |
| ANN | flake8-annotations | 强制函数参数/返回值注解（较吵，按需） |
| FA | flake8-future-annotations | 需要 `from __future__ import annotations` 的场景 |
| D | pydocstyle | docstring 存在性与格式（Google/NumPy 风格） |
| DOC | pydoclint | docstring 与函数签名一致性（参数/返回值是否都写了） |
| PYI | flake8-pyi | `.pyi` 存根文件规范 |

### 5. 安全 / 健壮性

| 族 | 来源 | 查什么 |
|----|------|--------|
| S | flake8-bandit | 安全审计（硬编码密码、eval、shell=True、弱哈希） |
| BLE | flake8-blind-except | 盲目捕获 `except Exception`（本项目工具错误回传处已用 noqa 豁免） |
| TRY | tryceratops | 异常处理坏味道（except 里 pass、raise vanilla 异常） |
| EM | flake8-errmsg | 异常消息不要直接写字面量（先赋值变量） |
| DTZ | flake8-datetimez | datetime 必须带时区 |
| T10 | flake8-debugger | 残留断点（`breakpoint()`、`pdb.set_trace()`） |
| FIX/TD | flake8-fixme/todos | TODO/FIXME 标记规范（要求写负责人/链接） |
| SLF | flake8-self | 访问他人私有成员（`obj._x`） |

### 6. 性能

| 族 | 来源 | 查什么 |
|----|------|--------|
| PERF | Perflint | 低效模式（循环里 append 可推导式、多余的 keys() 遍历） |

### 7. 异步

| 族 | 来源 | 查什么 |
|----|------|--------|
| ASYNC | flake8-async | 异步陷阱（async 函数里用同步阻塞 IO、trio/httpx 误用） |

### 8. 日志 / 输出

| 族 | 来源 | 查什么 |
|----|------|--------|
| LOG | flake8-logging | logging 误用（如 `logger.exception` 在 except 外） |
| G | flake8-logging-format | 日志格式化（用 `%s` 惰性格式化而非 f-string） |
| T20 | flake8-print | 残留 print（CLI 项目需豁免入口文件） |
| INT | flake8-gettext | i18n 相关 |

### 9. 测试

| 族 | 来源 | 查什么 |
|----|------|--------|
| PT | flake8-pytest-style | pytest 写法（fixture 括号、parametrize 格式、断言风格） |

### 10. 领域专用（本项目用不到）

| 族 | 领域 |
|----|------|
| DJ | Django |
| FAST | FastAPI |
| PD | pandas |
| NPY | NumPy |
| AIR | Airflow |
| PTH | 路径操作 pathlib 化（通用，见下文建议） |
| ARG | 未使用的函数参数（通用） |

## 四、本项目演进建议

当前 `E/F/I/UP/B` 是务实的起步组合。随项目成长可分批加入：

### 第一批（收益高、噪音低，建议尽快）

```toml
select = ["E", "F", "I", "UP", "B", "SIM", "C4", "RET", "RUF", "ASYNC"]
```

- **SIM/C4/RET**：简化逻辑，agent 循环这类分支多的代码受益明显
- **RUF**：ruff 自有补充，如可变类属性检查
- **ASYNC**：本项目全异步（litellm/MCP），防止 async 里混入阻塞调用

### 第二批（需要少量豁免配置）

```toml
extend-select = ["PTH", "ARG", "PT", "LOG", "G", "PERF", "TRY"]
```

- **PTH**：`os.path` → `pathlib`（本项目已大量用 pathlib，顺势统一）
- **ARG**：未使用参数（fake chat 测试里的 `settings` 参数需豁免）
- **PT**：测试风格统一
- **LOG/G**：日志规范（注意 G004 禁 f-string 日志，与现有写法冲突需取舍）
- **TRY**：异常处理规范（工具错误回传的宽捕获需 per-file 豁免）

### 暂不建议

- **ANN/D/DOC**：强制全量注解/docstring，噪音大，靠 review 约束即可
- **S**：安全审计对诊断工具误报多（如 subprocess 场景），接入生产前再评估
- **COM/E501 之外的风格细枝**：交给 `ruff format`，不要与 formatter 打架

### 豁免配置示例

```toml
[tool.ruff.lint.per-file-ignores]
"tests/*" = ["ARG001", "SLF001"]        # 测试允许未用参数、访问私有成员
"src/triage_agent/__init__.py" = ["T20"] # CLI 入口允许 print

[tool.ruff.lint.mccabe]
max-complexity = 12                      # 若启用 C90
```

## 五、豁免与配置速查

| 手段 | 粒度 | 用法 |
|------|------|------|
| `select` / `extend-select` | 全局 | 启用规则族/单条 |
| `ignore` | 全局 | 排除个别规则（如 `ignore = ["E501"]`） |
| `per-file-ignores` | 文件级 | 按路径模式豁免 |
| `# noqa: X001` | 单行 | 精确豁免，**必须写规则码**，最好附原因注释 |
| `# ruff: noqa` | 整文件 | 文件头声明，慎用 |

原则：**能修就修，豁免要精确、可追溯**。裸 `# noqa`（不带码）会掩盖该行所有问题，禁止使用。

## 六、常用命令

```bash
uv run ruff check src tests           # 检查
uv run ruff check --fix src tests     # 检查 + 自动修复可修项
uv run ruff check --statistics src    # 按规则统计违规数量（评估新规则噪音用）
uv run ruff format src tests          # 格式化（与 check 互补，不重叠）
uv run ruff rule B006                 # 查规则详情
uv run ruff linter                    # 列出所有规则族
```

评估是否启用新规则族的技巧：先 `--statistics` 看存量违规量，
少则直接启用修掉，多则 `--fix` 自动修 + 分批手动处理。
