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

契约建立时尚未对实现分支执行。后续每单记录环境、命令、通过和跳过数，并单列待真人验收的内容。
