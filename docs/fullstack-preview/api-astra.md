# 入口和兼容性

工具目录运行 `./Project.command --repo "/path/to/repo" --stack .`。仓库内子项目使用 `--stack apps/web`。使用事先检查并安装好的 npm 依赖。配置导出 Vite ESM 对象，后端默认导出接收一个 Web Request、返回 JSON Response 的函数。前端使用 `import.meta.env.BASE_URL + "api/items"`。详见[增量协议](../03-specs/api/fullstack-preview-api-astra.md)。
