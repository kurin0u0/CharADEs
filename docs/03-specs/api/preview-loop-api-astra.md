# 项目口述 HTTP 增量契约

沿用 [project-voice](project-voice-api-astra.md) 的 Host、Origin、Token、PCM、JSON 严格解析和冲突规则。POST /action 在项目入口上限 2048 字节。仅 select 允许附加一个字段 file（原字符串）或 files（字符串数组），不得同时出现。只允许 1–4 个不同的候选，最多一个 HTML。GET /state 保留 files 候选与 file 首项，新增 selected 数组、iteration 成功次数、preview 静态预览文本（不可用时空串）。diff 始终相对基线。preview 仅可交给无授权 sandbox 容器。每次动作都需当前 revision。

首版沿用[原迁移表](../../project-voice/lld-astra.md#操作和阶段)。已有成功预览时以下规则优先，其余拒绝并返回 409。只读刷新不推进版本。音频仍仅作用于 LISTENING。

| 起点 | 动作 | 结果 |
| --- | --- | --- |
| PREVIEW_ALIGN | listen | 进入 LISTENING，固定范围并撤销提交资格 |
| LISTENING | cancel 或 /speech | 取消、空白或解码失败回到不可提交的 IDLE，成功到 TRANSCRIBED |
| IDLE、TRANSCRIBED、AWAITING_APPROVAL | listen | 重新录音，保留修订上下文 |
| TRANSCRIBED | draft | SPEC_DRAFTING → AWAITING_APPROVAL，追问不可批准 |
| AWAITING_APPROVAL | approve | 无追问才可 EXECUTING，复用 worktree，成功刷新 PREVIEW_ALIGN 并递增 iteration |
| SPEC_DRAFTING、EXECUTING | stop | STOPPING → CANCELLED。错误进入 FAILED，未知现场冻结 |
| IDLE、TRANSCRIBED、AWAITING_APPROVAL、可恢复的 FAILED 或 CANCELLED | resume | 复核现场，撤销未应用反馈，恢复上次成功 PREVIEW_ALIGN，不调用模型 |
| PREVIEW_ALIGN | commit | 复核最终累计版本，一次进入 COMMITTED |
| PREVIEW_ALIGN、可清理的 FAILED 或 CANCELLED | discard | 整单回到基线并进入 ROLLED_BACK，不允许只删除一部分 |
| COMMITTED、ROLLED_BACK | reset | 同范围新任务，清空轮次和预览，不动已提交的成果 |

存在未完任务时禁止 select 或 reset。运行和录音过程中仅允许表中对应动作，迟到解码不能覆盖新状态，解码未释放前不得发起新录音。停止或取消不会提交。提交、丢弃的结果不明时只读恢复，禁止重放。

## 冻结优先

以下判定高于表中所有迁移。过期或不合法的请求仍为 409，不改变当前状态。已接受的动作在处理时失败才按以下规则改变状态并推进 revision。

- 可恢复指 iteration ≥ 1、上次成功的卡片和 Diff 完整、无在途操作、进程退出已确认且任务允许核验。resume 必须再次核对源 HEAD、原分支干净状态、任务分支、目录清单、index、文件字节和累计 Diff，全部与上次成功预览一致才能恢复 PREVIEW_ALIGN。
- 可清理指进程已确认退出且 Task.can_discard 为真。discard 时仍须复核全部归属及内容，不能只相信快照中的标志。无任务且确认退出的失败可以 reset。
- 检出外部变更、无法证实现场归属、回滚未确认、进程退出未确认或已接受的 resume、commit、discard 失败，统一进入冻结 FAILED，推进 revision，保留提示和可用位置，actions 为空且 can_discard 为假。不能再通过 resume、reset 或重试获得写权限。网络回执丢失只 GET /state，不把已完成的提交重新执行。

## 预览响应

项目入口与 preview 使用同一个独立的随机样式 nonce，父页允许该 nonce 的样式，子页 CSP 只允许带该 nonce 的样式。其他入口保持不变。见 [LLD](../../preview-loop/lld-astra.md#预览策略)。
