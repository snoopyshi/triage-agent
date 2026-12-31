# Agent 工作约定

## Git 提交规则（重要）

- **禁止自动提交**：所有新增/修改的代码，完成后保持未提交状态，等待用户 review。
- 用户明确确认后才执行 `git commit` / `git push`。
- 完成改动后应汇报：改了哪些文件、为什么改、测试/验证结果，方便用户 review。

## 开发规范

- 包管理用 `uv`：`uv add` 加依赖、`uv run` 执行命令。
- 提交前必须通过：`uv run ruff check src tests` 和 `uv run pytest`。
- 代码风格遵循 ruff 配置（line-length=100，select E/F/I/UP/B）。
- 类型注解写完整泛型参数（如 `dict[str, Any]`），兼容 Pyright strict 检查。
- 新增工具遵循 `@tool` 装饰器 + pydantic 参数模型模式，并配套单元测试。

## 敏感数据

- `erp-error-logs/` 为生产日志（含用户敏感信息），已在 .gitignore，禁止入库。
- `.env` 含 API Key，禁止入库。
