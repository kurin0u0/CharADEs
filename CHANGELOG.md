# Changelog

一个需求从拍板到全量发布是一个开发节点（[规则 4](docs/00-workflow/agent-workflow.md#规则-4开发节点按需求算)）。每张单合并时在「未发布」末尾加一行；节点全量发布时，把属于它的行移到新的一节。不上线部署的节点（纯文档、流程或本地工具）合并时直接写在节点的标题下。格式：

```text
## 未发布
- <新增/变更/修复/移除>：<一句话>（#PR，节点 <node>）

## <日期> · <节点名> · <模型名>
- 新增 / 变更 / 修复 / 移除：……
- 节点文档：docs/<node>/
```

## 未发布

- 新增：README，顶部是固定的开场白，下面是每日更新；[项目 spec v0.1](docs/01-requirements/project-spec-opus.md)；从 [Large-Lunch-Model](https://github.com/kurin0u0/Large-Lunch-Model) 搬来的[多 Agent 协作流程](docs/00-workflow/collaboration-process-opus.md)、[提交规范](CONTRIBUTING.md)、PR 和 Issue 模板；CI 的 `repo-hygiene` 检查（#1）

## 2027-01-02 · 隔离验证短提示与待审卡变更 · Astra

- 新增[临时项目和本机合成验证](docs/preview-delta/isolated-results-astra.md)，覆盖单轮授权、口述和单帧指认、Git 漂移冻结、目标核对和两处字段变更。首轮原组任务命中 48/56，追加不受信页面 5/5，D6、D7 未通过。修正撤权、两棵树收尾复核、短时积压与数量追问，统一项目与发布归属检查，补齐挂载失配、准备回包断连和交付完成前的引用保护。按接收时的资格检查请求，读媒体前核验发布归属并独占本轮上传。核对从请求接收到写出完成的单调时序，清理取图期间超过 3000 ms 的旧图。隔离测量按原截止等待本次目标和草案交付，缺少证据则停止。补齐[第七批中断记录和后续停试回归](docs/preview-delta/isolated-results-astra.md#第七批-b-中断记录)。隔离测量在合成、推理、核对和采纳前检查停止通知，父进程核实退出和资源清退。未接入日常路由、UI 或用户设备（#112，节点 preview-delta）

## 2027-01-02 · 预览指认与增量 Spec 契约 · Astra

- 新增[本机预览反馈设计](docs/preview-delta/spec-astra.md)，约定独立同意、短提示指认、已应用 Spec 与累计 Diff 核对、最小字段变化、撤销及分层验收。补充[日常说法和反例](docs/preview-delta/tdd-astra.md#日常说法和拒绝对照)、单句 12 秒提示及[挂载、双端时限、样本准入、音画对齐和清退检查](docs/preview-delta/tdd-astra.md#交错与时序反例)。未开放新入口，旧回看仍只读（#97，节点 preview-delta）

## 2027-01-01 · 中文长句复听配置筛查 · Astra

- 新增[隔离筛查、失败回退与提前处理对照](docs/mandarin-asr/tail-results-astra.md)。三种候选均未通过，停止正式配对，保留原配置（#107，节点 mandarin-asr）

## 2027-01-01 · 中文长句复听与回退契约 · Astra

- 约定[复听配置筛查和同源配对验收](docs/mandarin-asr/tail-latency-astra.md)，分别核对超时、丢句、错误送达、重述和资源占用。提前处理限离线对照，运行时不变（#101，节点 mandarin-asr）

## 2026-12-31 · 编码停止、用量与恢复 · Astra

- 修复启动结果不明仍交付、异常退锁误受理 Stop、用量遗漏和恢复前漏查漂移。拒绝破损回执和未结束的工具调用，矛盾的终态不计完整用量。加入[本机 Codex 与 Qwen 隔离验收及分层记录](docs/m2-stop-order/tdd-astra.md#实施记录)（#103，节点 m2-stop-order）

## 2026-12-31 · 编码停止与用量契约 · Astra

- 约定[编码停止的先后顺序、进程退出、Token 计量与工作树恢复](docs/m2-stop-order/spec-astra.md#编码期间的-stop)，分开验证真实本机推理、CLI 配 fixture、受控进程与真人体验。运行时不变（#96，节点 m2-stop-order）

## 2026-12-31 · 中文自然口述对象核对 · Astra

- 修复部分连续动作、目标增减、归属对调与多候选指代的误采，沿用 `conflict`。记录[合成配对中的超时和重述增加](docs/mandarin-asr/natural-results-astra.md)，暂停扩大试用（#99，节点 mandarin-asr）

## 2026-12-31 · 中文自然口述冲突契约 · Astra

- 冻结[双向对象分歧、指代与同目标对照](docs/mandarin-asr/natural-speech-astra.md)，分开记录误采、误拦和范围外行为，约定本机声学与二次理解验证。运行时不变（#95，节点 mandarin-asr）

## 2026-12-31 · M2 Stop 与候选 API 切换 · Astra

- 修复发布异常退锁时仍受理旧 Stop、清退后漏查外部改动及候选起声跨版本误发 Stop 的问题。断线后只读核对任务、预览地址、发布方向与回退动作。[回归与时延记录](docs/m2-stop-order/tdd-astra.md)（#92，节点 m2-stop-order）

## 2026-12-31 · 中文复听对象核对 · Astra

- 修复 Chat 和 Notes + Prefer 在[限定句式](docs/mandarin-asr/lld-astra.md#第五轮--无数字发言的对象比较)中误采不同对象的问题，继续使用 `conflict` 提示核对，保留近音修复与单位补答（#91，节点 mandarin-asr）

## 2026-12-31 · M2 Stop 与候选 API 切换契约 · Astra

- 约定[停止与发布的事件顺序](docs/m2-stop-order/lld-astra.md)、[终态证据及故障测试](docs/m2-stop-order/tdd-astra.md)。现有协议与运行行为不变（#88，节点 m2-stop-order）

## 2026-12-31 · 中文复听对象冲突契约 · Astra

- 冻结 Chat 和 Notes + Prefer 的[双向对象冲突与近音对照](docs/mandarin-asr/tdd-astra.md#第五轮冻结矩阵)，复用现有 `conflict` 回执。实现另单交付（#86，节点 mandarin-asr）

## 2026-12-30 · 预览回看启动器 · Astra

- 修复聊天里的临时地址失效后无法重开的问题，增加[可重复启动的 Chrome 只读样例](tools/charades-lab/Recall.command)和[操作说明](docs/preview-recall/trial-astra.md)（#84，节点 preview-recall）

## 2026-12-30 · 预览回看启动契约 · Astra

- 补充[本机入口和审阅渠道](docs/05-delivery/iteration-playbook-astra.md)及[重开与隔离测试](docs/preview-recall/tdd-astra.md)（#82，节点 preview-recall）

## 2026-12-30 · 只读回看试用 · Astra

- 新增[独立的本机预览回看](docs/preview-recall/trial-astra.md)，限制起声前 3 秒、单帧识别和版本核对，切版或撤权后释放（#80，节点 preview-recall）

## 2026-12-30 · 本机中文口述 · Astra

- 修复[语气词误拦与字段上限理解](docs/mandarin-asr/neutral-results-astra.md)，补充长句提前复听的离线估计（#78，节点 mandarin-asr）

## 2026-12-30 · 预览回放 · Astra

- 新增[合成提示选择与本机模型评测](docs/preview-recall/r1-results-astra.md)，覆盖过期、撤销、不同提示接替及无证据拒答（#76，节点 preview-recall）

## 2026-12-30 · 预览回看契约 · Astra

- 新增[短提示对照、授权和交付顺序](docs/05-delivery/preview-recall-astra.md)，并冻结中文口述回归（#74，节点 preview-recall、mandarin-asr）

## 2026-12-30 · 语音与视频规划 · Astra

- 新增[下一步建议](docs/02-design/backend/voice-video-plan-astra.md)与[合成预览、语音决策对照](docs/02-design/backend/voice-video-observations-astra.md)，区分只读实验与后续增量 Spec 的验收边界（#71，M2–M3 规划）

## 2026-12-30 · 持续中文口述 · Astra

- 新增[长句、无文件对话和局部补答契约](docs/adr/0023-continuous-mandarin-astra.md)及 A7–A9 验收（#67，节点 `mandarin-asr`）
- 新增长句自动分段、空白项目本机对话和数值或单位补答，[本机验证与限制](docs/mandarin-asr/continuity-results-astra.md)（#69，节点 `mandarin-asr`）

## 2026-12-30 · 试用本机复听 · Astra

- 修复未选文件时的复听入口。增加[只读对照](docs/adr/0022-asr-check-astra.md)，提示一致、不同、超长和缺失结果。将「重新听」改为「丢弃重说」（#65，节点 `mandarin-asr`）

## 2026-12-29 · 本机中文语音与上下文理解 · Astra

- 新增[语音与语境理解契约](docs/mandarin-asr/spec-astra.md)、配对评测、部署与回退计划（#58，节点 `mandarin-asr`）
- 新增中文定稿的口语短答、订正和保留项校对，展示本轮理解与追问，提供[本机配对评测](docs/mandarin-asr/evaluation-astra.md)（#60，节点 `mandarin-asr`）
- 新增[独立复听契约](docs/adr/0020-local-acoustic-relisten-astra.md)、固定验证句、准入和回退条件（#61，节点 `mandarin-asr`）
- 新增本机 FireRedASR2 复听与会话内识别偏好，保留原始语音批准，记录[独立验证与重说](docs/mandarin-asr/acoustic-evaluation-astra.md)（#63，节点 `mandarin-asr`）

## 2026-12-29 · 预览入口与提交反馈 · Astra

- 新增 [M2.1 契约](docs/completion-feedback/spec-astra.md)、交互设计、交付分工、部署和回退计划（#50，节点 `completion-feedback`）
- 新增当前版预览入口、本地提交反馈和断线后的只读核对，覆盖按钮及语音路径（#52，节点 `completion-feedback`）
- 修复带上限前缀的短答未生效、口头核对重开追问的问题，区分待答与就绪提示（#54，节点 `spec-conversation`、`hands-free`）

## 2026-12-29 · M1 交付记录 · Astra

- 新增 [M1 整体验收与文档索引](docs/m1-delivery/spec-astra.md)，补录[协作流程节点](docs/collaboration-workflow/spec-astra.md)、审阅处理与真人验收，更新 CI 覆盖说明并提出 M2 设计草案（#47，节点 `m1-delivery`）

## 2026-12-29 · 全栈项目发现与联调 · Astra

- 节点文档：[stack-discovery](docs/stack-discovery/spec-astra.md)
- 新增：启动发现、路由关联、预览请求观测和真人口述验收契约（#42）。
- 新增：从可信 npm 仓库发现启动入口、前端页面到 Hono 的调用关系与按预览版本隔离的 HTTP 状态（#43）。

## 2026-12-29 · 口述定位与语音审批 · Astra

- 节点文档：[hands-free](docs/hands-free/spec-astra.md)
- 新增：本机文件推荐、范围澄清、语音分步审批到本地提交的契约（#40）。
- 新增：从本机分析 React 源码到独立分支语音提交，支持口述选候选、澄清后逐步确认编码、运行和提交（#41）。
- 修复：重开普通对话后，确认口令被交给问答模型。启用语音审批功能的项目会拦截这些口令并提示重新授权（#45）。
- 修复：语音确认全程静默。外放保护和朗读开启时增加看屏幕、开始编码和准备预览的固定提示，不读口令、数字或凭据（#46）。

## 2026-12-29 · 对话式需求澄清 · Astra

- 节点文档：[spec-conversation](docs/spec-conversation/spec-astra.md)
- 新增：本机自动澄清、追问、增量修订与独立审批的契约（#38）。
- 新增：本机自动追问、短答和改口订正，支持在交互预览中继续澄清并逐版批准（#39）。

## 2026-12-29 · 流式字幕与多轮需求 · Astra

- 节点文档：[stream-notes](docs/stream-notes/spec-astra.md)
- 新增：本机流式字幕、思考停顿、长句分段与多轮 Spec 契约（#35）。
- 新增：本机 Zipformer 增量字幕、可选思考停顿、最长三分钟整轮分段校对和自动化验收（#36）。
- 新增：连续记录、逐轮筛选、语音或按钮触发本机 Spec 整理、口述订正及停止恢复（#37）。

## 2026-12-29 · 语音进度与真实后台编码 · Astra

- 节点文档：[spoken-progress](docs/spoken-progress/spec-astra.md)
- 新增：首轮纯语音、进度播报和真实 Codex 联调契约（#30）。
- 新增：首版前本机语音、独立麦克风检测与设备选择、轻声断句、进度播报和插话仲裁、真实 Codex 与 Vite 联调验收及离线 CI（#31）。
- 修复：本机对话在手动断句后可能反复识别播报回声，增加朗读开关和「重新听」，减少语音切换时的页面重绘（#32）。
- 修复：本机实时对话连续口述超过 8 秒会整句丢失。现在每句可说 60 秒，超长时只显示前段转写（#33）。
- 修复：无预览帧时本机助手容易将两次不同的需求都回答成预览尚未加载（#34）。
- 修复：短回声会把本机追问截在第一个字。确认插话后再停播，提供可选外放保护和完整重听（#44）。

## 2026-12-29 · 实时视觉模型与后台控制 · Astra

- 节点文档：[realtime-preview](docs/realtime-preview/spec-astra.md)
- 新增：实时视觉对话、并发停止与单步回滚契约（#28）。
- 新增：本机 Qwen3-VL、可选 OpenAI Realtime 适配器、流式回答与插话、后台口述笔记和停止、单步回滚及 CI 回归（#29）。

## 2026-12-29 · 预览中的实时对话 · Astra

- 节点文档：[live-dialogue](docs/live-dialogue/spec-astra.md)
- 新增：实时对话的采集范围、语音轮次、增量 Spec 和时延验收契约（#26）。
- 新增：可选实时对话在本机断句、取预览帧、核对累计 Diff 并更新增量 Spec，保留编码、运行和提交确认。补充 CI，并修正重复请求头测试对已关闭连接的多余 shutdown（#27）。

## 2026-12-29 · 框选画面生成 Spec · Astra

- 节点文档：[visual-feedback](docs/visual-feedback/spec-astra.md)
- 新增：画面框选、逐次授权、模型输入范围和回收的节点契约（#24）。
- 新增：本机框选、带图生成 Spec 和跨回合隔离，在已有全栈应用验证增量需求与热更新（#25）。

## 2026-12-29 · 前后端联调 · Astra

- 节点文档：[joint-edit](docs/joint-edit/spec-astra.md)
- 新增：前后端联调的两次确认、热更新、工作区隔离和真实项目验收契约（#22）。
- 新增：联调模式、npm workspaces 准入、运行前确认、后端热切换和真实项目回归（#23）。

## 2026-12-28 · 全栈项目预览 · Astra

- 节点文档：[fullstack-preview](docs/fullstack-preview/spec-astra.md)
- 新增：全栈预览契约、逐轮授权、后端生命周期和外部 Git 项目的验收标准（#20）。
- 新增：`--stack` 支持可信 npm 项目的 Vite 配置子集、同源 Node API 和跨轮交互，附独立 Git 应用实测及 CI 回归（#21）。

## 2026-12-28 · React 交互预览 · Astra

- 节点文档：[react-preview](docs/react-preview/spec-astra.md)
- 新增：React 交互预览、HMR、授权与进程回收的节点契约（#16）。
- 新增：固定 React/Vite 工具链、候选编译、按版本发布的工作区预览、示例与浏览器回归（#17）。
- 新增：React.command 和 --vite 会话，支持多轮口述、同页 HMR、服务失效处理与一次提交（#18）。
- 新增：在实际口述任务分支交付 React 清单的批量勾选与重置，加入筛选、进度和窄屏回归（#19）。

## 2026-12-28 · 预览与口述迭代 · Astra

- 节点文档：[preview-loop](docs/preview-loop/spec-astra.md)
- 新增：跨文件修改、静态页面预览、口述反馈与一次提交的契约（#12）。
- 新增：多文件模型回执、增量修改、静态 HTML/CSS 渲染、累计 Diff 复核与最终单次提交（#13）。
- 新增：项目页接入多选、受限静态预览、继续口述、返回上版、累计 Diff 和最终一次提交（#14）。
- 新增：两轮口述生成项目页“项目预览”标记，记录真实模型验收与完整页面的 Chrome 回归（#15）。

## 2026-12-28 · 真实项目口述开发 · Astra

- 节点文档：[project-voice](docs/project-voice/spec-astra.md)
- 新增：自由口述、Spec 纠偏、单文件授权与真实 worktree 的契约（#8）。
- 新增：自由文本 Spec、单文件修改、任务分支、预览和提交保护，以及无模型开销的 CI 回归（#9）。
- 新增：Project.command 和独立项目页面。核对口述、修订 Spec、批准编码、预览、停止、丢弃、确认本地提交。两个入口共用录音模块（#10）。
- 新增：项目执行记录显示本轮经过的秒数，精确到一位小数。用项目口述入口修改 CharADEs 自身并提交到真实 worktree（#11）。

## 2026-12-28 · 口述功能 · Astra

- 节点文档：[spoken-feature](docs/spoken-feature/spec-astra.md)
- 新增：口述需求、本机识别、真实 Codex 生成与离线提交的实验契约（#5）。
- 新增：口述需求门控、受限 Codex 代码生成、行为验证和可恢复 Git bundle（#6）。
- 新增：独立 Mac 入口、SenseVoice 本机识别、语音生成卡片、双确认与端到端验收（#7）。

## 2026-12-28 · 本地执行闭环实验 · Astra

- 节点文档：[local-loop](docs/local-loop/spec-astra.md)
- 新增：[M1 可行性评估](docs/02-design/backend/m1-feasibility-astra.md)和本地执行闭环实验契约，明确确认、停止、临时提交、丢弃和独立验收条件（#2）。
- 新增：本地执行实验 Core，含一次性批准、真实 Codex CLI 与模拟 provider、Git 隔离、停止、Diff 校验、临时提交和丢弃（#3）。
- 新增：计数器交互实验、进度播报与插话打断、可选本机媒体自检，以及不使用真实设备的浏览器回归（#4）。
