# 真实项目模式 LLD

- ProjectLab 持有 revision、锁、取消事件、阶段、转写、当前和上一份 Spec、任务句柄及各阶段用量。IDLE → LISTENING → TRANSCRIBED → SPEC_DRAFTING → AWAITING_APPROVAL → EXECUTING → PREVIEW_ALIGN → COMMITTED 或 ROLLED_BACK。[下表](#操作和阶段)定义全部合法操作。长操作交给后台线程，返回时复核取消和版本。录音和改选立即废止旧批准资格。
- 自由文本有长度上限。模型返回固定字段 goal、behavior、non_goals、acceptance、question，scope 由本地补上。question 非空或没有可执行的验收条件都不能批准。修订使用上一版及新转写，保留未涉及的约束，展示差异。模型输出仅按结构解析，拒绝重复键、多余字段、非法事件和工具调用。
- 选择器从当前 HEAD 枚举有限大小的已跟踪普通源码。排除链接、隐藏路径、敏感或数据目录及异常路径。固定仓库、分支、完整 HEAD、所选文件及其原文。approve 必须命中当前 revision，复核源工作区后才创建唯一任务路径和分支。
- 编码模型只返回原文和替换内容的列表。原文必须非空、唯一且不重叠，限制大小。应用前复核任务归属，原子替换一个普通文件。验证 Git 只出现预期字节和路径，做语法、git diff --check 检查，展示完整 Diff。确认提交前复查原分支和任务，再核对提交树与父节点。提交异常保留现场，不重试。
- 丢弃前确认分支、worktree、HEAD、index、工作区与本轮预期一致。出现额外文件、外部变动、子进程状态未知或提交结果不明即保留。不执行全仓 reset 或 clean。关服不会擅自丢弃真实任务。无数据库和迁移。

## 操作和阶段

草稿阶段集合 D 包含 IDLE、TRANSCRIBED（核对原文）和 AWAITING_APPROVAL。每次成功的写请求、识别完成及异步终态均推进 revision。未列出的动作、旧版本、字段不匹配返回 409 且不改变状态。状态读取不推进版本。

| 动作 | 起点 | 结果 |
| --- | --- | --- |
| select | D | 清空转写和全部草稿，换文件回 IDLE |
| listen | D，已选文件且无解码进行 | LISTENING。旧 Spec 只能作为下次修订上下文，立即失去批准资格 |
| cancel | LISTENING | IDLE，清空转写，保留修订上下文但旧 Spec 不可批准。迟到的解码返回 409 |
| /speech | LISTENING，单次独占 | 非空转写 → TRANSCRIBED，失败或空白 → IDLE 并提示重说 |
| draft | TRANSCRIBED | SPEC_DRAFTING → AWAITING_APPROVAL，含 question 的卡片只能修订、改选或重置 |
| approve | AWAITING_APPROVAL，完整、无待答问题 | EXECUTING → PREVIEW_ALIGN |
| stop | SPEC_DRAFTING 或 EXECUTING | STOPPING → CANCELLED。停止生成时不恢复旧版批准资格。停止编码时保留已有 worktree |
| commit | PREVIEW_ALIGN | 通过复核才进 COMMITTED，保留本地任务分支和 worktree |
| discard | PREVIEW_ALIGN、FAILED 或 CANCELLED，且有可安全清理的任务 | 清理成功 → ROLLED_BACK。失败保留现场并阻止重试 |
| reset | D、COMMITTED、ROLLED_BACK，以及无任务且确认退出的 FAILED 或 CANCELLED | 保留文件选择，清空当前会话回 IDLE。已提交的成果不变 |

生成、执行、停止或交付过程中出错进入 FAILED。未确认退出或提交结果不明时禁止 reset 和 discard。已开始的 commit 和 discard 串行执行，不允许中途取消。IDLE 中即使展示上版上下文也不能批准，必须重新转写并生成新版。

## 文件与授权边界

唯一工作目录根设在仓库外的 `~/Library/Application Support/CharADEs/worktrees/`，以随机子目录和独立 `feat/voice-<随机值>-astra` 分支执行，拒绝嵌入源目录。禁止选择路径中的链接、点开头的组件、data、recordings、traces、node_modules、vendor、dist、build 或名称中含 secret、credential、password、token、private_key 的文件。只列出 Git 100644 模式的 .py、.js、.mjs、.cjs 常规文件，路径最多 180 个 ASCII 字符，基线 1–65536 字节，UTF-8 文本且不含 NUL。文件名规则不构成脱敏保证，用户需确认有权共享文件。

转写去首尾空白后 1–500 字符。模型返回五个字符串，每项不超过 600 字符。只有 question 为空、goal / behavior / non_goals / acceptance 去空白后均非空、scope 匹配当前选择、revision 一致且基线未变时才能执行。模型缺信息时应返回明确问题。一次最多 8 处替换，结果非空且不超过 65536 字节。模型不指定路径、引用、命令或提交操作。

枚举最多 500 个候选路径，实际选择后、分享源码前验证字节。源基线用 Git status --porcelain --untracked-files=all 判定，允许 ignored 缓存。任务额外检查 ignored 和手工新增内容。Python 用隔离解释器的 compile 或 ast.parse，JavaScript 用 node --check 的标准输入，缺失检查器则失败。提交成功后保留分支与仓外 worktree，关服仍保留。

draft 与 approve 各只启动一次推理。仅向 CLI 传 HOME、PATH、LC_ALL，检查 ChatGPT 登录（5 秒），强制 chatgpt、只读、禁工具、搜索、插件、子任务和记忆。在空临时目录运行，联网仅用于正常的订阅服务通信。每阶段最长 60 秒，超时终止进程组。禁 API key、自动重试、充值和模拟回退。

## Core 实现

- `project.py` 中的 ProjectLab 只开放当前动作清单。state 返回独立快照。同步动作锁内复核版本。模型任务在锁外工作，stop 设事件，结束时锁内核对取消信号。执行期间只能 stop，不能另起工作线程。每次生成或执行记录独立耗时与用量。事件时间从本轮开始计算。
- `project_model.py` 将草稿和编码分别交给 `spoken.query`。单独的“确认并提交”等空指令本地追问。编码只接受 edits 数组的 old、new 字符串，对原始文本同时定位，拒绝重叠。模型不应猜字段，缺依据时应返回空列表并阻止写入。仍需人工核对语义。
- `project_git.py` 中的 Project 检查原分支、HEAD 和干净状态，拒绝 submodule、外部 filter、partial clone、隐藏修改的 index。Task 在审批后才分配。提交时重新检验目录清单、index、基线、文件内容、暂存树与预览的 Diff，commit-tree 生成单亲提交，update-ref 事务同时校验源引用及原任务引用。应用不修改源 index。遇到手工介入或进程无法确认退出时保留现场。
- 系统假设用户控制可信 Git 工具链及仓库配置，操作期间不允许其他进程并发写入任务目录。文件系统检查和替换之间不具备跨进程事务保证。JS 用本机 Node.js 的 --check，.mjs 指定 module、.cjs 指定 commonjs，.js 使用运行时标准输入的默认解析模式。

## 页面

Project.command 通过 project_server.py 绑定一个 Project，复用本机 HTTP 和语音处理器，独立限制可访问的静态资源。recorder.js 共用麦克风和 AudioWorklet 生命周期。project.js 根据 actions 开放按钮。写入期间暂停轮询，版本变化后短暂锁定关键动作，忽略迟到读取，回执失败只读恢复。模型文本和 Diff 均用 textContent 渲染。页面关闭不等于服务退出。

执行记录按服务端原顺序显示。每条消息前以事件的 ms 除以 1000，显示一位小数和“秒”。起点为本轮计时起点，选择文件或重置时重新计时。顶部阶段耗时和用量记录仍按阶段展示。
