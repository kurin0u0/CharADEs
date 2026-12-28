# 本地执行闭环 · 测试设计

按证据分层，真实 CLI 必须标清 provider。一次失败要能区分授权、环境、程序错误和模型输出。没有安装 CLI 时要列出跳过项，不计为集成通过。

| 证据 | 计划文件（在 `tools/charades-lab/` 下） | 风险与预期 |
| --- | --- | --- |
| 状态和 HTTP | `test_lab.py` | L1、L2、L4、L10。过期批准、并发、断开后重读、预览篡改、非法来源与额外字段 |
| Git | `worktree_probe.py` | L3、L7。用合成仓库覆盖 staged、unstaged、untracked、同 SHA 换分支、准备中漂移、分支占用和 hooks |
| adapter | `test_provider.py` | L3、L4。脚本化 Responses 接通真实 CLI。失败命令但成功终态、缺回执、格式错误、成功但未改文件 |
| 进程和丢弃 | `test_lab.py`、`benchmark.py` | L5、L7。慢响应、停止竞争、只清理自有资源。分别记录正常执行和丢弃，P95 取 nearest rank |
| 浏览器 | `browser_check.cjs` | L2、L5–L9。桌面、窄屏、否定句、语音与输入模拟、停止后检查现场、Diff、提交及清理。禁止触发真实媒体设备 |

## 结果

### Core · 2026-12-26

在 [实验目录](../../tools/charades-lab/README.md) 执行。Apple Silicon、Python 3.13.7、Git 2.39.5、Codex CLI 0.180.0-alpha.5.1。所有仓库都是合成样例，所有模型响应都来自 loopback。

- `python3 -B -m unittest -v test_lab test_provider worktree_probe` 通过 30，跳过 0。Ruff 0.17.8 检查通过。
- 32 个并发批准中 1 次启动，31 次拒绝。关闭前的准备阶段、写入后等最终回执和行为校验阶段分别注入停止。接受停止后不允许迟到的成功覆盖结果。
- 先写失败用例，复现同名分支导致创建失败后，丢弃错误清除了已有分支。修复后只回收本轮成功登记的资源。已复查预览后篡改、未知进程、旧版本和额外路径均被拦截。
- `python3 -B benchmark.py` 在同一台 Mac 顺序执行，每个任务都核对 Diff 和回收结果。P95 取 nearest rank，单位 ms。CLI 模拟响应里的 Token 值只用来检查事件解析，不能当成真实费用。

| 服务端计时范围 | n | median | P95 | max |
| --- | ---: | ---: | ---: | ---: |
| 普通批准到可预览 | 20 | 399.9 | 429.6 | 477.1 |
| 已写入后 Stop 到 worker 返回 | 20 | 146.3 | 163.4 | 165.3 |
| 丢弃到恢复原工作区 | 40 | 131.4 | 146.8 | 188.8 |

2026-12-28 复查 #3 时，注入线程启动失败。修复前，任务停在 `EXECUTING`，Stop 后无法离开 `STOPPING`，退出时尝试 join 未启动的线程。修复后转为 `FAILED`，同一批准不能重放，丢弃后 refs 与 worktree 列表保持不变。上述 unittest 命令复跑通过 31，跳过 0。

同日冷启动时，旧实现的 `HTTPServer.server_bind` 在 `socket.getfqdn` 等待约 35 秒，首次 benchmark 超时。修复后 UI 服务和模拟 provider 都直接使用绑定的 IPv4 地址与随机端口。用 `socket.getfqdn` 抛错复现，旧实现失败，新实现的两个服务均成功启动。复跑 unittest 通过 32，跳过 0。再次执行 `python3 -B benchmark.py`，单位 ms。

| 服务端计时范围 | n | median | P95 | max |
| --- | ---: | ---: | ---: | ---: |
| 普通批准到可预览 | 20 | 535.1 | 557.8 | 584.2 |
| 已写入后 Stop 到 worker 返回 | 20 | 161.5 | 177.2 | 180.2 |
| 丢弃到恢复原工作区 | 40 | 172.7 | 185.9 | 221.7 |

Gemini 在 #3 指出进程组退出确认的两个缺陷。屏蔽信号后，旧版因 `Popen.__exit__` 等满 3.03 秒。组长先退的模拟与权限异常也都未通过。修复后，退出确认有界，无法确认时保留工作目录和 CLI HOME。新增四项测试，复跑 unittest 通过 36，跳过 0。另用真实短时子进程忽略 SIGTERM，组长先退后 563 ms 内确认整组退出。最终 benchmark 通过，普通预览、写入后停止和丢弃分别 20、20、40 次，P95 为 569.6、220.6、187.7 ms，最大值为 611.5、226.0、200.5 ms。

浏览器、语音与设备另验。慢任务的计时从收到 Stop 开始，不含等待首次写入所用时间。
