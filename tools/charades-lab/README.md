# CharADEs 本地执行实验

在临时 Git 仓库把计数器步长从 1 改为 2、5 或 10。使用真实 Git、Codex CLI 和本地脚本化 provider。测试替身仅返回固定工具调用，结果由独立 Python 测试校验。无需模型账号，不填写 API key，不接受用户仓库路径。

## 运行前

本机验证环境为 Apple Silicon、Python 3.13.7、Apple Git 2.39.5、`/usr/bin/perl` 和 Codex CLI 0.180.0-alpha.5.1。优先使用 ChatGPT.app 内的 CLI，否则通过 PATH 查找 `codex`。实验依赖 POSIX 进程组和 CLI 的 JSONL、sandbox、非交互参数，其他版本先跑测试。无 Python 第三方运行依赖。

## 验证执行链

在本目录执行。完整集成测试需要兼容的 Codex CLI。缺少时对应测试标为 skipped，benchmark 不能完成。

```bash
python3 -B -m unittest -v test_lab test_provider worktree_probe
python3 -B benchmark.py
```

benchmark 在同一个临时仓库重复 20 次普通任务和 20 次慢任务。每个慢任务都等文件确实改变后再停止。每次都丢弃独立 worktree 和任务分支，并检查主工作区。计时不包括真实模型延迟和浏览器渲染。

## 边界

- 同时只跑一个任务。预览必须通过实际文件、范围、Diff、CLI 回执和行为校验。修改会使旧确认失效。
- 模拟慢任务在写文件后等待约 8 秒。Stop 会尝试终止 CLI 进程组并保留现场，确认退出后才能丢弃。收到停止时如果还没建 worktree，就没有 Diff。
- 主工作区只在初始化时创建一次样例提交。之后用户确认的提交只进临时任务分支。退出时清理整个合成仓库，不能用来保存作品。若权限或超时导致无法确认整组退出，会保留样例和 CLI 的临时 HOME，禁止丢弃。进程异常退出时也可能残留临时文件。
- 只在可信的本机运行。实验的隔离假设要求可信的本机 Git、CLI 和测试代码。不要改成接收外部命令、目录、媒体或凭据的服务。

[节点 Spec](../../docs/local-loop/spec-astra.md) · [API](../../docs/03-specs/api/local-loop-api-astra.md) · [测试证据](../../docs/local-loop/tdd-astra.md)
