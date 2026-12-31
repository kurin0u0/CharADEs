# 测试设计 · 把 Stop 放在回执到达之前

## 已有证据和缺口

基线 `2068eef` 的 [run 测试](../../tools/charades-lab/test_joint_edit.py) 和 [undo 测试](../../tools/charades-lab/test_realtime_rollback.py) 在 `prepare` 返回后暂停，或读完整条真回执后替换为异常值。尚需控制回执**到达之前**的顺序。[Vite._control](../../tools/charades-lab/project_vite.py) 为每次交换使用 8 秒上限。由此不能断言实际超时，亦不能证明符合 2 秒目标。[历史 356 ms](../spoken-progress/ac-astra.md) 只测到 UI 确认。

## 后续实施单的测试装置

1. 用隔离的临时 Git fixture、合成源码和模型替身准备可辨认的第 1、2 版。两版分别有不同的页面、API 返回值、Spec 与累计 Diff。每例从独立的第 2 版开始，分别批准第 3 版 `run` 和确认第 1 版 `undo`，两者都改 API。各用例结束时先核验，再按原权限清理测试资源。
2. 在现有 `_exchange` 边界使用可控管道和 barrier，区分请求写入、Node 完成、回执可读三个时刻。在发布锁内外各设一个同步点。先到达指定点才发 Stop，观察受理或等待，再放行。用有界等待和失败时释放 barrier 防止测试挂死。禁止靠固定 sleep 猜测竞态。
3. 测试进程独立记录操作顺序、回执种类、调用次数、资源是否退出和时间。对照真实 Git 字节、ref、index、实际 API 探针和状态快照。替身负责确定顺序，真实 Node worker 和独立进程组另证回收。不改产品协议，不保存请求正文、原始快照、路径、审批凭据或媒体。

## 最小回归矩阵

| 用例 | 注入点与操作 | 独立断言 |
| --- | --- | --- |
| T1 | 在发送准备命令前受理 Stop 并使准备方观察到取消 | 无 stage、abort、apply 或 publish。临时工作已退出后为 `CANCELLED`。旧版健康，任务与源树未变 |
| T2 | 已写入 stage，拦住回执，受理 Stop 后分别给 `rejected`、`staged`。再做无 Stop 的 busy 拒绝对照 | 未读完不发 abort。拒绝时零 abort，已准备时恰好一次 abort，均无发布。可信清退后为 `CANCELLED`。无 Stop 的拒绝为可恢复 `FAILED` |
| T3 | 已收到 `staged`，发布前受理 Stop。延迟 abort 回复，待候选退出再给对应 `ok` | 验证清退前未发出完成信号，禁止交错写入。旧 worker 未被替换，503 不重试。清退后仅 `resume/discard`。显式恢复后探针读到第 2 版 |
| T4 | 分别在 stage 和 abort 注入半写后无法继续、EOF、超时、错行。冻结后送迟到的正确回执。另模拟退出未知 | `FAILED`、无动作、无预览入口。原通道不复用，不重试失败的交换、不自动恢复或删除。退出未知时不覆盖磁盘字节 |
| T5 | 先进入发布临界区，再让旧 R 的 Stop 到达。分别正常发布、调用发布前部分写入失败、丢发布回执、发布后退出未知。异常组用测试锁让 Stop 恰在释放锁和异常处理重新加锁之间竞争 | 旧 Stop 均不得受理。成功时一次发布、新版本生效。部分写入已验证恢复且候选清退、旧版可信时为可恢复 `FAILED`。发布不明时冻结，未确认退出不写回。均不得误报取消 |
| T6 | 在准备后更改受控文件或替换依赖清单，再尝试发布或恢复。另让旧服务单独退出 | 复核发现漂移即冻结，不覆盖外部改动。仅服务丢失、无未决操作且退出和现场均可证时，终态仅允许 `discard` |
| T7 | 两个同 R 的 Stop 竞争。丢首个响应，阻断再恢复 GET。注入旧进度、切任务、同 URL 回退后迟到的旧口令与快照 | 最多一次受理，重复或过期操作拒绝。恢复只发 GET，不补发 POST。未核实时不宣称成功。进度不改变 R，不覆盖新终态，不沿用旧审批 |
| T8 | 取消 `undo` 后显式 `resume`，以新版本重新确认回退。对照首版启动、仅前端更新 | 第 2 版的源码、Spec、Diff、API 先恢复一致。成功回退后均对应第 1 版，`revision` 增、快照耗尽、请求观测按代清空。两组对照均无 stage/abort |
| T9 | 用可控时钟对照总耗时 1999、2000、2001 ms，含 stage 与 abort 分摊时间。另用真实 worker、可控 CLI 子进程分别正常退出、需强杀、无法确认 | 前两组在证据齐全时达标，第三组超时。按[计量规则](ac-astra.md)核对退出方式、进程组、可空用量与保留现场。不得以 mock 时间声称实机达标 |

T1–T6 的联调用例扩展到上述两组 Python 测试和 [Vite 进程测试](../../tools/charades-lab/test_vite_process.py)。T7 复用 [HTTP](../../tools/charades-lab/test_project_http.py)、[实时会话](../../tools/charades-lab/test_realtime.py) 与[隔离浏览器](../../tools/charades-lab/vite_flow_check.cjs) 的注入点。T8 核对 [Git](../../tools/charades-lab/test_project_git.py) 与 [API worker](../../tools/charades-lab/vite/stack_api.test.mjs)。T9 另对照 [provider 测试](../../tools/charades-lab/test_provider.py)。

## 执行与记录

本单只做文档检查。后续先在未修订的基线上执行新断言，保留通过项和真实失败点。按用例、方向、输入类型分别记录总数、失败、超时、未知、终态和残留资源。Owner 另在新的可信副本核对停止、恢复和实际交互。已有真人任务、私人数据、付费 API 和设备权限均不作为测试依赖。
