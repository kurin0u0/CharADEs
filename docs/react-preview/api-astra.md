# 入口与兼容

使用 `./Project.command --repo "/path/to/repo" --vite .` 指定仓库根应用，子目录应用改用 `--vite examples/checklist`。省略 --vite 保留原静态策略。--no-open 仍可用于本机测试。运行时依赖由使用者事先准备，工具不执行项目的 npm 命令。见 [HTTP 增量契约](../03-specs/api/react-preview-api-astra.md)。
