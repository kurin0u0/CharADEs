# API 影响 · M2.1

本节点无新增或修改的 HTTP、事件或存储契约。[项目操作](../03-specs/api/project-voice-api-astra.md)、[语音批准](../03-specs/api/hands-free-api-astra.md)和[预览](../03-specs/api/react-preview-api-astra.md)保持原约定。

| 原有请求 | 本节点用途 |
| --- | --- |
| `POST /action` | 用户主动点击提交的原入口。不能作为语音失败时的备用重发 |
| `POST /realtime/confirm` | 当前会话的单次授权消费。`confirmed` 仅代表取得消费所需的凭据 |
| `GET /state` | 只读检查当前项目终态、版本、任务身份、提交标识、Diff 和预览地址。不导出完整响应 |

409、响应超时、无效响应与断线均不构成提交成功。HTTP 200 也可能包含 `FAILED`。新提示只显示业务结果，不输出临时凭据、原始异常或绝对路径。
