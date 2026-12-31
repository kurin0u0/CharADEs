# 测试设计 · 把 Stop 放在回执到达之前

## 已有证据和缺口

基线 `2068eef` 的 [run 测试](../../tools/charades-lab/test_joint_edit.py) 和 [undo 测试](../../tools/charades-lab/test_realtime_rollback.py) 在 `prepare` 返回后暂停，或读完整条真回执后替换为异常值。尚需控制回执**到达之前**的顺序。[Vite._control](../../tools/charades-lab/project_vite.py) 为每次交换使用 8 秒上限。由此不能断言实际超时，亦不能证明符合 2 秒目标。[历史 356 ms](../spoken-progress/ac-astra.md) 只测到 UI 确认。

## 测试装置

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

2026-12-31，#92 使用 macOS、Python 3.13、Node 25.7 和临时 Git 项目，模型及语音均用替身。对照 [#92 记录的基线](https://github.com/kurin0u0/CharADEs/issues/92) `361bb56`，先在 `6103170` 重现原 10 个失败，再用同样的隔离探针重跑全部 62 例。以下分母按故障输入与方向计数，来自本机演练。CI 固定回归及额外验证另计。

| 组 | 修复前通过 | 修复后通过 | 输入和终态 |
| --- | ---: | ---: | --- |
| T1 | 2/2 | 2/2 | run、undo 各一次。发送前观察取消，零 stage、abort 和 apply |
| T2 | 6/6 | 6/6 | 两方向各三例。以在途 PATCH 保持 busy，受理 Stop 后 rejected 无撤销，无 Stop 时为可恢复 FAILED。staged 后只撤销一次 |
| T3 | 2/2 | 2/2 | 两方向扣住 abort 回复。切换期间一次 503，确认前仍在 STOPPING，确认后 CANCELLED，恢复可读第 2 版 |
| T4 | 20/20 | 20/20 | 两方向 × stage、abort × 半写中断、模拟 EOF、错行、模拟退出未知、丢末字节触发真实超时。全部 FAILED、无入口、无动作、无写入，任务仍在。测试端保留的管道副本读出 12 条原始正确回执，应用未复用。4 例退出未知由替身注入，测试进程组最终均已回收 |
| T5 | 8/14 | 14/14 | 两方向各七例。正常发布、部分写入失败有无 Stop 对照、丢发布回执、模拟退出未知时进程已退或仍存活、发布后最终核验失败。原先两例误报取消，另四例错误受理。修复后部分写入恢复并清退才允许 resume，发布不明均冻结，退出未知未写回 |
| T6 | 9/13 | 13/13 | 两方向 × 源码、锁文件 × 发布前、停止前、显式恢复前。原先停止前漂移的四例先报 CANCELLED，现均冻结。另一次仅旧服务丢失，已确认整组退出，仅允许 discard |
| T7 | 3/3 | 3/3 | 两方向真实 loopback HTTP 同 R 竞争、丢首个成功回执和一次 GET，恢复只读。另用隔离 JS 函数校验旧快照和迟到口令。跨任务的浏览器回归另列 |
| T8 | 2/2 | 2/2 | 两轮联调与仅前端对照。轮次 1→2→2→1，观测代次 1→2→2→3，同 URL 重新核对实际 API 和快照。首版及仅前端均未切换 API worker |

### T9 计时

同机 monotonic clock，单位 ms。第一列时长截至锁内置取消标志，后两列从该标志起算。终态取 worker join 后首次读取的上界。真实候选的确认点是 Node 等待 worker 退出后发出的独立 abort 回执。

| 样本，各 1 次 | 请求至受理 | 受理至确认 | 受理至终态可读 | 结论 |
| --- | ---: | ---: | ---: | --- |
| 正常 Node worker | 0.024 | 12.368 | 174.821 | 达标，清退后还需复核现场 |
| 候选启动注入 2200 ms 延迟 | 0.020 | 2218.114 | 2405.858 | 超过目标，回执仍有效，最终 CANCELLED |
| 受控 CLI 进程组，SIGTERM | 0.035 | 45.086 | 45.220 | 确认整组退出 |
| 受控 CLI 进程组，忽略 SIGTERM | 0.034 | 594.259 | 594.739 | SIGKILL 后整组消失，单列强杀 |
| 模拟进程组探测无权限 | 0.024 | 未知 | 0.663 | FAILED，冻结 |

模拟时钟单独验证 1300 + 699、700、701 的总时长，1999、2000 达标，2001 超时。T4 的 4 次真实交换超时从受理到冻结约 8019 ms，未收到清退确认。两组实际 CLI 替身均为独立单进程组，另用组探测确认无残留。联调及 CLI 替身均为 `tokens=null`，未测订阅 CLI、真实用量或设备。单样本不代表延迟分布。

### 固定回归与补充验证

在 `tools/charades-lab/` 安装锁定的 Vite 依赖后，[CI](../../.github/workflows/ci.yml) 直接运行以下入口。T5 以测试锁停在异常退锁处，T6 在清退期间替换文件。修复前两组共 8 个子例失败。T2–T4 在实际管道读回执之前拦截，核对命令次数、终态和写入。

T7 隔离 Chrome 先复现丢失 Stop 回执后误开放另一任务的恢复操作。补测覆盖首次 GET 失败后手动核对、先读到 STOPPING 再替换 worktree 或 voice_scope、版本倒退或跳跃、复用受理版本冒充取消或发布、取消却允许提交。每次只发一次 Stop。另以发布先完成的回退、跳过 STOPPING 直接读到有效取消为对照。

04 补充的起声竞争另计。在 `f80f93f` 上，用隔离 Chrome、真实 `dialogueVad`、合成 PCM 和模拟识别回执复现。第 3 个 20 ms 有声窗口形成候选，轮询切换到另一个允许 Stop 的版本，再送 9 个有声窗口和 26 个静音窗口。修复前旧口令向新版本发出 1 次 Stop，修复后 0 次。另测跨版本普通问答、误起声丢弃和新版本独立说出的 Stop，最后一条只发 1 次。既有语音审批双轮校验另跑 `hands_free_check.cjs` 及其 `--discover` 模式。

```sh
python3 -B -m unittest -v test_joint_edit test_realtime_rollback
NODE_PATH="$PWD/vite/node_modules" node vite_flow_check.cjs --joint
NODE_PATH="$PWD/vite/node_modules" node spoken_progress_check.cjs
```

另在真实 loopback 服务扣住回执。stage 等待时 GET 读到 STOPPING、无动作。abort 持锁时 GET 在约 5 秒超时，放行后 GET 读到 CANCELLED。全程 1 次 Stop POST、3 次 GET。此故障注入超过 2 秒，不能计作达标。未改变原有管道超时或提前承诺退出。
