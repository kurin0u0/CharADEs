# 测试设计

1. 在临时 Git 仓库为 P2–P5 先写失败用例。使用可控模型替身和屏障覆盖修订、迟到、权限、重复写入、越界文件、手工篡改和失败保留。校验只有选定的文件发生变化，检查提交父节点、分支、源 index 和未跟踪文件。
2. 对 P1、P2、P6 注入本机解码器与合成 MediaStream。浏览器回归拒权、取消、重读、追问、确认、预览、提交、失败和丢弃，不打开物理麦克风。保留两个旧入口的测试。
3. 明确授权的本地集成才使用真实模型。以公开的 CharADEs 源码为目标，用合成自然短句完整走一遍，另核验改动的实际行为。记录版本、耗时、回执和 commit，区分合成与真人。GitHub CI 和本地验证分开报告。

## #9 · 真实项目中的 Spec 和 Git 隔离

运行 `python3 -B -m unittest -q test_project test_project_model test_project_git test_project_flow`，覆盖状态迁移、CLI 边界、真实临时 Git 仓库、文件与引用篡改、丢弃及还原。旧入口 Chrome 回归通过。CI 在 repo-hygiene 中加入同组无订阅测试。

在 CharADEs 的本机独立 clone 中使用 Tingting 合成语音和真实 Codex。首版 8302 ms，补充“时间保留一位小数”后 9532 ms，编码 6522 ms，允许检查的 Diff 中模型猜成了 e.elapsed_ms，实际应为 e.ms。此例证明语法通过不能代替业务验收。丢弃用时 242 ms，源工作区干净。随后缩短 Spec 生成提示并要求未知 API 时返回空修改。

第二次在干净 clone 中用同一需求和“直接用每个事件的小写的 M S 字段除以一千，保留一位小数”修订。两张 Spec 分别耗时 5312、5724 ms，审批到 Diff 为 7990 ms。修改为 (e.ms / 1000).toFixed(1)，核对后演练丢弃，耗时 268 ms。合成语音只进本机 ASR。

旧 HTTP 测试曾在写入 256002 字节期间遇到 BrokenPipeError，原因是服务端按 Content-Length 提前拒绝并关闭连接。改为只声明超限长度，断言服务端在读正文前返回 400，保留 256000 字节真实正文通过的断言。单项连续 12 次通过，随后全套 90 项通过。GitHub Actions 在 Linux 执行其中 34 项项目模式测试。

## #10 · 口述生成 Spec，预览项目代码

运行 `python3 -B -m unittest -q test_project_http test_speech` 检查独立静态资源、启动参数、Origin、凭据、音频版本和授权阶段。运行 `NODE_PATH="$deps/node_modules" node project_check.cjs`，Chrome 注入合成音轨，在临时 Python 项目里跑真实 Git，替换识别和推理。覆盖拒绝与迟到授权、纯口头确认、口述改版、重复批准、丢失提交回执后只读恢复、停止和丢弃。用 `node spoken_check.cjs` 与 `node browser_check.cjs` 回归原入口。CI 只跑无设备与无订阅依赖的 Python 子集。

Antigravity 复查前补充了录音请求并发用例。对刚点击、已被禁用的按钮额外派发一次 click 事件，模拟已排队的重复事件。修复前第一次授权请求被取消，getUserMedia 调用 0 次。加上入口保护后应恰好请求 1 次，再验证授权拒绝提示。常规点击仍由 disabled 保护。

## #11 · 用 CharADEs 给自己加上执行时间

从干净的 main `72d3d1e` 启动 Project.command 并在 Chrome 打开页面，选 `tools/charades-lab/project.js`。测试驱动只以合成音轨代替物理麦克风，通过页面点击核对、批准和确认。使用本机 SenseVoice 与已登录的 Codex 订阅。没有向页面输入文字或补丁。两个转写分别为“我希望在执行记录的每条消息前面显示从任务开始经过了多少秒”和“直接用每个事件的小写的 M S 字段除以一千保留一位小数”。

| 阶段 | 服务端耗时 | 输入 tokens | 输出 tokens |
| --- | ---: | ---: | ---: |
| 初版 Spec | 5499 ms | 8739 | 76 |
| 修订 Spec | 8209 ms | 8826 | 89 |
| 批准到 Diff | 7100 ms | 12201 | 82 |

核对终版要求与 `ProjectLab._emit` 的 ms 字段一致。页面显示的实际 Diff 与服务端一致。一次确认生成 `e613da34c090a1f24c082b5af8442fd093929d54`，只改一行。关服后确认任务提交父节点为原 HEAD，原 main 未改变且干净。任务提交和分支保存在本地 Git bundle，后续测试与文档另作提交，按仓库流程审阅后清理临时分支。

回归在 `project_check.cjs` 读取同一轮真实服务的 events，逐项比对顺序、原文、单位、一位小数和不超过 50 ms 的舍入误差。使用旧脚本时首条消息缺时间前缀，断言失败。改用任务提交后通过。另跑本机 96 项 Python 测试，通过。

在 main `72d3d1e` 的一次性本地 clone 验证 P5，用 ProjectLab 驱动真实 SenseVoice 与 CLI。从观察到 codex exec 启动起等待 1.25 秒，确认进程仍在运行，发送 stop 并等待线程结束。生成 Spec 的停止耗时 582 ms，退出码 -9，触发 SIGKILL 兜底。重新口述后执行编码，停止耗时 189 ms，退出码 1，保留 worktree。随后丢弃耗时 245 ms，源工作区干净。两次取消的用量回执均为 null。一次合成短句未通过转写断言，未进入模型阶段，改用以上已核对的完整句子。
