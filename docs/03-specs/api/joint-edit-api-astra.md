# 前后端联调增量协议

沿用[全栈预览](fullstack-preview-api-astra.md)。仅显式 --edit-api 增加后端候选，必须与 --stack 同用。GET /state 给出 api_entry、候选和阶段。候选确认阶段为 AWAITING_RUN。POST /action 使用 action 为 run 或 reject，沿用整数 revision 与控制台令牌。禁止附加源码和命令。成功运行后回到 PREVIEW_ALIGN。候选 Diff 和相对 HEAD 的累计 Diff 分开。

拆分布局仅支持 npm lockfile v3、仓库根安装的直接依赖和两个明确的工作区。只使用固定 React 预览配置，忽略项目插件、代理和脚本。可对接 Hono RPC 及无须转译运行时特性的 TypeScript 后端。预览的 API 使用随机前缀和同源策略，沿用 64 KiB JSON 和 worker 超时。仅联调模式增加 PATCH 和 DELETE，PATCH 与 POST 同规则，DELETE 要求同源且无正文，允许 204 空响应。模型不得引入外部请求、凭据、持久化或子进程。
