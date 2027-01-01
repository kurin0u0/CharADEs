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

## 编码阶段的只读核对

[#96](spec-astra.md#编码期间的-stop) 不新增入口参数到项目 HTTP API。`stop` 仍只带动作和整数 `revision`。丢失回执、409、读取失败后，轮询及手动重查只发 `GET /state`。从原 `EXECUTING` 的 R 持续核对身份、范围、轮次、动作、地址和已有的阶段记录，先核对再替换页面或加载预览。

| 观察 | 可采信的边界 |
| --- | --- |
| R 仍在编码，或 R+1 为 `STOPPING` | 前者未证明受理，后者无动作。继续只读。见过 `STOPPING` 后不再接受 R 或将同一 R+1 改判为其他阶段 |
| 未见受理，R+1 已完成 | 只接受原路径可达的结果。联调 `AWAITING_RUN` 保持 V 且仅有 `run/reject`，直接 `PREVIEW_ALIGN` 前进一版，或本轮 `FAILED`。未证明 Stop 成功，不代替用户批准 |
| R+2 同一轮的 `CANCELLED` 或 `FAILED` | 必须仍为 V，符合[工作树与动作表](lld-astra.md#编码后的工作树)。跳过中间态时核对原 `events`、`usage` 前缀延续、本轮受理与收尾顺序、恰好一条新增的 `EXECUTING` 记录。若无法排除候选被另行拒绝等其他路径，不能推断停止 |

已有的 `repo/base/branch/worktree`、选区与存在时的 `voice_scope` 不得漂移。首轮 `_source` 可能在同一 R 从空绑定任务，只有可归属的同轮绑定才可沿用，不能在断线后直接认领陌生目录。健康旧预览的地址须保留，冻结或服务丢失允许清空。沿用 `dev_pending` 无动作等待和语音起声版本检查。证据矛盾、缺失、跨轮或服务重启无法关联时，仅允许重读，不补发写请求。页面不能从进度、耗时或用量反推出退出证明。

[project.js](../../tools/charades-lab/project.js) 的 `matchesExecutionStop` 先按已知分支和工作树绑定，再逐项比较事件、用量前缀、终态动作和原预览。核对期间即使再次读到 R 也不恢复写操作。服务重启后无法证明原调用归属时保持未知。测试注入响应只用于检验客户端，服务器独立执行版本和工作树检查。

## 编码用量

本机 `Execution.report()` 提供 `request_tokens`、`cli_tokens`、`requests_complete`、`tokens`、`reason` 和计时。订阅模式请求明细不可见，返回 `null`。取消前后已归属的用量可能只出现在单项观测中。整轮是否完整要到 `seal()` 时判断。该记录不经 `GET /state` 传输，不保存模型正文。

[项目协议](../03-specs/api/project-voice-api-astra.md) 的 `usage` 保持每阶段一条。`stage=EXECUTING` 的 `elapsed_ms` 仍为阶段耗时。`tokens` 仅含完整可信的一对 `input_tokens`、`output_tokens`，否则为 `null`。下列细分供本机验收，均不新增线上字段、日志正文或存储格式。

1. 每次调用独立记录已准入请求及其顺序。请求级取同一 Responses 流中 `response.completed` 的 `response.usage`，轮次级取同一 CLI stdout JSONL 的 `turn.completed.usage`。每项及累计值须为 0 到 `Number.MAX_SAFE_INTEGER` 的整数，拒绝布尔值、缺项、负数、溢出、重复键或破损帧。缓存输入、推理明细均不再叠加。模型明报的有效 0 与缺失要分开。
2. stdin 写入、stdout 解析和 stderr 排空不能阻塞取消。设定有界缓冲及清退读取期限，仅采信本次调用内完整且可归属的事件。逐请求、逐轮去重，相同来源同一末帧重复只观察一次，冲突则该项未知。不同请求即使用量相同也分别记。禁止将轮次总量和请求之和再次相加，禁止将 stderr、字符估算或 fixture 常量当实耗。
3. 本机路径须至少有一个已归属请求，请求集已封闭、每个请求终态完整、CLI 唯一轮次正常完结且两侧同口径总数一致，才能给出整轮合计。正常完结要求完整有序的 CLI 回执、自然成功退出和无遗留进程，不能由取消信号后读到的单个末帧推定。订阅路径看不到上游请求，保留原合法 CLI 单轮计量，明确请求侧不可见，不宣称已验证上游。完整用量不因后续编辑校验失败或交付前 Stop 而丢失。
4. 取消中只读到末帧而 CLI 未正常完结、缺任一必需统计、流截断或两侧冲突，合计均为 `unknown`。分来源列出已核实的输入与输出、覆盖请求数、缺失或冲突原因。未知部分不补零，不把部分观测称为总量。封存后迟到帧和其他调用的帧不得补账。计量去重绝不放宽 [json_receipt](../../tools/charades-lab/spoken.py) 对成功结果的单轮、无工具及结构要求。

**唯一终帧是完整合计的必要条件。** 同一 CLI 轮次出现第二个 `turn.completed`，或同一上游请求出现第二个 `response.completed`，即使数值完全相同、另一侧完整且退出码为 0，本轮 `usage.tokens` 均为 `null`。一致的重复只在分来源观测中保留一份，矛盾的来源项记未知。不同请求各有一个合法末帧且数值碰巧相等时，仍按不同请求计入。以上判据针对封存前已收到的帧。

**完成证据必须自洽。** JSON 任意层的重复键、裸 `NaN`、`±Infinity` 和解析后非有限的浮点数都使该帧无效。CLI 已开始的 item 必须按同一 ID 和 type 结束。CLI 和 Responses 终帧若提供 `status`，须为 `completed`。`error` 与 `incomplete_details` 只允许缺省或 `null`，也不能声明 `incomplete=true`。同一轮次或请求的显式身份不能冲突。失败或矛盾的回执不能交付或计完整用量。合法回执若仅缺少安全整数用量，仍按原规则校验编辑。内层编辑 JSON 非法时拒绝编辑，外层独立核实的模型用量仍保留。
