# 前后端联调增量协议

沿用[全栈预览](fullstack-preview-api-astra.md)。仅显式 --edit-api 增加后端候选，必须与 --stack 同用。GET /state 给出 api_entry、候选和阶段。候选确认阶段为 AWAITING_RUN。POST /action 使用 action 为 run 或 reject，沿用整数 revision 与控制台令牌。禁止附加源码和命令。成功运行后回到 PREVIEW_ALIGN。候选 Diff 和相对 HEAD 的累计 Diff 分开。

拆分布局仅支持 npm lockfile v3、仓库根安装的直接依赖和两个明确的工作区。只使用固定 React 预览配置，忽略项目插件、代理和脚本。可对接 Hono RPC 及无须转译运行时特性的 TypeScript 后端。预览的 API 使用随机前缀和同源策略，沿用 64 KiB JSON 和 worker 超时。仅联调模式增加 PATCH 和 DELETE，PATCH 与 POST 同规则，DELETE 要求同源且无正文，允许 204 空响应。模型不得引入外部请求、凭据、持久化或子进程。

## 联调状态转换

选区包含前后端，单轮可只改其中一端。任何联调候选都要单独确认。除 AWAITING_RUN 外不返回待运行候选。旧 revision 和不合法动作不改变当前状态。

| 动作或条件 | 结果 |
| --- | --- |
| approve 且模型生成有效候选 | EXECUTING → AWAITING_RUN，禁止 commit |
| reject | 清掉候选，进入 CANCELLED。首轮可 discard，有上版时还可 resume |
| run | 立即消费候选，进入 RUNNING_PREVIEW，不重复调用模型。完成后 PREVIEW_ALIGN |
| 停止或准备失败 | 取消进入 CANCELLED，明确失败进入 FAILED，清空候选，回收已启动的候选服务。首轮可丢弃任务，有上版时还可恢复 |
| 复核发现外部改动，或无法确认退出及发布结果 | FAILED，清空候选并冻结，保留现场，禁用写操作 |
| 旧服务丢失 | FAILED，清除候选，禁止恢复或提交。仅现场可信时可丢弃 |
