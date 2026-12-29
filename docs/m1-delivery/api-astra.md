# API 导航 · 从本机请求核对交付

本次补档无新增 API、schema、事件、错误码或存储迁移。以下为既有接口的阅读顺序，字段约束按对应节点 HTTP 契约执行。所有操作仍受本机来源、权限、阶段和版本检查。

| 接口 | 读写语义 | 权威契约 |
| --- | --- | --- |
| `GET /state` | 读取 `phase`、`revision`、`actions`、`selected`、`spec`、`iteration`、`discovery`、`commit` 等。响应可能含源码、路径和口述，不能整包存档 | [项目](../03-specs/api/project-voice-api-astra.md) · [发现](../03-specs/api/stack-discovery-api-astra.md) |
| `POST /action` | `locate` 与 `clarify` 更新范围和卡片。人工操作按服务端允许动作执行 | [澄清](../03-specs/api/spec-conversation-api-astra.md) · [联调](../03-specs/api/joint-edit-api-astra.md) |
| `POST /realtime/open`、`/realtime/turn` | 纯语音本机会话另行授权，完整短句才有资格触发审批。`challenge` 和 `confirmed` 属对话控制阶段 | [会话](../03-specs/api/spoken-progress-api-astra.md) · [字幕](../03-specs/api/stream-notes-api-astra.md) |
| `POST /realtime/confirm` | 消费有效凭据，按 `approve`、`run`、`commit` 分别派发。需核对返回的项目阶段。只看到 `confirmed` 不能判为已提交 | [语音确认](../03-specs/api/hands-free-api-astra.md) · [实现](../../tools/charades-lab/realtime.py) |
| 预览中的项目 API | 匹配本版方法与模板，保留最近响应状态。和驾驶舱控制接口分开判断 | [运行时](../03-specs/api/fullstack-preview-api-astra.md) · [观测协议](../stack-discovery/lld-astra.md) |

语音确认协议区分格式错误 400、权限校验失败 403、版本或凭据失效 409。项目业务也可能返回 409，排查时先区分通道。控制请求超时先核[状态和 Git](../05-delivery/m1-runbook-astra.md)，不得重放凭据。
