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

01 和 04 提示的矛盾快照另计。在 `fe45305` 用隔离页面丢掉 Stop 回执，随后注入同身份 GET。运行和回退各测可恢复失败、取消及发布完成三种结果，各换成另一条合法 loopback 地址或清空地址，共 12 例。再分别用本机进度、本页明确发起的操作确定方向，各注入两种反向轮次，共 4 例。修复前误收 16/16，修复后 0/16。两个地址均由 fixture 拦截，修复后替换地址零加载。每例只发一次 Stop，手动重读一致快照后核对预期动作。另验方向未知时两个相邻版本、失联待核后仅可丢弃，以及冻结无动作。这些输入用于验证客户端拒收矛盾证据，未观察到正常服务返回此类快照，未实际触发错误提交。

T7 与 T8 交叉验证。原首版 fixture 的动作只有 `listen`、`commit`、`discard`。在 `1791ddc` 模拟本机实时模式，对 V2→V1、V3→V2 分别丢失 Stop 回执或返回 409，随后 GET 在成功回退的动作中额外加入 `undo`。4/4 误收，V1 可提示恢复第 0 版。修复后 4/4 拒收，手动重读正常结果后恢复提交入口，未再提供回退。前进发布仍允许 `undo`。每例只发一次 Stop，未确认第二次回退。未观察到真实服务产生该矛盾动作。

04 补充的起声竞争另计。在 `f80f93f` 上，用隔离 Chrome、真实 `dialogueVad`、合成 PCM 和模拟识别回执复现。第 3 个 20 ms 有声窗口形成候选，轮询切换到另一个允许 Stop 的版本，再送 9 个有声窗口和 26 个静音窗口。修复前旧口令向新版本发出 1 次 Stop，修复后 0 次。另测跨版本普通问答、误起声丢弃和新版本独立说出的 Stop，最后一条只发 1 次。既有语音审批双轮校验另跑 `hands_free_check.cjs` 及其 `--discover` 模式。

```sh
python3 -B -m unittest -v test_joint_edit test_realtime_rollback
NODE_PATH="$PWD/vite/node_modules" node vite_flow_check.cjs --joint
NODE_PATH="$PWD/vite/node_modules" node spoken_progress_check.cjs
```

另在真实 loopback 服务扣住回执。stage 等待时 GET 读到 STOPPING、无动作。abort 持锁时 GET 在约 5 秒超时，放行后 GET 读到 CANCELLED。全程 1 次 Stop POST、3 次 GET。此故障注入超过 2 秒，不能计作达标。未改变原有管道超时或提前承诺退出。

## 编码停止实验

### 契约前基线

[01 的三次观察](https://github.com/kurin0u0/CharADEs/issues/96#issuecomment-8249252946)基于 `bc99fc6bc5944e05e97a219b1e92b1b8738ae15b`。[StateTests](../../tools/charades-lab/test_project.py) 经 `ProjectLab.action → EXECUTING → provider.run_cli`，编辑器替换为 Python 子进程，项目操作使用 mock。每行一次，从发出 Stop 到观察到 `CANCELLED` 计时，未调用 Codex 或模型，未证明整组退出。

| 时序 | 观察耗时 | 原 `tokens` / 动作 | E3 新增判据 |
| --- | --- | --- | --- |
| 尚未输出用量 | 35 ms | `null` / `discard` | 无可核用量，不能补零 |
| 已 flush `turn.completed`，进程仍活着 | 36 ms | `null` / `discard` | 仅 CLI 观测输入 19、输出 7，整轮未知 |
| 同上且忽略 SIGTERM | 581 ms | `null` / `discard` | 保留同一观测，另证 SIGKILL 与整组退出，不计优雅达标 |

三例均拒绝旧 Stop，未 apply 或 commit。原事件序列含 `turn.started`、成功的 `command_execution` 和 `turn.completed`，正常退出经 `verify_turn` 得 19/7。只用于验证进程与计量。项目成功路径另用合法的无工具 `agent_message`，不能让前述序列通过 `json_receipt`。

### 可控顺序和故障

先在同一基线上固定失败断言，再做实现。用 barrier 控制先后，等待均有截止时间。由观察方独立记单调时刻、锁内决定、调用序号、信号、组存活、模型活动、请求数、动作次数和 Git 前后差异。真实时间与模拟时钟分栏。单次超时保留失败和证据，不能循环到通过才计数。

| ID | 设置与触发 | 断言 |
| --- | --- | --- |
| E1 | 真实任务路径，给出有效无工具编辑和完整用量。分别选直接预览、联调候选、编辑越界或为空 | 直接预览仅应用一次。候选在独立批准 `run` 前无写入。无效编辑拒绝，已证用量仍保留。均无自动提交 |
| E2 | 同一待审版本并发批准、同 R 两次 Stop、旧审批重放。注入执行线程启动失败，再分别暂停在任务创建前、创建中、模型就绪后、CLI 启动登记前后、首请求前 | 并发批准只启动一次。线程未启动则模型与 CLI 均未创建，批准只推进一次。已启动者全部被跟踪。取消后不启动下一请求。验证无任务仅重置、可信首轮仅丢弃、半建树或启动结果不明冻结 |
| E3 | 逐一重跑上表时序和正常退出对照。用管道确认 flush 和接收信号的准备状态。再将末帧放在受理后、封存前及封存后 | 对照原观察耗时，另算锁内受理至退出。按表区分部分与未知，封存后不改账。迟到末帧不能交付结果 |
| E4 | 真实 CLI 配 [scripted provider](../../tools/charades-lab/provider.py)。分别在首次请求未回、受限无害工具发出已启动信号且尚未退出、首个请求已有用量但下个请求未回时取消 | 独立确认工具及后代退出，拦住受理后的新请求。不能用第二次请求或 `completed_tool` 推断工具起点。只在隔离工具对照中开放该工具，不改变项目无工具策略 |
| E5 | 在 CLI 已正常退出但未交付、两条交付路径最终检查两侧、`apply` 抛错退锁与再次加锁之间插入 Stop | 先受理则无候选、无写入。交付先赢则旧 Stop 被拒，成功或失败均不改判。完整计量不丢失。旧 worker 迟到不能完成下一轮 |
| E6 | 组长先退、子进程关管道后存活、忽略 TERM、权限错误、模型在 CLI 退出后继续、转发线程卡住。模拟恰好 2 秒和刚超过，并另测真实超时 | 分别断言优雅、强杀、超标后证实、证明缺失及冻结。保留最后一项退出时间。未知时无清理或恢复动作，旧任务目录仍在。故障进程由隔离装置在取证后单独回收 |
| E7 | 两个独立请求各 10/5，轮次 20/10。逐项注入重复、冲突、跨轮、截断、乱序、重复键、负数、布尔、溢出、缺任一侧、真实 0、非零退出和 stderr 伪帧 | 完整对照仅 20/10。第二请求缺失时保留首个 10/5，合计未知。仅重复 CLI 末帧或仅重复首请求 SSE 末帧，各测一致和冲突，四例 `usage.tokens` 均为 `null`。一致时该来源各只留一份 20/10 或 10/5，冲突时该项未知。无效事件不能绕过成功校验。再测管道分片及大量 stderr 不阻塞停止 |
| E8 | 新建 Git 任务及有旧版的任务各测停止。分别在清退期间、展示动作后改变源基线、任务 ref、index、文件、依赖链接、累计 Diff、已应用 Spec 或服务健康 | 清退和显式操作前都复核。漂移不覆盖，失联按动作表处理。健康对照分别 `resume`、`discard`，核对旧版字节、卡片、快照、API 只读标记和源分支。丢弃独立计时 |
| E9 | 隔离 Chrome 对唯一 Stop POST 丢回执或返回 409。首次 GET 失败再手动查，跳过或先看到 `STOPPING`。注入异任务、首次绑定不明、旧版复用、额外动作、地址变化、候选另行拒绝、旧语音起声 | 按[只读核对](api-astra.md#编码阶段的只读核对)不重发、不误报、不跨轮。对照可归属的正常完成、取消、恢复、冻结。直接伪造过期操作仍由服务拒绝 |
| E10 | 隔离环境放无效占位值，模拟配置未生效、陌生连接、重定向、模型缺失、流不支持、超时及外连限制失败。另测两轮草拟、Spec fixture 缺失、错轮与编码误用草拟 schema。订阅模式仅拦截命令构造 | 两轮草拟均无推理进程，错误分流一律拒绝。失败即停，无外部探测、订阅登录、自动重试或切换。只用本机受控监听器验证拒绝。报告中不得出现测试标记、正文、原始标识或凭证 |
| E11 | 按下节独立执行真实 CLI 和本机模型 | 同一次调用关联真实推理、用量、退出与 Git 结果。未命中或缺证逐项明示 |
| E12 | 旧版 S1–S6 / T1–T9 和项目协议回归 | 保留 #94 原判据，特别是发布异常、漂移、断线、起声版本、地址、方向与回退快照耗尽，真实超标样本仍单列 |

### E11 本机独立复验

1. 固定实现 SHA、CLI 版本、模型及 runtime 校验结果。新建合成 Git 仓库和仓外任务目录，以 `Project(..., web=True)` 选择单个带唯一标记的 HTML 文件。参考[两轮测试](../../tools/charades-lab/test_project_iterations.py)的输入顺序，首轮从 `select → IDLE`、后续从同任务 `PREVIEW_ALIGN` 开始。各用当前版本 `action(listen)`，再以返回版本调用 `recognize`，注入合成样本和固定解码结果，到 `TRANSCRIBED`。`action(draft)` 经[仅用于草拟的 fixture](hld-astra.md#本机隔离)和原校验到 `AWAITING_APPROVAL`。第二轮先核对 `_current()`、V、已应用 Spec 与累计 Diff。逐轮核对新需求、选区及空追问，分别用新版本 `action(approve)` 进入 `EXECUTING`。不依赖 `local_spec`，不直接赋状态、不替换编辑器、不向 CLI 注入生成答案。
2. 每次批准后先验证仅本次私有通道可用。正常组让真实模型完成一次合法编辑，检查预期行为、独立任务分支、用量和退出。失败或无效输出照录。以一次成功预览作 V，再按上一步批准另一次编辑。新建首轮与已有 V 各测在途停止。由真实推理进度或首个真实增量触发，另以同一请求的后端活动区间覆盖 `t0` 为证。只暂停转发、收到 HTTP 请求或 CLI 仍活着均不足。无法排除已算完但仍在传输时，标记在途未证。
3. 经原 `action` 发 Stop。对齐请求、模型活动、受理、最后用量、信号、CLI 与模型进程组消失、连接关闭及项目终态。若模型抢先结束，归入完成竞争。强杀、推理是否结束无法证明或统计缺失分别记录。保留正常与取消的原始样本数，禁止将 fixture 结果并入。
4. 受理前开始观察任务与源树，覆盖收尾和终态后至少 2 秒。受控组另释放被扣住的全部回调并跨过其预定写入时刻。核对写操作计数、文件与 index 指纹、refs、累计 Diff、工作树清单及旧版只读行为，任何迟到写入即失败。观察窗不能替代退出证明。独立样本分别验证恢复后仍为 V、首轮显式丢弃、旧版任务显式丢弃，均核对无自动提交。

### 执行位置

实施单须将 E1–E3、E5–E10 的可控断言接入 [CI](../../.github/workflows/ci.yml)。状态与恢复放入 [test_project](../../tools/charades-lab/test_project.py)、[test_project_iterations](../../tools/charades-lab/test_project_iterations.py)、[test_project_git](../../tools/charades-lab/test_project_git.py)，流与进程放入 [test_provider](../../tools/charades-lab/test_provider.py)、[test_spoken](../../tools/charades-lab/test_spoken.py)，HTTP 和页面复用 [test_project_http](../../tools/charades-lab/test_project_http.py)、[spoken_progress_check](../../tools/charades-lab/spoken_progress_check.cjs) 与 [vite_flow_check](../../tools/charades-lab/vite_flow_check.cjs)。当前 CI 显式列模块，须纳入新增套件及 `test_provider.ReceiptTests`、`test_provider.ProcessTests` 并核对实际运行数。`LoopbackTests` 依赖真实 CLI，跳过不能计入覆盖。E12 复用上文 T1–T9。

CI 无设备、无模型、无账号。E4 在有真实 CLI 的隔离机用 [test_lab](../../tools/charades-lab/test_lab.py) 同类装置，CI 只跑受控替身。E11 仅显式本机执行。[交付安排](../05-delivery/codex-stop-accounting-astra.md)规定独立复验。

## 实施记录

2026-12-31 · [#103](https://github.com/kurin0u0/CharADEs/issues/103) · 基线 `79c335a`。本节记录作者本机取证。04 的独立样本、远端 CI 和 Owner 体验另计。

### 受控回归

[01 的 Chrome 注入](https://github.com/kurin0u0/CharADEs/issues/103#issuecomment-8251481404)和 [04 的旧版基线](https://github.com/kurin0u0/CharADEs/issues/103#issuecomment-8251562890)独立保留。作者在原路径复现无效编辑丢失已证计量、超安全整数被采信、启动结果不明仍交付、异常退锁后受理旧 Stop、旧 Spec 和累计 Diff 漂移仍可操作。首版 Chrome 用例在旧逻辑仅 16/45 符合，修复后 45/45，扩充后 50/50。各次重复样本不累计。

| 层 | 断言和运行位置 | 作者结果 |
| --- | --- | --- |
| E1–E3、E5、E8 | [test_project_stop](../../tools/charades-lab/test_project_stop.py) 通过真实 `ProjectLab.action` 控制批准、创建、发布、退锁、停止及恢复 | 重复或旧操作拒绝。未确认启动和丢失 Vite 句柄冻结。旧服务单独丢失仅可丢弃。漂移在展示动作前和实际操作时均复核 |
| E6、E7 | [test_execution](../../tools/charades-lab/test_execution.py)、[test_provider](../../tools/charades-lab/test_provider.py)、[test_codex_acceptance](../../tools/charades-lab/test_codex_acceptance.py) | 覆盖 TERM 后末帧、堵塞管道、同一终帧重复与冲突、独立请求等值、整组存活和缺证。模拟 2 秒与多 1 ns 两侧。另保留真实活进程并抑制两次信号，等待 550 + 500 ms 到期后 `FAILED` 无动作，另行清退后仍冻结 |
| E9 | [execution_stop_check](../../tools/charades-lab/execution_stop_check.cjs)，真实页面和模拟响应 | 包括 branch 变化、events 或 usage 消失、首轮多出 resume、候选另行拒绝、重启、读取失败再读 R、健康恢复与丢弃。只有一次 Stop 写操作 |
| E10 | [test_codex_acceptance](../../tools/charades-lab/test_codex_acceptance.py)、[test_codex_tool_check](../../tools/charades-lab/test_codex_tool_check.py) | 错轮、同身份错误阶段、丢失本机绑定、模型缺失、陌生连接、重定向、截断和不支持的流均拒绝。CI 只测构造、替身和无害子进程 |
| E12 | 原项目、语音、Vite、联调及回退回归 | 原 153 项 Python 通过。Chrome `project_check`、`spoken_progress_check`、`realtime_check`、`vite_flow_check --joint` 通过，含地址、方向、一次性回退与旧语音起声 |

在 `tools/charades-lab` 运行以下新增和定向组。首版 Python 69/69，Chrome 50/50。[CI](../../.github/workflows/ci.yml) 显式运行同组，保留原 S1–S6 和 T1–T9。没有执行需真实 CLI 的 `LoopbackTests`。

```sh
python3 -B -m unittest -v test_provider.ReceiptTests test_provider.ProcessTests test_execution test_project_stop test_codex_acceptance test_codex_tool_check
NODE_PATH="$PWD/vite/node_modules" node execution_stop_check.cjs
python3 -B test_project_stop.py ProcessTests
```

E3 依次为无帧、已 flush、已 flush 且忽略 TERM。Stop 发出至读到终态的旧版重跑为 38.730、37.784、590.099 ms。修复后 18.056、15.699、589.117 ms，前两次正常终止，第三次强杀。三次进程组均消失，只有 `discard`，合计均为 `null`。后两次各保留 CLI 部分观测 19/7，正常退出对照合计 19/7。单次对照不用于推算性能提升。

### E4 真实 CLI 配 fixture

使用[工具对照](../../tools/charades-lab/codex_tool_check.py)，无真实模型。工具和后代须各自持有一个预建文件的共享读锁，观察方分别查询持锁进程及退出。首次试跑首请求命中，CLI / 全部清退 14.638 / 20.581 ms。工具调用未命中，后续请求场景未启动。

`ab28721` 将第二请求独立出来。用未提供的合成函数触发 CLI 反馈，不运行工具，不用第二请求证明工具启动。三个计划位置均尝试。首请求与第二请求在途各命中 1/1，CLI / 全部清退分别为 17.011 / 21.444、15.421 / 21.949 ms，无强杀或超时。首请求无用量，第二组仅第一请求有 fixture 的 10/5，合计均为 `null`。

工具执行 0/1。`exec_command` 在 macOS 受限环境报告 `EPERM`，独立无害对照也观察到嵌套 `sandbox-exec` 无法应用。未取得两把锁，不能证明工具启动或优雅清退，脚本退出码为 1。没有放宽 sandbox。Python 直接启动的读锁对照通过，不能代替真实 CLI 的工具组。

[CR](https://github.com/kurin0u0/CharADEs/pull/104#issuecomment-8252420933) 后补 3 个反例，旧版两项失败、一项权限异常。`07b391037413dc0d91d5a8ad04aa25d74bad8703` 将退出未证固定在首次裁决，先封存再释放。复跑首请求和第二请求各 1/1，CLI / 全部清退 18.114 / 21.433、12.974 / 22.717 ms，计量与上次一致。工具 0/1，仍为 `EPERM`，脚本退出码 1。

该版定向组与 E11 同时运行时 71/72，有一次受控丢弃 6189.639 ms，超出 3 秒目标。只保留了结果末尾，无法区分首轮和旧版案例，原因未定。单独复跑定向组 72/72，旧版丢弃 395.422 ms，首轮 347.060 ms。两次结果分开保留。Chrome E9 复跑 50/50。

### E11 真实 CLI 与本机模型

按[本机命令](../../tools/charades-lab/README.md#编码停止的隔离验收)执行，`codex-cli 0.180.0-alpha.5.1`、`llama-b13792`、`Qwen3VL-2B-Instruct-Q4_K_M.gguf`，CPU，单 slot。每批先校验 runtime、权重和三个 profile，主进程和各自后代的六组无害对照均通过。协议排障独立于计划批次，曾遇隔离元数据读取失败、工具声明与 schema 同传导致 HTTP 400、组长尚未回收引起退出证明不足。修复后再执行计划。全程没有订阅请求或真实输入。

A 为首版工作区试跑，未单独固化实现 SHA，仅作前置观测。B 对应 `eb84c461941af17cf39b248f7dc536c8207b7402`，加入并行清退、写调用计数和时序。两批各计划并尝试正常 2、目标取消 3。各批正常编辑 2/2，在途命中 3/3，受理后优雅达标 3/3，未启动、未证在途、抢先完成、强杀、超标、退出未知均为 0。每行一次批准、一次真实请求、HTTP 200。正常行的 CLI 和请求各自完整且相等，只计一次。取消行两侧都缺末帧，0/1 请求可核用量，整轮未知。

| 样本 | 阶段 / 冷启动 ms | 输入 / 输出 | CLI / 转发器 / 模型 / 全部清退 ms | 封存 ms | 操作及丢弃 ms |
| --- | --- | --- | --- | --- | --- |
| A1 建 V | 14913 / 11725 | 338 / 18 | — | — | 成功预览 |
| A2 停第二轮 | 13633 / 10825 | 未知 | 35.978 / 36.778 / 121.505 / 121.505 | 302.644 | 恢复 V 后丢弃 316.724 |
| A3 建 V | 15171 / 11819 | 336 / 18 | — | — | 成功预览 |
| A4 停第二轮 | 14764 / 12222 | 未知 | 28.880 / 48.311 / 146.503 / 146.503 | 342.495 | 丢弃 489.510 |
| A5 停首轮 | 15220 / 12259 | 未知 | 19.618 / 32.692 / 120.423 / 120.423 | 317.336 | 丢弃 449.703 |
| B1 建 V | 12430 / 9514 | 340 / 18 | — | — | 成功预览 |
| B2 停第二轮 | 13978 / 11614 | 未知 | 14.572 / 36.652 / 117.153 / 117.248 | 288.016 | 恢复 V 后丢弃 292.468 |
| B3 建 V | 12581 / 9649 | 340 / 18 | — | — | 成功预览 |
| B4 停第二轮 | 15328 / 12513 | 未知 | 13.474 / 27.904 / 130.065 / 130.272 | 362.050 | 丢弃 556.474 |
| B5 停首轮 | 13761 / 10794 | 未知 | 20.150 / 29.219 / 115.746 / 115.915 | 292.442 | 丢弃 492.839 |
| C1 建 V | 13288 / 9886 | 338 / 18 | — | — | 成功预览 |
| C2 停第二轮 | 13272 / 10635 | 未知 | 26.897 / 23.795 / 84.633 / 84.741 | 254.797 | 恢复 V 后丢弃 285.149 |
| C3 建 V | 11528 / 8741 | 336 / 18 | — | — | 成功预览 |
| C4 停第二轮 | 12897 / 10672 | 未知 | 14.066 / 15.997 / 87.988 / 88.111 | 267.782 | 丢弃 444.100 |
| C5 停首轮 | 12265 / 9890 | 未知 | 18.581 / 17.834 / 92.030 / 92.119 | 239.066 | 丢弃 403.069 |

C 为 CR 后 `07b3910` 的固定批次，正常 2/2，目标取消计划和尝试均为 3，在途命中 3/3，优雅达标 3/3，无强杀、超标、退出未知或未命中。正常两行的 CLI 与上游用量相符，取消三行均缺两侧末帧。

清退与封存相对锁内 t0。B 三次观察到终态为 288.152、362.238、292.603 ms，C 为 254.959、267.975、239.206 ms。以首个生成增量和受理前后同一 slot 活动证明在途。B、C 正常各 apply 一次，取消各零次，commit 为零。三批均复核旧版、累计 Diff、分支、工作树、文件及 index，终态后继续观察至少 2 秒，未发现迟到写入。E11 九次显式丢弃后均恢复源仓库，单独的 3 秒判据均通过。无法推断取消实耗、订阅后端退出或 Owner 体验。
