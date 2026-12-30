# 一轮需求如何交接

本页是现有[协作流程](../00-workflow/collaboration-process-opus.md)的操作索引。示例采用 [M2 的第一项建议](../02-design/backend/m2-plan-astra.md)，立项前只在文档中保留草案。没有补开历史 Issue、代签评审或更改 GitHub 设置。

## 从需求到验收

| 阶段 | 输入与负责人 | 交接物与退出条件 | 卡住时 |
| --- | --- | --- | --- |
| 需求池 | Owner 提出问题，Claude 补[需求](../../.github/ISSUE_TEMPLATE/1-requirement.yml) | 用户、场景、成功指标、非目标、验收条件，Owner 定优先级 | 证据不足则用[数据需求单](../../.github/ISSUE_TEMPLATE/2-data-request.yml)明确抽检和授权 |
| 方案中 | Claude、Gemini、ChatGPT 独立提案，Claude 合成 | 取舍、依赖、风险与工作量，Owner 拍板 | 保留分歧与决策依据，不能把单方草案记成合成方案 |
| 待开发 | Claude 组织契约，按模块拆[派活单](../../.github/ISSUE_TEMPLATE/3-work-ticket.yml) | Spec、AC、TDD、HLD、LLD、ADR、API 说明及受影响的契约，更新 CHANGELOG 与 README，契约单先合 | 不适用项写原因。契约变化先更新契约 |
| 开发中 | 一张派活单、一个短分支、一个作者负责合入 | 从最新 main 开始，测试先覆盖失败路径，列出开关、回退与本地证据，按[模板](../../.github/pull_request_template.md)开 PR | 超过两天按原流程求助，保护未合入改动 |
| 审阅中 | 作者自查，独立审阅人看当前 head | 记录 SHA、结论、风险、阻塞项、修复提交与复查。解决对话、批准后核对同版本 CI，作者合并并删分支 | 新提交或 rebase 后复核变化，失败重测。分歧按流程交 Claude 或 Owner |
| 验收 | 逐条 AC 对照结果，Owner 核对体验 | 本地工具按规则 4 验收。部署类另走预发、灰度、全量、线上核实和发布报告 | 未通过项保留原证据，开关联修复单，复测通过再关闭需求 |

## 可沿用的 GitHub 做法

对照 Large-Lunch-Model [GitHub 原生协作 Spec](https://github.com/kurin0u0/Large-Lunch-Model/blob/fed24e4c1e3c7ce597fecde4def5bc3b7244287c/docs/github-native-workflow/spec-opus.md)及其[验收边界](https://github.com/kurin0u0/Large-Lunch-Model/blob/fed24e4c1e3c7ce597fecde4def5bc3b7244287c/docs/github-native-workflow/ac-opus.md)。可先按下列关系手动核对。

- 一个需求一个节点，可用一个 milestone 汇总。需求 Issue 下挂派活单，PR 正文只关闭对应派活单。表中阶段可作看板列。未有真实 Issue 时写明来源，不制造单号。
- 每张 PR 标清风险和涉及目录。普通单由符合条件的独立审阅方一审阅，本轮走 Antigravity。接口、数据、权限、算法按[风险与审阅规则](../00-workflow/collaboration-process-opus.md#62-风险等级)匹配第二位。涉及高危操作另需 Owner 手动批准。
- 同一账号下按原规则记录署名评论，附所审 head。转录标明来源。`@codex review` 触发的 connector bot 反馈是补充信号。GitHub 通知到 Gmail 只证明通知送达，审阅和 CI 仍查 PR。审阅原始材料只限可共享的代码与文档。
- 角色 GitHub App、独立权限的 review gate、ruleset、Projects 同步和配置漂移检查属后续治理选项。本轮未启用或验证这些能力。若引入，独立提案并验证旧 head、作者自审、伪造同名检查和缺少权限均不能放行。特权凭据不交给 PR 代码。

## 下一张派活单的示例

| 模板字段 | 拟填内容 |
| --- | --- |
| 所属需求与节点 | M2 终态与预览引导，拟用 `docs/completion-feedback/`。等 Owner 选定方案后再填真实 Issue |
| 负责人、目录 | 前端负责人，`tools/charades-lab/project.html`、`project.js`、`project.css` 和相应浏览器检查 |
| 任务与边界 | 展示预览入口及本地提交结果，直接复用服务端快照。保留旧操作，不增授权、不改变提交请求 |
| 完成标准 | [M2 方案](../02-design/backend/m2-plan-astra.md)中的 F1–F4。正常、断线、重复刷新、移动视口均提供证据 |
| 风险、开关 | 限展示为普通，无高危操作。涉及审批、协议或存储时退回契约重新分级。超出短单范围则先拆单或默认关闭 |
| 依赖与分支 | 契约已合、旧版失败用例可重现后再从 main 切 `feat/completion-feedback-opus`，实际作者变更时同步改后缀 |
| 退回条件 | 出现假成功、自动重发、泄露挑战或覆盖当前输入，阻断合并并退回修复 |

## 本机试用与审阅交接

- 每次给 Owner 交付可运行的 macOS 试用，都附可重复启动的脚本位置、可复制的 Terminal 命令、目标浏览器、停止与到期重开步骤。工作目录或临时端口变化后仍能使用。不能只给聊天链接、上次的 localhost 地址或临时目录中的脚本。检查脚本可执行位，实际启动一次 Google Chrome，标清需要本人操作的权限。参考[回看入口](../adr/0025-restartable-chrome-trial-astra.md)。
- Antigravity 的 Claude 配额与 Claude Code 的项目可用性分别核对。高风险复核优先用 Claude Code 中的 CharADEs 项目，仅提供公开 PR、base 和 head，要求只读。记录实际使用的模型、渠道和审阅结论。只有对应渠道确实不可用才依 Owner 指定的备选方案处理，另一个 Neon 会话须据实标为同模型复核。不得购买额度或以作者自查充当独立批准。
