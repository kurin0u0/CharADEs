# 本地执行闭环 · LLD

## 状态与并发

`Lab` 持有临时根目录、source、base OID、index 快照、revision、step、慢任务开关、任务分支、取消信号、事件序列与 worker。用一把锁串行处理控制动作；等 CLI、读流和等待退出不占用这把锁。所有状态读取返回副本。单个进程内至多一个活动 worker，无跨进程持久化承诺。

| 状态 | 可接受动作 | 下一状态 |
| --- | --- | --- |
| AWAITING_APPROVAL | revise / approve | 修改递增版本，批准消耗当前版本并转 EXECUTING |
| EXECUTING | stop 或收到完成结果 | STOPPING、PREVIEW_ALIGN 或 FAILED |
| STOPPING | 等待确认退出 | CANCELLED 或 FAILED |
| PREVIEW_ALIGN | commit / discard | COMMITTED、ROLLED_BACK 或 FAILED |
| CANCELLED / FAILED | discard | ROLLED_BACK。归属或进程不明时拒绝 |
| COMMITTED / ROLLED_BACK | reset | 新版本 AWAITING_APPROVAL |

短句解析和确认卡在浏览器内完成，实验从待确认状态开始。状态和 revision 同时通过才允许操作。停止请求先设置取消信号，worker 在准备前后复查。结束状态以持锁时的先后顺序决定，迟到的成功事件不得覆盖已接受的停止。每轮事件只记录序号、类型、毫秒和固定说明，轮询取全量快照，避免网络重连重复执行。

## 正常路径

1. `Lab.action` 校验字段和类型，核对 main 的完整 OID、分支名、文件状态与 index。服务端生成路径与分支，`git worktree add -b` 固定到批准时的 OID，创建后复查。使用独立环境并关闭 Git hooks。
2. `codex_turn` 临时设置 HOME 和 CODEX_HOME，显式指定 cwd，从 stdin 发送 JSON。脚本服务只处理包含该 Spec 的请求。命令只允许对已知文件做固定的整数替换。未确认的动作不能到达 adapter。
3. `verify_turn` 检查完整 JSONL、子命令状态和进程结果。检查 worktree 所属分支、改动集合、文件精确内容、执行位，独立运行 Python 行为测试。预览展示真实 unified diff。提交前再次核对内容和 Diff，拒绝外部变化。
4. 只有本轮已登记的临时资源才可清理。删除任务引用时比较旧 OID。其他分支和 source 不做清理。提交成功后该分支保留至实验进程退出。

## 异常与可观测性

停止时先尝试终止独立进程组，超时再升级，回收后才报告已停止。不确知进程状态时禁止清理或自动重派。仅显示 fixture 返回的 Token 用量，缺失为未知。进度不透传 stderr、路径、提示词或账号。错误映射见 [HTTP 契约](../03-specs/api/local-loop-api-astra.md)。

媒体自检的画面缩小后在内存中计算相邻帧像素变化，音量用 Web Audio 计算。停止递增请求代数并关闭 tracks，迟到的授权结果立即释放。播报只选本机语音。检测到插话就取消播报队列，不向执行线程发 Stop。
