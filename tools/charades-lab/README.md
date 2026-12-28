# CharADEs 本地执行实验

## 真实项目 · 自由口述

在 Apple Silicon Mac 上按下节安装 SenseVoice，准备 Git、已登录 ChatGPT 的 Codex CLI 和 Chrome。检查 JavaScript 时还需要 Node.js。只使用可信、干净的本地 Git 仓库。双击 [Project.command](Project.command) 选择 CharADEs 本身。指定其他项目时，在本目录启动，例如：

```bash
./Project.command --repo "/path/to/your/repository"
```

加 `--no-open` 可手动打开打印的本机地址。只用一个标签页。ZIP 解压目录没有 Git 历史，启动时请另指定有历史的仓库。录音、修订、预览和提交都可用点击完成。

1. 在最多 500 个候选中选一份可以分享的已跟踪源码。支持 1–65536 字节的普通 UTF-8 .py、.js、.mjs、.cjs 文件，路径有[额外限制](../../docs/project-voice/lld-astra.md#文件与授权边界)。文件名筛选无法识别所有敏感内容。
2. 点击“开始口述”，允许麦克风，在 8 秒内说清需求。比如“每条执行记录前面显示从任务开始经过的秒数”。录音仅在本机识别。核对原文，点击生成 Spec 才会将文字、文件名和上版卡片发给 Codex。补充要求可点“口述修订”，例如“用事件的 ms 字段除以一千，保留一位小数”。有待回答的问题时不能批准。
3. **每次生成或修订、批准编码都会调用一次真实模型，可能消耗订阅额度。批准编码会发送本版 Spec 和所选文件完整源码。** 编码在独立 worktree 中进行。运行期间不要用别的工具写入该目录或操作其 Git index。核对真实 Diff 后再点提交。语法和空白检查不能保证业务正确。可在生成或编码时停止，后续按提示保留或丢弃现场。
4. 点击提交只写本地任务分支，不合并、不推送。记下页面显示的 SHA、分支和目录。关闭页面不会关闭服务，Ctrl+C 可退出。退出保留 worktree，默认在 `~/Library/Application Support/CharADEs/worktrees/`。丢弃仅适用于未提交且可安全清理的本轮任务。

[验收方法](../../docs/project-voice/ac-astra.md) · [无订阅回归](../../docs/project-voice/tdd-astra.md)

## 口述功能 · 计数器样例

此模式仅用于可信的 Apple Silicon Mac 和单人样例。在桌面 Chrome 打开，使用一个标签页。需要原生 Python 3.13、Git、已登录 ChatGPT 的兼容 Codex CLI。初次在本目录安装一次。安装会从 sherpa-onnx 官方 GitHub Release 下载约 158 MiB 的 SenseVoice 归档，校验模型和词表，首次安装使用 pip 的 `--require-hashes` 校验固定版本的 arm64 wheels。已有环境只检查模型、依赖版本和导入，不覆盖。安装目录位于 `~/Library/Application Support/CharADEs/sensevoice-20250909/`。

```bash
python3.13 -B setup_speech.py
./Spoken.command
```

1. 之后双击 [Spoken.command](Spoken.command)。点击“开始口述”并允许麦克风，看到“正在听”后说“计数器每次加三，最多加到十”。点击“说完了”或等 8 秒。仅支持步长 2、3、5 和上限 10、20。音频只发给本机服务，在内存里识别，不保存。关页面不等于关服务，Ctrl+C 退出，闲置一小时自动关服。
2. 核对原文、数值和验收序列。要改口请点“重说”，再说完整需求。语音不能批准操作。**点击确认才会调用真实 Codex，可能消耗现有订阅额度**。本工具向 CLI 提供固定任务与两个整数，不传录音或原文，不切换到 API key 或模拟结果。运行时可点“停止执行”。
3. 预览时试点到上限、重置并查看实际 Diff。点“确认提交并导出”保存到样例任务分支。用 `git clone "/实际目录/counter.bundle" counter-demo` 恢复代码和 Git 历史。导出文件留在 `~/Library/Application Support/CharADEs/commits/`。导出失败时立即按页面提示另行保留仓库，临时目录不能长期保存。不会改用户工程、合入样例 main 或推送到远端。

运行 `python3.13 -B -m unittest -q test_spoken test_speech test_setup_speech` 和 `NODE_PATH="$deps/node_modules" node spoken_check.cjs` 不会触发订阅。Playwright 安装见下方可选浏览器回归。另加 `--live` 将以 macOS Tingting 合成短句在 Chrome 经本机识别并自动点击，**授权一次真实 Codex 任务和本地样例提交**。临时合成音频测试结束后清理，保留真实任务的 bundle。两套测试都不使用物理麦克风。

[口述节点](../../docs/spoken-feature/spec-astra.md) · [真人验收步骤](../../docs/spoken-feature/ac-astra.md) · [测试证据](../../docs/spoken-feature/tdd-astra.md)

## 原入口 · 使用模拟 provider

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

## 真实项目 Core

[project-voice](../../docs/project-voice/spec-astra.md) 使用独立的 ProjectLab。它的开发测试仅操作临时 Git 仓库，模型为测试替身。在本目录运行 `python3.13 -B -m unittest -v test_project test_project_model test_project_git test_project_flow`。需要 Git，JavaScript 解析检查需要 Node.js。GitHub 的 repo-hygiene 也运行这组测试。

本机真正执行任务时仅允许自己信任的干净仓库。请勿选择含个人数据、凭证或未获授权的源码。文件名过滤不能证明内容安全。语法检查不验证业务逻辑，提交前必须查看实际 Diff。
