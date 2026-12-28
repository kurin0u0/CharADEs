# CharADEs 本地执行实验

在临时 Git 仓库把计数器步长从 1 改为 2、5 或 10。使用真实 Git、Codex CLI 和本地脚本化 provider。测试替身仅返回固定工具调用，结果由独立 Python 测试校验。无需模型账号，不填写 API key，不接受用户仓库路径。

## 运行前

本机验证环境为 Apple Silicon、Python 3.13.7、Apple Git 2.39.5、`/usr/bin/perl` 和 Codex CLI 0.180.0-alpha.5.1。优先使用 ChatGPT.app 内的 CLI，否则通过 PATH 查找 `codex`。实验依赖 POSIX 进程组和 CLI 的 JSONL、sandbox、非交互参数，其他版本先跑测试。无 Python 第三方运行依赖。

## 体验

macOS 可以双击 [CharADEs.command](CharADEs.command)，或从仓库根目录运行下面的命令。

```bash
python3 -B tools/charades-lab/serve.py
```

程序仅在 `127.0.0.1` 的随机端口监听。默认打开浏览器，加 `--no-open` 只打印地址。按 Ctrl+C 退出，闲置 60 分钟自动关闭。关网页不会立即退出服务。一个服务的多个标签页共享一个实验。

1. **调整目标**。点击 +1 试原始版本。选择步长或输入“每次加十”。浏览器已安装本地中文识别包时，可点“本机语音选步长”。也能在输入框使用系统听写，其处理方式取决于操作系统设置。页面只识别有限短句，不能用语音批准。
2. **先试叫停**。勾选“模拟慢任务”，确认 Spec。等进度出现文件已修改后按“停止任务，保留现场”。此时只能查看 Diff 和丢弃。任务分支仅存在于临时样例。
3. **再试提交**。丢弃后点“再试一轮”，不选慢任务。通过校验后预览用 JavaScript 按同一步长演示 Python 行为。点击两次，再重置。满意后才点“提交到临时分支”。不会合并。用量数字为模拟服务回执。
4. **分开试媒体和语音**。“本地媒体自检”中的“合成信号”无需设备。只有点各个设备按钮才请求相应权限。屏幕和相机互斥，画面与声音均留在页面内，不发送给模型。打开“本机播报”只选择本地中文声音。可另勾选“插话打断”授权麦克风，音量连续过阈值就取消播报。环境噪声也可能触发，建议使用耳机。插话不会停止代码任务。

## 验证执行链

在本目录执行。完整集成测试需要兼容的 Codex CLI。缺少时对应测试标为 skipped，benchmark 不能完成。

```bash
python3 -B -m unittest -v test_lab test_provider worktree_probe
python3 -B benchmark.py
```

benchmark 在同一个临时仓库重复 20 次普通任务和 20 次慢任务。每个慢任务都等文件确实改变后再停止。每次都丢弃独立 worktree 和任务分支，并检查主工作区。计时不包括真实模型延迟和浏览器渲染。

### 可选浏览器回归

需要 Node.js 和本机 Chrome。在本目录执行，Playwright 仅安装在临时目录。测试会另起服务、使用空白 Chrome profile 和合成媒体，替换真实设备与语音入口。不会截屏或保存媒体。

```bash
deps="$(mktemp -d)"
npm install --prefix "$deps" --ignore-scripts --no-audit --no-fund playwright-core@1.66.1
NODE_PATH="$deps/node_modules" node browser_check.cjs
```

## 边界

- 同时只跑一个任务。预览必须通过实际文件、范围、Diff、CLI 回执和行为校验。修改会使旧确认失效。
- 模拟慢任务在写文件后等待约 8 秒。Stop 会尝试终止 CLI 进程组并保留现场，确认退出后才能丢弃。收到停止时如果还没建 worktree，就没有 Diff。
- 主工作区只在初始化时创建一次样例提交。之后用户确认的提交只进临时任务分支。退出时清理整个合成仓库，不能用来保存作品。若权限或超时导致无法确认整组退出，会保留样例和 CLI 的临时 HOME，禁止丢弃。进程异常退出时也可能残留临时文件。
- 只在可信的本机运行。实验的隔离假设要求可信的本机 Git、CLI 和测试代码。不要改成接收外部命令、目录、媒体或凭据的服务。

[节点 Spec](../../docs/local-loop/spec-astra.md) · [API](../../docs/03-specs/api/local-loop-api-astra.md) · [测试证据](../../docs/local-loop/tdd-astra.md)

## 口述功能的编码模块

新模块 [spoken.py](spoken.py) 使用已登录 ChatGPT 的 Codex CLI。本目录运行 `python3 -B -m unittest -q test_spoken` 不使用真实订阅。原来的 `serve.py` 继续连接模拟 provider，不能在请求中切换到真实模型。

真实模式在批准后向 Codex 发送固定编程任务和两个整数，可能消耗订阅额度。只用可信 Mac 和官方 CLI，回执不兼容会拒绝执行。二次确认产生本地提交并在 `~/Library/Application Support/CharADEs/commits/` 生成 bundle。用 `git clone "/实际目录/counter.bundle" counter-demo` 取回代码和历史。若导出失败，请立即按界面提示的位置保留仓库，系统临时目录不能长期保存。
