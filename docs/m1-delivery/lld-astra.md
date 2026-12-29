# LLD · 一次交付的状态与一致性

本页描述 [M1 基线](spec-astra.md) 的全栈发现路径。精确动作以 [ProjectLab._actions](../../tools/charades-lab/project.py) 返回值为准。语音会话、任务阶段和预览版本是三个维度。正在收音不一定进入任务的 `LISTENING` 阶段。

| 进入条件 | 调用与约束 | 结果 |
| --- | --- | --- |
| 可信项目通过预检 | [stack_start.py](../../tools/charades-lab/stack_start.py) 核启动声明，[stack_discovery.py](../../tools/charades-lab/stack_discovery.py) 关联调用方与路由 | `IDLE`。冲突或无法证明入口则停止发现 |
| 空选区定位或继续澄清 | `ProjectLab._run` 调用 [locate](../../tools/charades-lab/locator.py) 与 clarifier，`_card` 检查绑定范围和字段 | `SPEC_DRAFTING` 后发布可核对卡片，或退回原阶段。`AWAITING_APPROVAL` 下有 question 仍不能批准 |
| 核准无追问的当前卡 | `_source` 首次创建并启动任务，后续轮读当前版本。`edit` 与 `candidate_view` 形成候选 | `EXECUTING → AWAITING_RUN`。候选留在内存，批准编码不放行联调 |
| 运行批准仍有效 | 复核工作区和候选基线，`_prepare` 准备运行时，`Task.apply` 负责受控写入及发布 | `RUNNING_PREVIEW → PREVIEW_ALIGN`。展示新版本、累计 Diff 和本代响应 |
| 继续修改或回退 | 草拟改动须重新审批。`resume` 放弃未应用反馈，`undo` 恢复上一成功快照，`discard` 在安全时丢弃整个任务 | 只对可用动作开放。撤销反馈与删除任务范围不同 |
| 核准当前预览 | `_finish` 先停止预览，`Task.commit` 校验并提交，返回提交标识 | `COMMITTED`。预览消失、音轨结束均不能独立证明成功 |

## 关键不变量

- `revision` 防止旧命令作用于新状态，`iteration` 标识已发布的预览轮次。`_milestone` 的进度变化不应推进审批版本。静态关联与按代次清空的实际观测不得混用。
- `Room.confirm` 在消费前检查会话、范围、版本、轮次、动作和一次性凭据。先作废再派发，不持有 Room 锁运行 Git。并发重复消费只允许一次。完整时限和无效化条件见[审批 LLD](../hands-free/lld-astra.md)。
- `_checkpoint` 在耗时操作及发布边界检查取消。停止后台任务保留现场供核对。工作区漂移、服务失联或发布结果不确定时，以可用动作和保护状态为准，不强行清理。
- `Task.commit` 对比暂存 blob、树与已预览 Diff，用原基线作父提交。`update-ref` 事务同时验证源 ref 和更新任务 ref。`_finish` 异常转 `FAILED` 并保留现场。网络回执丢失时先只读查当前状态与 Git，不能盲重试。
- 本轮不新增数据库或迁移。对话、临时确认和候选受进程生命周期限制。Git 提交与保留的任务目录可在进程结束后独立核验。
