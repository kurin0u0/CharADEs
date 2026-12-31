# API 影响 · 保留现有协议

本单没有新增或修改 HTTP、事件、错误码、授权、存储或 Node 管道协议。以下为[事件顺序与终态](lld-astra.md)使用的既有证据。

| 边界 | 本单如何使用 |
| --- | --- |
| [项目操作](../03-specs/api/project-voice-api-astra.md) 与[联调](../03-specs/api/joint-edit-api-astra.md) | `POST /action` 的 `stop` 只带动作与原 `revision`。不接受客户端指定候选、路径或退出结果。过期或阶段冲突按原 409 处理。受理只表示开始停止 |
| [语音控制](../03-specs/api/realtime-preview-api-astra.md) 与[独立审批](../03-specs/api/hands-free-api-astra.md) | 起声时的操作版本仍须有效。停止一轮对话与停止后台任务分开。Stop 不使用语音审批 proof，不改变编码、运行、提交的独立授权 |
| [进度](../03-specs/api/spoken-progress-api-astra.md) 与[动态预览](../03-specs/api/react-preview-api-astra.md) | `GET /state` 按任务、版本、阶段、`actions` 和预览健康度核对。`milestone` 仅作本机提示。`dev_pending` 表示已发布预览失联待核，不用它表示候选准备进度 |
| [预览控制管道](../../tools/charades-lab/vite/runner.mjs) | `stageApi` 对应 `staged/rejected`。`abortApi` 和携带 `publishApi` 的发布各自等一次 `ok`。这些值只在该串行通道内有意义，不能直接当作项目终态 |

## 断线核对

浏览器未收到 Stop 回执时只读重取当前快照。以原项目、基线、分支、worktree 及存在时的 `voice_scope` 核对任务，结合操作前版本、可证的状态变化和当前可用动作判断。锁内清退可能推迟读取。若身份变化、读取失败、状态倒退或无法确认操作归属，保留未知，不自动重派、发布、恢复或丢弃。刷新后只说明当前状态，不能重建已丢失的授权或退出时延。

[页面](../../tools/charades-lab/project.js)在已有预览的 `RUNNING_PREVIEW` 发出 Stop 时记住原快照。直到核对出终态，每次轮询和手动重读都必须匹配原任务身份、版本、轮次和[终态动作](lld-astra.md#终态和可用动作)。

- `R+1` 可以是旧轮次无动作的 `STOPPING`，也可能是发布先完成的相邻版本 `PREVIEW_ALIGN` 或本轮失败。已看见 `STOPPING` 后，同版本不能改判为发布或失败。
- 可以直接读到 `R+2` 的终态。旧轮次不变，`CANCELLED` 仅有 resume 和 discard，`FAILED` 冻结或仅可丢弃。
- 已知旧 `dev_url` 时，[动态预览](../03-specs/api/react-preview-api-astra.md)的健康版本必须保留原地址，包括可恢复失败和取消。等待服务退出时允许无地址、无动作的 `dev_pending`。冻结或仅可丢弃的失败仍须清空地址。
- 发布先完成时，以本轮 `RUNNING_PREVIEW` 的 `milestone` 或本页同任务启动的 `run`、`undo` 核对轮次方向。已知方向必须相符，未知方向允许相邻两版。进度只能收窄可接受的结果，不能证明发布成功。
- `PREVIEW_ALIGN` 的轮次若减少一版，唯一快照已消耗，`actions` 不得再含 `undo`。正常前进仍可保留回退动作。
- 证据不足时停用写操作，只允许重读。整页重载后只能说明当前任务状态。

[ADR 0018](../adr/0018-read-only-reconciliation-astra.md) 的提交核对保持原样。HTTP 200、丢失预览或设备停止也不能证明进程已退出。只读快照不能补救服务端未确认的管道交换。
