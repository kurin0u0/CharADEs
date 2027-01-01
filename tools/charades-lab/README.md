# CharADEs 本地执行实验

## 编码停止的隔离验收

以下命令只适用于已有 ChatGPT 桌面版自带 Codex CLI、Python 3.13、Git、`sandbox-exec` 及已校验 `llama-b13792` 和 `Qwen3VL-2B-Instruct-Q4_K_M.gguf` 的 Apple Silicon Mac。在独立副本的 `tools/charades-lab` 中运行。无需账号、设备、网络下载或现有项目。先做只用合成标记的读写与通信检查。

```sh
python3 -B -s codex_acceptance.py
```

预检通过后，以下两组可独立复跑，每次重新检查隔离。第一条是 E4，真实 CLI 连接受控 fixture。第二条是 E11，整个批次含两次普通编辑和三次目标在途 Stop。只对新建合成仓库执行。CLI 和独占模型均在批准后启动，草拟使用固定卡片，原项目的订阅路径不参与。

```sh
python3 -B -s codex_tool_check.py
python3 -B -s codex_acceptance.py --e11
```

逐次查看 `hit` 或 `in_flight`、退出证明、`tokens`、恢复和丢弃耗时。缺失计量保留 `null`。未命中或失败的进程退出码非零，未确认现场保留。不要改用订阅、放宽 sandbox 或自动清理未知任务来重试。详情见[验收记录](../../docs/m2-stop-order/tdd-astra.md#实施记录)。

## 随时重开「刚才那个」

在 Finder 双击 [Recall.command](Recall.command)，或在本目录运行 `open ./Recall.command`。保留打开的 Terminal 窗口，Google Chrome 会显示「触发超长」和「触发重名」。这是固定的只读样例，不需要选择仓库或登录编码工具。第一次打开时不会启动麦克风或共享。

空闲 60 分钟后本次服务退出。过一小时、第二天或重启 Mac 后都能再次双击同一文件，每次用新打开的标签页。需要提前退出，在启动窗口按 Ctrl+C。请保留仓库和依赖，可在桌面放一个指向脚本的快捷方式。[授权、试用和排错](../../docs/preview-recall/trial-astra.md)。

**第一次安装**需要 Apple Silicon Mac、Google Chrome、Python 3.13 和 Node.js 24 或更高版本。Node 应位于系统路径、`/opt/homebrew/bin` 或 `/usr/local/bin`。首次安装联网下载，已有环境可跳过。以下命令在本目录运行，`npm ci` 会重建 `vite/node_modules`。

```sh
python3.13 -B setup_speech.py
python3.13 -B setup_vision.py
npm ci --prefix vite --ignore-scripts --no-fund --no-audit
```

脚本只使用已安装的本机模型，不下载依赖、不接收参数、不调用付费 API。若依赖缺失，按 Terminal 提示检查对应步骤。

## 边说边看本机字幕

先完成下方本机 SenseVoice 和 Qwen3-VL 的安装。在本目录运行 `python3.13 -B setup_captions.py` 安装校验过的 Zipformer 权重。启动项目时在 `--realtime local` 后加 `--stream-notes`。需要联网下载一次，推理只用本机。普通模式不需要安装字幕模型。

开麦前选停顿时长，默认 2.4 秒，可以改为 5 秒或手动结束。临时字幕会修改，停顿或点「说完了」后才校对整句。点「丢弃重说」放弃这一句。单次连续发言最多 180 秒，超长请分轮。超过 8 秒的发言不执行语音控制。字幕中断仍可校对，若提示只显示部分文字，请重新说短一些。

### 中文分段复听与对话（可选）

本机开发工具 [tail_inputs.py](tail_inputs.py)、[tail_screen.py](tail_screen.py) 和 [tail_overlap.py](tail_overlap.py) 仅用于隔离合成实验，不接入会话。见[复跑命令与未测项](../../docs/mandarin-asr/tail-results-astra.md#复跑)。筛查未找到合格的替代线程配置。

需先装好以上语音环境、字幕与本机 Qwen3-VL。额外使用 [FireRedASR2 AED](https://k2-fsa.github.io/sherpa/onnx/FireRedAsr/pretrained.html)。首次联网下载约 800 MiB 的固定归档，安装后约 1.2 GiB。可用 `--archive PATH` 指定同一发行包离线安装。安装器验证归档和三个文件，已有安装只校验。模型权重不进仓库。服务运行时只用本机。

```bash
python3.13 -B setup_acoustic.py
./Project.command --repo /path/to/project --discover-stack --realtime local --stream-notes --hands-free --mandarin-relisten
```

**先聊聊**。保持文件为空，勾「边聊边改 Spec」和「本次普通口述优先用 FireRedASR2」，点「只开麦 · 本机对话」。说完停顿，或点「说完了」。长句会分段复听，界面显示拼接段数。本机 Qwen 结合最近三轮临时问答接话。不选文件时不会生成卡片、定位项目或批准操作。要继续聊，可以直接插话。使用外放保护时，请等朗读结束或点「打断朗读」后再说。

**只试听写**。开麦前额外勾「只对照转写，不聊需求」。此模式只显示本句的两份转写和差异。点「丢弃重说」放弃本句。结束对话后重新选择模式。

**改项目**

1. 结束试用，先选齐文件再勾「边聊边改 Spec」。全栈项目需包含 API 入口和前端文件。若希望自动定位并同意语音批准，可在未选文件时改勾「本次允许语音确认」。定位本身只用原始转写。
2. 开麦前可勾选「本次普通口述优先用 FireRedASR2」。切换模式或结束后恢复关闭。未勾选时只采用受限等价修复。原始转写和有效的复听建议分别显示。
3. 在已有选区内说普通需求，查看本机理解。如果提示「请只补充数字」，可以只说「十六」。问单位时只说「分钟」即可。补答仍有分歧会再问该处。说「算了」或点「丢弃重说」可取消。若提示「本句未采用」，请重新说完整要求，例如「把标题改成红色」。只说「标题」不会补回上一句。[对象核对](../../docs/mandarin-asr/lld-astra.md#第六轮比较规则)只覆盖部分句式，复听超时可能沿用首份，两次听写也可能一起听错。核对 Spec 后再决定是否批准。授权、定位及口令不使用第二份听写。
4. 首选模式或只读对照每轮最多说 180 秒。复听每个窗口至多 12 秒，整轮复听预算最多 45 秒。超时、忙或片段不全时，不会拼接残缺内容。普通需求保留原始路径，补答缺少证据不更新需求。去掉 `--mandarin-relisten` 即可禁用。[长句实测](../../docs/mandarin-asr/continuity-results-astra.md) · [短句实测](../../docs/mandarin-asr/acoustic-evaluation-astra.md)

### 自动发现全栈项目

准备好本机语音模型和可信项目的依赖后，在本目录执行。升级时先刷新工具依赖，包含锁定的 TypeScript 解析器。

```bash
npm ci --prefix vite --ignore-scripts --no-audit --no-fund
./Project.command --repo /path/to/project --discover-stack --realtime local --stream-notes --hands-free
```

先核对启动说明和 API 路由。文件留空，勾选「本次允许语音确认」，再点「只开麦」。例如说“给新增任务加个长度限制”，回答追问，补充“超过上限时后端返回四百二十二，前端显示错误并保留输入”。文件候选不唯一时用序号选择。也能用页面路径或 HTTP 方法和端点定位调用方。核对拟发送的文件和 Spec 后再按下节分别批准编码、运行和提交。

- 仅接入本机可信、干净的 Git 仓库，预装与 package-lock.json v3 一致的依赖。要求 Node.js 24 或更高版本。入口必须有一个可解析的本地 HTML module。发现阶段不执行项目脚本，不下载依赖。
- 两个直接 npm workspace 中，前端用 React、React DOM 和 Vite，开发脚本为 vite 或 vite dev。后端从 Wrangler 的 wrangler.toml、package.json 入口或简单的 node、tsx 开发脚本推断 src 下单个 ts、js 或 mjs 文件。发现冲突时停止。单包限根目录的 vite.config.mjs 和 api/index.mjs。不要混用手动入口参数。
- Hono 必须导出兼容 Web Request 的 app 或受支持的 fetch 包装。识别 GET、POST、PATCH、DELETE，最多 64 个 /api/ 模板。前端支持相对导入、部分 React Router JSX、Hono client、字面量 fetch 和有限参数模板。至少要有一个匹配的调用。动态拼装、嵌套路由、未使用分支和别名可能缺失或误判。路由表反映启动时的源码，修改路由后需重新发现。
- 本机预览使用内置 Vite 和 API worker。不会启动 Wrangler、项目 dev 脚本、外部代理或部署服务。沿用原联调的依赖和配置限制，单包会在确认运行后加载受限格式的 Vite 配置。字符串 fetch('/api/...') 仅在发现模式的预览中适配随机路径前缀。Request 对象、第三方 HTTP 客户端和完整浏览器路由导航不保证兼容。
- 路由旁的 HTTP 状态代表当前预览实际经过本机桥的最后一次已观测响应，不能证明具体调用组件或业务正确性。只在内存保留索引和状态，换版清空，繁忙时可能漏记。请结合功能效果核对。运行时项目和依赖可访问本机文件与网络，仅用于可信且无外部副作用的项目。

### 本机回答朗读

默认可以在回答时直接插话。扬声器的声音如果传回麦克风，可能被误认成插话。用外放时，可在开麦前勾选「外放保护」。读回答和追问时会暂停收音，语音指令也会暂停。需要提前说话可点「打断朗读」。朗读结束约 650 毫秒后，等页面显示「麦克风已开启」再说。需要紧急停止编码时直接点「停止后台任务」。保护只限回答和重听，任务进度仍可插话。

漏听时可点「完整重听」，它会用同样的保护重播当前版本最近一次允许朗读的回答。不重新请求模型，也不重试操作。关闭外放保护即可在后续回答时直接插话。

### 口述定位与语音确认

仅限已核对的可信项目和可控的收音环境。先按下文准备本机模型、字幕、Node 与项目依赖。例如从本目录启动带 Hono 入口的联调副本，替换仓库路径及应用入口。

```bash
./Project.command --repo /path/to/project --stack client --edit-api server/src/index.ts --realtime local --stream-notes --hands-free
```

纯前端项目可按原有方式使用 `--vite`。新开关默认关闭。即使启用，也可以沿用手选文件和按钮。Chrome 首次仍需允许麦克风。建议先检测设备，戴耳机。

1. 留空「允许修改的文件」，勾选「本次允许语音确认」，点「只开麦」。直接说“给新增任务加个长度限制”。本机在已跟踪的前端源码中匹配文件、组件、页面文字、相对导入与样式线索。联调时带上启动时指定的 API。多项可能匹配时，看文件列表并说“选第二个”，或说“取消选择”。无法识别的动态导入、别名或样式需要手动核对。
2. 回答“十个字符”，再说“改成十二个字符”。核对目标、文件路径、验收与保留项。范围有误时先退出对话，改选后再起草。仍有追问或口述未处理时无法语音批准。可直接回答“长度限制十个字符”。“核对了”只保留当前方案。若追问怎样验证，说明哪些输入应成功、哪些应被拒绝，再查看方案。
3. 说“确认编码”，等屏幕显示数字，再说“确认编码”加当次四位数字。动作和数字间稍停一下，数字逐位读。核对通过才会把 Spec 和所选源码交给已登录的 Codex 订阅，可能消耗订阅用量。对话和定位在本机完成，无付费 API fallback。无单独可编辑 API 的项目会直接运行预览。
4. 可编辑后端的项目先展示候选 Diff 与完整 API。确认代码和依赖可信、无外部副作用，再说“确认运行”，用新数字复述。本机进程能够访问文件与网络。预览就绪后，点底部「查看第 1 版」或用键盘聚焦后按 Enter，直接进入本页交互区。试用时可以继续口述、核对并批准下一版。
5. 检查累计 Diff 和交互效果。满意后说“确认提交”，用新的数字复述。只提交到当前本地任务分支。看到「已提交到本地任务分支」、短 SHA 和分支名后，可以「查看累计 Diff」。预览与收音结束是正常终态。若显示「尚未确认提交」，先保留现场，点「重新核对」只读本机状态，不再说提交。服务无法恢复时按[只读核验步骤](../../docs/05-delivery/m1-runbook-astra.md)查 Git。退出后保留已创建的工作区。

开启「外放保护」和「朗读回答」后，看到数字时会听到“请看屏幕，稍后复述”。此时收音已暂停。等页面提示「下一句复述完整口令」再开口。读提示也计入原来的 30 秒，不会延长时限。成功进入编码或预览准备阶段会听到简短提示。提交结果以页面和本地 Git 为准，结束对话后不再播报。未开启外放保护时，语音确认继续用屏幕提示。

**已核对 Spec，但没有出现四位数字时**，先看对话区是否显示「语音确认已开启」。切走标签页、授权到期或结束对话都会清除许可。若在普通对话中说出口令，项目只给文字提示，不向问答模型发送这句口令。先处理未整理的口述，结束对话，重新勾选「本次允许语音确认」，点「只开麦 · 允许语音确认」。已整理的 Spec 会留在同一服务里。核对当前版本，等朗读结束、页面提示可以说出操作，再重新说一次动作。不要复用旧数字。

每次数字仅供下一句使用，有效期最多 30 秒，确认句不超过 8 秒。普通流式口述仍可说到 180 秒。数字不朗读。等播报结束再确认。插话、错码、改口或版本变化后请核对新状态，重新说动作。屏显数字不能鉴别说话人。不要在其他人能看屏幕或向麦克风播放声音时开启。每次开麦最长五分钟，重新开麦需重新授权。

### 边聊边改 Spec

用上面的本机字幕开关启动。选好文件，前后端联调时两端都要选。勾选「边聊边改 Spec · 自动追问」，再点「只开麦」。它和「连续记录」二选一。每句定稿后自动整理。开着本机朗读时可以听到追问，直接插话回答即可。嘈杂时建议戴耳机，检测到回声会暂停朗读。

「原始转写」是本句定稿。「本机理解」显示这一轮对 Spec 的更新，「待补充」表示还有问题。实时字幕可能再变。显示「未更新」或「未核实」时请先核对卡片，别把旧卡当作新结果。参见[本机配对结果](../../docs/mandarin-asr/evaluation-astra.md)。

1. 说“给新增任务加个长度限制”。看到“最多允许多少个字符？”后，可以按平时语速说“嗯，我想的是十个字就行”。听错数字时明确说“我刚说错了，改成十五个吧”。“十个还是十二个”会保留问题。
2. 想改口就说“改成十二个”，然后补充“超过上限时后端返回 422，前端显示错误并保留输入”。只说“确认”不会执行。若网络中断，先核对最新卡片和待处理记录，再选择「继续澄清」或清空。
3. 检查目标、文件、行为、保留项、验收标准和差异。短答、同音字、多个修改对象和连续否定都可能让本机小模型误解。还有问题时先补充。只有批准编码后才把 Spec 和所选源码交给订阅版 Codex。
4. 联调项目在独立 worktree 生成候选。看过 Diff 和 API 源码再允许运行。试用时可以继续口述、订正，再核对下一版。满意后点「确认提交」只写入本地任务分支。

请让工具独占任务目录。用其他 Git 客户端刷新索引可能触发隔离保护，需要只读检查时用 `git --no-optional-locks status`。退出对话会清除尚未送出的口述，已经送交本机的整理可用任务的停止操作中断。

### 多轮口述整理 Spec

先选齐允许修改的文件。勾选「连续记录」，点「只开麦」。每次停下来校对后，需求会逐句列出。期间不取预览帧、不朗读回答。可先说“把新增任务按钮改成蓝色”，再说“保留文字和布局”，最后改口“颜色改成绿色”。核对原话、取消不需要的勾选，再说“整理一下方案”或点「整理 Spec」。手动停顿模式下，口令也需要点「说完了」。

一次可记 12 句，勾选的部分合计不超过 2400 字，每句至多 1500 字。成功后本批记录移出列表，选中的原话显示在「你的话」。继续口述会以上一版 Spec 为基础订正。仍有追问时请先补充。整理失败可重试，不会自动重发。退出、切走页面、改选文件或 5 分钟授权到期会清空未整理的口述。

本机整理只使用勾选的文字和已有方案，范围由服务端的文件选择决定。尤其要核对否定、数字和多次改口，模型可能漏掉细节。批准编码后才会将 Spec 与所选源码交给 Codex。原来单句「用这句起草」再生成 Spec 的订阅路径保持不变。

## 首版前开麦，听 Codex 进度

使用下方的 `--realtime local` 启动。需要支持麦克风的 Chrome、SenseVoice 和本机 Qwen3-VL。对话和语音合成使用本机模型。另行确认的 Spec 和代码生成使用已登录的 ChatGPT 订阅。没有订阅登录就停止，不切到付费 API。

首次建议点「试听本机语音」，再点「检测麦克风 · 5 秒」并说一句话。检测只在本页测音量，自动关麦。即使系统允许 Chrome 录音，浏览器也可能选中了无信号的虚拟声卡。检测时可查看实际设备，结束后在「输入设备」选内建麦克风，再测一次。选择只在当前页面生效，刷新后需重选。检测不会开始对话。

1. 先选齐文件。只想聊时可以直接点「只开麦」，不请求共享画面。若要改选文件，先结束对话。授权后检查电平是否随说话变化。戴耳机避免扬声器回声触发插话，每句最多 60 秒，停顿约半秒后显示整句转写。持续显示「正在听」时可点「说完了」，然后稍停。输入全为零时请结束对话并改选设备。
2. 说“标题改为今日清单，健康接口返回就绪，页面显示服务状态”。点「用这句起草」只带回原话。核对后点「生成 Spec」，检查需求，再批准编码。对话模型只提供建议，不能代你审批。联调项目还须检查候选和完整 API 再批准运行。
3. 勾选「播报进度」听任务阶段。播报使用浏览器本机中文语音，没有可用声音时看文字。说“现在什么进度”查询，开口就能打断当前声音。结束对话、隐藏页面或更换选区后需重新开启。勾选播报本身不会申请麦克风权限。
4. 上次成功的预览在后续编码时仍可交互。想让模型看画面，先结束纯语音，再点击「开启看图对话」并共享当前标签，按需重新勾选播报。可以保留一条口述，在预览就绪后带回。
5. 停止后台任务请说“先停下”，也可直接点停止按钮。等界面显示已取消后查看工作区。未收到用量时显示无回执，不能据此认定没有消耗。说“退出对话”只停止对话。识别不准确时直接用界面操作。
6. 第 2 版起，说“请回到上一版”并核对确认，或点「回退一版」。回退包含选中的代码、Spec 和 Diff，无法恢复 API 内存和外部副作用。满意后手动提交到独立任务分支，源分支保持不变。

说到 50 秒会提示收尾。超过一分钟请停顿，页面会尝试显示前一分钟的转写。未收全的句子不附图、不问模型、不执行口令，不能带回起草。转写仍限 500 个可显示字符，授权五分钟到期时清空本轮。停止、回退等口令请单独简短说出。

若听见自己的设备反复说同一句，可以取消「朗读回答」。本机会在疑似回声时自动取消该勾选，文字回答和继续口述仍可用，戴上耳机后可以重新勾选。若提示一直等待停顿，点「丢弃重说」丢弃当前语音或中断本次问答，再说完整一句。它不会取消后台编码，也不会续期授权。停止编码仍用「停止后台任务」。

故障排查和测量边界见[节点验收记录](../../docs/spoken-progress/tdd-astra.md)。禁止把其他人的声音、屏幕或秘密交给外部模型。

## 让视觉模型看预览，边编码边聊

在下面的操作中，预览项目仍须是可信的本机开发环境。先按下文准备 SenseVoice、Node.js 和前端依赖。看图对话从第一版成功的预览开始，首版需求和后续编码仍走原有 Codex 确认流程，可能消耗订阅额度。

### 本机模型

Apple Silicon Mac 在本目录运行以下命令。首次安装会从 [Qwen](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF) 和 [llama.cpp](https://github.com/ggml-org/llama.cpp/releases/tag/b13792) 下载约 1.55 GB 已固定版本的文件并校验到用户的 Application Support 目录。再次运行只核对已有内容。启动时不会下载，也不会自动切到外部服务。

```bash
python3.13 -B setup_vision.py
./Project.command --repo "/path/to/nodefun" --stack client --edit-api server/src/index.ts --realtime local
```

也可使用原有的 `--vite .` 项目。运行时用独立的 llama-server 进程与私有 Unix socket。macOS 必须提供 sandbox-exec，进程禁止 IP 联网。保持终端打开，按 Ctrl+C 停止。仅在本机识别、推理和播报；用户另行确认的 Spec 起草和编码仍使用 Codex。

### 在 Chrome 里使用

1. 选文件，口述首版，核对并批准，联调项目还需核对候选再批准运行。在出现预览后点击「开启看图对话」。授权共享当前标签页和麦克风。请先取得相关人员同意并移除敏感内容。
2. 操作预览并问“这里的主要按钮在哪儿”“这个布局对新用户友好吗”。本机识别每句最多 60 秒的语音，关联当下受限预览帧及最近三轮已完成的问答文字。预览滚出可见区域时仅用语音。插话立即停播并取消上轮输出。没有本机中文语音时显示文字。小模型可能误读小字、位置和颜色，请核对回答。
3. 「用这句起草」只带回你刚说的文字，先核对，再点生成 Spec。编码时可以继续讨论，点「记下这句」保留一条口述，回到预览后可「带回需求」。对话本身不会修改代码、批准或提交。
4. 说“现在什么进度”查询阶段。说“先停下”或点「停止后台任务」请求取消，等界面确认进程退出。点「结束对话」只退出看图对话。切换标签页、离线、撤权或五分钟到期也会结束对话并清除历史及未带回的笔记。
5. 说“回滚”查看可用范围。未发布时可返回上版。第 2 版起可点「回退一版」并确认，恢复上次成功的源码、Spec 和 Diff。单次快照用后即清除。API 变化会重启进程，无法还原内存、数据库或外部副作用。整个任务的丢弃和最终提交仍分别操作。

### 可选 OpenAI Realtime

此模式与本机模式分开启动，默认关闭。使用有 API 权限和额度的项目，在运行 Project.command 的 SenseVoice 独立环境中安装 `websockets==17.3`，仅在启动进程中安全提供 `OPENAI_API_KEY`，将上例的 `--realtime local` 换为 `--realtime openai`。不要把密钥写入项目或命令参数。浏览器需单独确认外发和费用。

云端模式每句仍限 8 秒。每次断句后仅向 OpenAI 发送本句音频、转写、可见时的预览帧、至多三轮对话文字、阶段名及版号。每轮一次 WSS 连接，接收模型的流式文字，由本机播报。已发送的数据与产生的费用无法撤回。当前只验过离线协议及本机 WSS 模拟服务，真实 API 调用尚未验收。详见[接口边界](../../docs/03-specs/api/realtime-preview-api-astra.md)和[实测记录](../../docs/realtime-preview/tdd-astra.md)。`--dialogue` 与 `--realtime` 二选一。

## 边操作预览边说

按下文准备本机语音环境、Chrome 和可信的 Vite 项目。在项目命令后加 `--dialogue`，默认关闭。例如在本目录运行

```bash
./Project.command --repo "/path/to/nodefun" --stack client --edit-api server/src/index.ts --dialogue
```

1. 按原流程选文件，口述第一项需求，核对 Spec 和候选，分别批准编码、运行。预览成功后，点击「开启实时对话」。只共享当前标签页，允许麦克风。请先取得相关人员同意，避免敏感信息。
2. 让预览保持可见，指向按钮说“把这个按钮改成蓝色，文字改成新增任务”。停顿约半秒，直接说“不对，改成深蓝色”。还可以问“现在改了什么”，或说“输入框为空时禁用添加任务按钮”。每句最多 8 秒。听到答复可直接插话。没有本机中文声音时看字幕。
3. 核对参考画面、卡片和 Diff。还没说清就继续补充。批准编码、批准运行后试用热更新。编码和候选审查时暂停采集。同一预览在授权有效时自动恢复，满意后手动提交。
4. 点「结束对话」或说“结束对话”。切走标签、离线、撤权或达到 5 分钟时结束，下次需主动重开。未收到回执时先核对状态，避免重发。

需要支持 Element Capture 的桌面 Chrome。每句在浏览器内取一帧供核对，控件按断句时指针下的名称和类别识别。本机根据文字、控件提示和已核验的预览版本整理常见改色、改名、显示位置和条件交互。不会用图像模型理解整屏。授权编码会把核对过的文字 Spec（可能含控件名称）和选中源码交给 Codex。复杂需求可结束对话后用原入口，手动框选需单独开启 `--visual` 和确认发送。参见[测试记录](../../docs/live-dialogue/tdd-astra.md)。

## 指着画面说需求

在下方任一种 `Project.command` 命令后加 `--visual`，用支持屏幕选择的 Chrome 打开本机控制台。默认关闭。举例用已准备好的全栈项目启动。

```bash
./Project.command --repo "/path/to/nodefun" --stack client --edit-api server/src/index.ts --visual
```

1. 选择要改的文件，口述“把这个按钮改成绿色，文字换成添加任务”。可以在第一轮说，也可以先试用预览，再继续口述。核对文字后，点「框选画面」。只想用文字时可直接点「仅用文字生成 Spec」。
2. 选择你有权分享的标签页或窗口。可选当前标签页，让需要的控件留在可见区域。应用只取一帧，随即停止共享，拒绝整屏或无法确认来源的画面。浏览器不支持或拒绝授权时，仍可用文字。
3. 在本机拖出选区，对照实际裁剪结果、转写和文件名。确认不含隐私、凭据且已征得相关人员同意，再点「确认发送选区并生成 Spec」。取消或过期后需重新选择。图像最长边最多 960 像素，框得太大可能看不清文字。
4. 点发送会把选区和本轮文字上下文交给 Codex，消耗订阅额度。反馈还会带上次 Spec 和累计 Diff。请先检查卡片是否准确指向目标，再按原流程批准、试用、继续口述或提交。

框选图仅用于一次独立的 Spec 会话，编码回合只收到批准后的文字和选中源码。图中信息可能进入文字、Diff 和提交。工具用私有临时 PNG 交接，调用退出时清理。强制杀进程可能留下文件，CLI 与服务方有各自的留存策略。仅用于可信本机项目。详见[协议](../../docs/03-specs/api/visual-feedback-api-astra.md)和[测试记录](../../docs/visual-feedback/tdd-astra.md)。

## 前后端联调 · 先核对候选再运行

使用 Node.js 24 或更新版本，按下节准备可信项目、预装依赖和本机语音环境。**只选择允许发给 Codex 的文件。** 项目、依赖、配置和生成的后端代码均可访问本机文件和网络。仅使用已审查、不会访问真实服务和持久数据的开发项目。不要使用包含密钥、用户数据或不可逆操作的 handler。

从本工具目录启动，参数相对 Git 根目录。拆分的 npm workspaces 例如 [nodefun](https://github.com/saxeum/nodefun/tree/8d32efc1241084813e799a3f39701f63e2666da8) 可直接选现有 TypeScript 入口。

```bash
./Project.command --repo "/path/to/nodefun" --stack client --edit-api server/src/index.ts
```

单应用项目沿用下节约束，在原命令后加 `--edit-api api/index.mjs`。应用位于子目录时写完整仓库相对路径，如 `--stack apps/shop --edit-api apps/shop/api/index.mjs`。省略 --edit-api 时保持仅前端修改。

1. 选择 1–3 份前端源码和后端入口。口述需求，例如「后端拒绝重复的任务名称，前端显示中文错误提示」。核对 Spec 后批准生成候选。这会把所选源码交给模型，消耗订阅额度。
2. 阅读本轮 Diff 和完整后端。每轮单独批准运行。拒绝会丢掉候选。首次批准运行后启动预览。点表单试用真实请求，继续口述反馈。
3. 替换 API 时，新 worker 从初始数据开始。React 更新与服务器切换之间存在时间差，请使用兼容旧客户端的改动。界面可能保留旧数据，必要时主动刷新。后端不变时沿用 worker。工具不会重放写请求。
4. 核对效果和累计 Git Diff 后再提交或丢弃。提交仅写入本机任务分支。服务退出后内存数据消失。

拆分布局只支持仓库根锁定的两个同级 npm workspaces。前端使用工具的固定 React 配置、可选 hono/client 和指向本机预览的 VITE_API_URL，不执行项目 proxy、plugins 和 scripts。API 单文件只导入受信 npm 包和内置模块。TS 只移除可擦除类型，不代替项目的类型检查。详见[联调协议](../../docs/03-specs/api/joint-edit-api-astra.md)及[测试记录](../../docs/joint-edit/tdd-astra.md)。

## 全栈项目 · 本机 Node API

**仅限你已经检查过的可信项目。** 批准后，工具会以当前用户权限执行项目配置、npm 依赖和 Node 后端。这些代码可以访问本机文件与网络。仅使用本机测试数据和没有外部副作用的 Web handler。不要连接真实数据库或使用生产凭据。Git worktree 隔离的是改动，无法隔离恶意代码。

按下节准备工具与模型，使用 Node.js 24 或更新版本。在可信的项目应用目录按已跟踪的 lockfile 预先安装包，例如 `npm ci --ignore-scripts --no-audit --no-fund`。安装前注意 npm ci 会重建该目录的 node_modules。工具本身不会安装包。确认 Git 工作区干净，再从本工具目录运行：

```bash
./Project.command --repo "/path/to/repository" --stack .
```

子项目把点换成 `apps/shop` 等应用相对路径。浏览器里只选可分享的组件和样式，口述、核对 Spec、批准执行。在页面里试用接口，继续口述要求修改，再次批准。检查页面和累计 Diff 后提交或丢弃。预览停止后内存中的业务数据也会消失。关闭浏览器标签不会立即停服。

- 保留下节客户端限制，额外读取已跟踪的 package.json、package-lock.json v3、vite.config.mjs 和 api/index.mjs。只编辑 src 中的前端源码。模型获得的内容与下节相同，不附带配置、API、凭据或实时业务数据。
- 和固定模式共用 React 与 Vite 版本。第三方前端包在 optimizeDeps.include 显式列出。配置仅支持指向 src 内目录的路径别名、JSON 标量常量和上述包名。按应用的 node_modules 核对直接依赖，预装依赖在会话期间必须保持不变。暂不支持 workspaces 或可选直接依赖。
- API 提供同源 JSON GET、POST。前端用 `fetch(import.meta.env.BASE_URL + "api/items", {credentials:"omit"})`。POST 还要使用 application/json。支持 React 的 onSubmit 和 preventDefault，禁止原生表单导航。禁止代理、外部 API 与任意启动脚本。可直接参考[入口示例](../../docs/fullstack-preview/api-astra.md)和[协议限制](../../docs/03-specs/api/fullstack-preview-api-astra.md)。

## React / Vite · 边试边改

在 Apple Silicon Mac 上准备 Git、Chrome、已登录 ChatGPT 的 Codex CLI、Python 3.13 和 Node.js 24。Node 需在系统路径、`/opt/homebrew/bin` 或 `/usr/local/bin`。从本目录安装一次，已有语音环境会复用。

```bash
python3.13 -B setup_speech.py
npm ci --prefix vite --ignore-scripts --no-fund --no-audit
./React.command
```

以后双击 [React.command](React.command) 打开[试用清单](../../examples/checklist/README.md)。使用其他可信、干净的本机 Git 仓库时，运行 `./Project.command --repo "/path/to/repository" --vite .`。子目录应用把点换成相对路径，例如 `--vite apps/web`。ZIP 无 Git 历史，需用 --repo 指向真实仓库。省略 --vite 保留下节的静态模式。

1. 选中应用 src 下 1–4 个可共享的 JS、JSX、TS、TSX 或 CSS 文件。试用清单可选 App.jsx 和 style.css。点“开始口述”，8 秒内说出需求，核对识别结果并生成 Spec。仍按下节的规则发送文字，反馈时还发送上版 Spec 和累计 Diff。
2. **每次点“批准修改并运行”都会把 Spec 与全部所选文件的完整现状发给 Codex，并允许浏览器运行项目与生成的代码。** 被引用的未选模块也会在本机加载。只在信任项目及其运行环境时使用。第一次批准后才创建独立 worktree，编译通过再启动 Vite。
3. 点页面里的控件，试试窄屏。看完后继续口述、核对并再次批准。上一版在反馈期间仍可用。同一进程在整批文件校验后发送 HMR，组件结构变化可能重置 React state。运行时的效果与错误要看实际页面。退出未知时保留现场，服务失效后不能提交。
4. 满意后“确认提交”只在本机任务分支生成一次提交。提交或丢弃前先停服。Ctrl+C 或 60 分钟没有控制台操作会停服并保留任务目录，预览里的点击和自动轮询不延长这一时间。

仅支持 [LLD 约定的客户端项目](../../docs/react-preview/lld-astra.md)。需要简单的 index.html 和 src 下的已跟踪模块，单份最多 64 KiB，合计最多 8 MiB。使用固定 React 19、React DOM 和 Vite 8，CSS 由 JS 模块导入。暂不支持其他包、CSS Modules、@import、url()、静态资源、项目插件、环境文件和后端。不运行项目的安装或启动命令。编译 TS 不做类型检查。

[验收标准](../../docs/react-preview/ac-astra.md) · [回归方法](../../docs/react-preview/tdd-astra.md)

## 真实项目 · 自由口述

在 Apple Silicon Mac 上按下节安装 SenseVoice，准备 Git、已登录 ChatGPT 的 Codex CLI 和 Chrome。检查 JavaScript 时还需要 Node.js。只使用可信、干净的本地 Git 仓库。双击 [Project.command](Project.command) 选择 CharADEs 本身。指定其他项目时，在本目录启动，例如：

```bash
./Project.command --repo "/path/to/your/repository"
```

加 `--no-open` 可手动打开打印的本机地址。只用一个标签页。ZIP 解压目录没有 Git 历史，启动时请另指定有历史的仓库。录音、修订、预览和提交都可用点击完成。

1. 逐个选择 1–4 份已跟踪、可分享的源码。要看页面效果，选择一个 HTML 和需要的 CSS。也支持 .py、.js、.mjs、.cjs。每份为 1–65536 字节的普通 UTF-8 文件。最多显示 500 个候选，沿用[路径约束](../../docs/project-voice/lld-astra.md#文件与授权边界)。请先核对文件中有无敏感内容。
2. 点击“开始口述”，允许麦克风，在 8 秒内说出需求。例如“把页面标题改成今日计划，标题颜色改成绿色”。语音在本机识别。核对文字，点击生成 Spec 才将转写、文件名和已有草稿发给 Codex。可以继续口述修订，追问未解决时不能批准。
3. **批准编码会把本版 Spec 和全部选中文件的当前完整源码发给 Codex。** 任务在仓库外的独立 worktree 里执行。范围从这里开始锁定。请勿用其他工具写入任务目录或操作其 Git index，部分 Git 读取也会刷新 index。
4. 看本地页面和累计 Git Diff。可以展开原生折叠控件，检查样式和文案。预览仅渲染受限 HTML、页面内的 style 块和所选 CSS，禁用脚本、表单提交、跳转和外联，不执行项目构建或启动命令。未链接的已选 CSS 也会附加到预览。页面依赖 JavaScript 时可能只有部分内容可见。未选 HTML 时仅提供 Diff。
5. 看完可以继续口述，例如“保留标题，只把颜色改成深蓝”。**反馈时点击生成 Spec 还会发送上次成功的卡片、入口名、轮次和累计 Diff，可能包含源码上下文。** 纯文字流程不会发送截图。每次推理都可能消耗订阅额度。重新批准才会在同一 worktree 上继续改动。点击“返回上版”放弃尚未应用的反馈。可在生成或编码时停止。
6. 满意后点击“确认提交”，所有轮次只生成一条本地任务提交，不合并、不推送。记下 SHA、分支和目录。丢弃会放弃整个未提交任务。核验失败时保留现场并按提示检查。关闭页面不会关闭服务，Ctrl+C 退出时保留 worktree，默认位于 `~/Library/Application Support/CharADEs/worktrees/`。

[验收方法](../../docs/preview-loop/ac-astra.md) · [无订阅回归](../../docs/preview-loop/tdd-astra.md)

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

## React/Vite 运行器本地回归

使用 Node.js 22.12+ 或 24、Chrome、Python 3.12+，在本目录运行。固定工具链安装在本工具的 vite 目录，运行器不会在目标工程安装依赖或执行它的 npm scripts。

```bash
npm ci --prefix vite --ignore-scripts --no-audit --no-fund
python3 -B -m unittest -q test_project_git test_project_model test_vite_process
NODE_PATH="$PWD/vite/node_modules" node vite_check.cjs
```

浏览器测试复制[试用清单](../../examples/checklist/)到临时目录，实际使用 Vite 与 Chrome，验证更新前后交互、访问限制、缓存、端口与退出。无语音或模型调用。回归使用开发依赖 playwright-core，只试用产品时可给 npm ci 加 --omit=dev。
