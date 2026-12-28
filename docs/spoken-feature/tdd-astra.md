# 口述功能测试设计

| 验证层 | 用例与判据 |
| --- | --- |
| Core | `test_spoken.py` 覆盖 S2–S5。先写失败用例，验证旧确认、并发、假成功、越界代码、取消、提交与 bundle 恢复。默认测试不能消费订阅 |
| ASR 和 HTTP | 离线单测 S1、S2、S6，注入伪识别器检查输入边界、互斥和迟到结果。用系统合成短句单独跑真实离线模型 |
| 浏览器 | 用合成输入覆盖 S1–S6，逐步核对权限回收、Spec、锁定、实际 Diff、封顶、重置、提交与丢弃。无真实麦克风或录屏 |
| 集成 | 在本机单独授权执行，使用合成语音、真实本地 ASR、已登录 Codex 和一次性仓库。核对 Git 历史、延迟、Token 和关服后恢复。外部失败与跳过分开记录 |

2026-12-28 契约前探针已分别跑通，尚未连成产品链路。Tingting 合成“每次加三，最多加到十”可识别，“上限十”曾被听成“上线时”。一次真实只读 Codex 调用返回符合要求的单行代码。实现后的数据另记。GitHub Actions 仅做 repo-hygiene。

## #6 · 真实 Codex 生成与离线提交

在 tools/charades-lab 运行 `python3 -B -m unittest -q test_lab test_provider worktree_probe test_spoken`，49 项通过，无跳过。新增 13 项覆盖旧版本、否定、并发、取消迟到、身份、异常回执、错误实现、Stop、提交前篡改、丢失提交回执、导出失败和恢复。测试替换真实生成函数，不消耗订阅。

本机另做一次集成验证，Apple Silicon、Python 3.13.7、Codex CLI 0.180.0-alpha.5.1、sherpa-onnx 2.0.4。Tingting 合成三段中文，经本机 SenseVoice 得到否定、加五封顶二十、加三封顶十。第一段不能批准，最后一版经测试驱动确认后只发整数需求与固定提示。真实回执 8545 input tokens、24 output tokens，不估算订阅费用。批准到预览 5712 ms。任务提交 31e00a0，退出后重新 clone bundle，验证 HEAD 与连续点击、封顶、重置行为。此次从 Python 调用，浏览器和真人另验。

旧入口 Chrome 回归在等待合成关键帧和非零音量时出现 6.5 秒超时。独立采样可观察到输出。改为每 60 ms 轮询，避免依赖浏览器绘制帧，保留原判据与超时。连续两遍四组通过。

## #7 · 在浏览器口述、试用并提交

在 Apple M4 上复核首次安装、重复安装和启动。运行 `python3.13 -B -m unittest -q test_lab test_provider worktree_probe test_spoken test_speech test_setup_speech`，56 项通过。Ruff 与两个入口的 Chrome 回归通过。`node spoken_check.cjs` 使用替身，覆盖拒绝权限、取消后才授权、离开页面、旧版失效、丢失批准回执、停止并丢弃、提交和关服恢复。另一次直接调用真实 CLI 的停止探针，单次停止 122 ms，丢弃 169 ms。

显式执行 `node spoken_check.cjs --live`，用 Tingting 合成语音经 MediaStream、AudioWorklet、本机 SenseVoice 和真实 Codex。点击结束到观察到页面结果分别为 198 ms（拒绝否定句）、97 ms（加五封顶二十）、91 ms（加三封顶十）。仅批准最后一版。回执 8541 input tokens、24 output tokens，从批准到预览 5.1 秒。试点 0 → 3 → 6 → 9 → 10 → 10、重置后再提交。任务 8019c43，关服后 clone bundle 检查两次提交的历史和恢复的 Python 行为。以上均为单次样本，未接真人麦克风。

审阅后的增量验证覆盖过期卡片的 409 提示、只读恢复与 Diff 文件头。macOS arm64 下将本机下载的三个 wheel 与 PyPI 元数据核对，首次安装用 pip 校验哈希，安装和复用通过。以错误哈希做离线 dry run，安装被拒绝。另用 Tingting 合成 8 个短句覆盖六种数值组合及“加两”，本机识别与期望一致。同一合成音色的测试不能推断不同用户的识别准确率。
