# 文档目录

文档按开发流程环节分文件夹，编号即阅读顺序。每个环节先读“规范 / 定稿”，再按需看提案与评审。

| 文件夹 | 环节 | 放什么 |
| --- | --- | --- |
| [00-workflow](00-workflow/) | 协作流程 | 角色分工、每张单的流程、发布审批，Agent 分支、提交、PR 规则 |
| [01-requirements](01-requirements/) | 需求与规划 | 项目 spec、User Stories、路线图；数据报告放 `data-reports/` |
| [02-design](02-design/) | 方案设计 | 各方向的设计提案、合成方案与设计稿；按 `frontend/`、`backend/` 等方向分 |
| [03-specs](03-specs/) | 规范与契约 | 已定稿、可据以实现和验收的规范；按 `frontend/`、`api/`、`data/` 分 |
| `04-reviews` | 评审 | 代码与方案的同行评审记录 |
| [05-delivery](05-delivery/) | 开发、交付与部署 | 本地开发、CI/CD、发布要求；发布报告放 `releases/` |
| `06-post-launch` | 上线后 | 上线后的数据分析和复盘 |

没有链接的文件夹还没建，写第一份文档时再建。

## M2 · Stop 与候选 API 切换

[Spec](m2-stop-order/spec-astra.md) · [AC](m2-stop-order/ac-astra.md) · [测试设计](m2-stop-order/tdd-astra.md) · [HLD](m2-stop-order/hld-astra.md) · [终态与事件顺序](m2-stop-order/lld-astra.md) · [API 影响](m2-stop-order/api-astra.md) · [ADR 0027](adr/0027-stop-order-astra.md)

[编码停止与用量](m2-stop-order/spec-astra.md#编码期间的-stop) · [ADR 0029](adr/0029-codex-stop-accounting-astra.md) · [交付与独立验收](05-delivery/codex-stop-accounting-astra.md)

## #73 · 从短提示指认到增量 Spec

[Spec](preview-delta/spec-astra.md) · [AC](preview-delta/ac-astra.md) · [测试设计](preview-delta/tdd-astra.md) · [HLD](preview-delta/hld-astra.md) · [LLD](preview-delta/lld-astra.md) · [API 影响](preview-delta/api-astra.md) · [HTTP 契约](03-specs/api/preview-delta-api-astra.md) · [ADR 0031](adr/0031-preview-delta-astra.md) · [交付安排](05-delivery/preview-delta-astra.md) · [A 与 B 隔离记录](preview-delta/isolated-results-astra.md)

## #73 刚才那条提示

[试用步骤](preview-recall/trial-astra.md) · [规格与验收](preview-recall/spec-astra.md) · [ADR 0024](adr/0024-preview-recall-astra.md) · [ADR 0025 启动入口](adr/0025-restartable-chrome-trial-astra.md) · [交付](05-delivery/preview-recall-astra.md) · [#55 口述回归](mandarin-asr/neutral-differences-astra.md)

## M2–M3 产品规划建议

[从口述到看懂预览操作](02-design/backend/voice-video-plan-astra.md) · [本机语音与画面对照](02-design/backend/voice-video-observations-astra.md) · [M2 原计划](02-design/backend/m2-plan-astra.md)

## #55 本机中文口述与上下文理解

[第七轮长句复听与超时回退](mandarin-asr/tail-latency-astra.md) · [配置筛查结果](mandarin-asr/tail-results-astra.md) · [配对验收](mandarin-asr/ac-astra.md#第七轮验收) · [ADR 0030](adr/0030-mandarin-relisten-latency-astra.md) · [交付与退出](05-delivery/mandarin-asr-astra.md#第七轮交付)

[第六轮分流与本机配对实测](mandarin-asr/natural-results-astra.md) · [自然口述冲突与同目标对照](mandarin-asr/natural-speech-astra.md) · [本机合成语音计划](mandarin-asr/natural-speech-astra.md#本机合成语音计划) · [ADR 0028](adr/0028-natural-speech-targets-astra.md)

[无数字对象冲突与近音对照](mandarin-asr/tdd-astra.md#第五轮冻结矩阵) · [ADR 0026](adr/0026-asr-object-conflicts-astra.md)

[Spec](mandarin-asr/spec-astra.md) · [AC](mandarin-asr/ac-astra.md) · [TDD](mandarin-asr/tdd-astra.md) · [HLD](mandarin-asr/hld-astra.md) · [LLD](mandarin-asr/lld-astra.md) · [API 影响](mandarin-asr/api-astra.md) · [ADR 0019](adr/0019-local-speech-context-astra.md) · [ADR 0020](adr/0020-local-acoustic-relisten-astra.md) · [ADR 0021](adr/0021-local-asr-preference-astra.md) · [ADR 0022](adr/0022-asr-check-astra.md) · [ADR 0023](adr/0023-continuous-mandarin-astra.md) · [独立复听评测](mandarin-asr/acoustic-evaluation-astra.md) · [长句与补答验证](mandarin-asr/continuity-results-astra.md) · [交付计划](05-delivery/mandarin-asr-astra.md) · [合成配对结果](mandarin-asr/evaluation-astra.md)

## M2.1 预览入口与提交反馈

[Spec 与任务安排](completion-feedback/spec-astra.md) · [AC](completion-feedback/ac-astra.md) · [TDD](completion-feedback/tdd-astra.md) · [交互稿与 HLD](completion-feedback/hld-astra.md) · [LLD](completion-feedback/lld-astra.md) · [API](completion-feedback/api-astra.md) · [ADR 0018](adr/0018-read-only-reconciliation-astra.md) · [交付计划](05-delivery/completion-feedback-astra.md)

## M1 交付与下一步

- **查验收**　[M1 总览](m1-delivery/spec-astra.md) · [真人验收单](05-delivery/m1-acceptance-astra.md) · [13 条产品 AC](m1-delivery/ac-astra.md) · [复验 SOP](05-delivery/m1-runbook-astra.md)
- **查设计**　[HLD](m1-delivery/hld-astra.md) · [LLD](m1-delivery/lld-astra.md) · [API](m1-delivery/api-astra.md) · [TDD](m1-delivery/tdd-astra.md) · [ADR 0017](adr/0017-acceptance-evidence-astra.md)
- **查历史**　[节点、PR 与测试矩阵](05-delivery/m1-traceability-astra.md) · [审阅意见处理](m1-delivery/review-resolution-astra.md)
- **下一轮**　[M2 技术草案](02-design/backend/m2-plan-astra.md) · [协作交接与派活单示例](05-delivery/iteration-playbook-astra.md)

## 00 协作流程

- 协作流程节点补录 · [Spec](collaboration-workflow/spec-astra.md) · [AC](collaboration-workflow/ac-astra.md) · [TDD](collaboration-workflow/tdd-astra.md) · [HLD](collaboration-workflow/hld-astra.md) · [LLD](collaboration-workflow/lld-astra.md) · [API](collaboration-workflow/api-astra.md) · [ADR 0016](adr/0016-collaboration-baseline-astra.md)

- [多 Agent 协作流程 v2（Opus）](00-workflow/collaboration-process-opus.md)：角色泳道、需求到上线后的六个阶段、每张单的合并闭环；原图 [collaboration-flow.webp](00-workflow/collaboration-flow.webp)
- [Agent 分支、提交与文档命名规则](00-workflow/agent-workflow.md)，包括 README 固定区的规则
- 需求、数据需求单、派活单用 GitHub Issue 模板，PR 用 [PR 模板](../.github/pull_request_template.md)

## 01 需求与规划

- [项目 spec v0.1（Opus）](01-requirements/project-spec-opus.md)：目标、不做什么、功能优先级、六个用户故事与验收标准、五层架构、状态机、四轮路线图、待决策的问题

## 02 方案设计

- [M1 可行性与工作量评估（Astra）](02-design/backend/m1-feasibility-astra.md) · 独立草案和本地实验记录

## 本地执行闭环

- [Spec](local-loop/spec-astra.md) · [AC](local-loop/ac-astra.md) · [TDD](local-loop/tdd-astra.md) · [HLD](local-loop/hld-astra.md) · [LLD](local-loop/lld-astra.md)
- [ADR 0001](adr/0001-local-loop-fixture-astra.md) · [API 说明](local-loop/api-astra.md) · [HTTP 契约](03-specs/api/local-loop-api-astra.md)

## 口述功能

- [Spec](spoken-feature/spec-astra.md) · [AC](spoken-feature/ac-astra.md) · [TDD](spoken-feature/tdd-astra.md) · [HLD](spoken-feature/hld-astra.md) · [LLD](spoken-feature/lld-astra.md)
- [ADR 0002](adr/0002-spoken-feature-astra.md) · [API 说明](spoken-feature/api-astra.md) · [HTTP 契约](03-specs/api/spoken-feature-api-astra.md)

## 真实项目口述开发

- [Spec](project-voice/spec-astra.md) · [AC](project-voice/ac-astra.md) · [TDD](project-voice/tdd-astra.md) · [HLD](project-voice/hld-astra.md) · [LLD](project-voice/lld-astra.md)
- [ADR 0003](adr/0003-project-voice-astra.md) · [API 说明](project-voice/api-astra.md) · [HTTP 契约](03-specs/api/project-voice-api-astra.md)

## 预览与口述迭代

- [Spec](preview-loop/spec-astra.md) · [AC](preview-loop/ac-astra.md) · [TDD](preview-loop/tdd-astra.md) · [HLD](preview-loop/hld-astra.md) · [LLD](preview-loop/lld-astra.md)
- [ADR 0004](adr/0004-preview-loop-astra.md) · [API 说明](preview-loop/api-astra.md) · [HTTP 契约](03-specs/api/preview-loop-api-astra.md)

## React 交互预览

- [Spec](react-preview/spec-astra.md) · [AC](react-preview/ac-astra.md) · [TDD](react-preview/tdd-astra.md) · [HLD](react-preview/hld-astra.md) · [LLD](react-preview/lld-astra.md)
- [ADR 0005](adr/0005-react-preview-astra.md) · [API 说明](react-preview/api-astra.md) · [HTTP 契约](03-specs/api/react-preview-api-astra.md)

## 全栈项目预览

- [Spec](fullstack-preview/spec-astra.md) · [AC](fullstack-preview/ac-astra.md) · [TDD](fullstack-preview/tdd-astra.md) · [HLD](fullstack-preview/hld-astra.md) · [LLD](fullstack-preview/lld-astra.md)
- [ADR 0006](adr/0006-fullstack-preview-astra.md) · [API 说明](fullstack-preview/api-astra.md) · [HTTP 契约](03-specs/api/fullstack-preview-api-astra.md)

## 前后端联调

- [Spec](joint-edit/spec-astra.md) · [AC](joint-edit/ac-astra.md) · [TDD](joint-edit/tdd-astra.md) · [HLD](joint-edit/hld-astra.md) · [LLD](joint-edit/lld-astra.md)
- [ADR 0007](adr/0007-joint-edit-astra.md) · [API 说明](joint-edit/api-astra.md) · [HTTP 契约](03-specs/api/joint-edit-api-astra.md)

## 框选画面生成 Spec

- [Spec](visual-feedback/spec-astra.md) · [AC](visual-feedback/ac-astra.md) · [TDD](visual-feedback/tdd-astra.md) · [HLD](visual-feedback/hld-astra.md) · [LLD](visual-feedback/lld-astra.md)
- [ADR 0008](adr/0008-visual-feedback-astra.md) · [API 说明](visual-feedback/api-astra.md) · [HTTP 契约](03-specs/api/visual-feedback-api-astra.md)

## 语音进度与真实后台编码

- [Spec](spoken-progress/spec-astra.md) · [AC](spoken-progress/ac-astra.md) · [TDD](spoken-progress/tdd-astra.md) · [HLD](spoken-progress/hld-astra.md) · [LLD](spoken-progress/lld-astra.md)
- [ADR 0011](adr/0011-spoken-progress-astra.md) · [API 说明](spoken-progress/api-astra.md) · [HTTP 契约](03-specs/api/spoken-progress-api-astra.md)

## 实时视觉模型与后台控制

- [Spec](realtime-preview/spec-astra.md) · [AC](realtime-preview/ac-astra.md) · [TDD](realtime-preview/tdd-astra.md) · [HLD](realtime-preview/hld-astra.md) · [LLD](realtime-preview/lld-astra.md)
- [ADR 0010](adr/0010-realtime-preview-astra.md) · [API 说明](realtime-preview/api-astra.md) · [HTTP 契约](03-specs/api/realtime-preview-api-astra.md)

## 预览中的实时对话

- [Spec](live-dialogue/spec-astra.md) · [AC](live-dialogue/ac-astra.md) · [TDD](live-dialogue/tdd-astra.md) · [HLD](live-dialogue/hld-astra.md) · [LLD](live-dialogue/lld-astra.md)
- [ADR 0009](adr/0009-live-dialogue-astra.md) · [API 说明](live-dialogue/api-astra.md) · [HTTP 契约](03-specs/api/live-dialogue-api-astra.md)

## 流式字幕与多轮需求

- [Spec](stream-notes/spec-astra.md) · [AC](stream-notes/ac-astra.md) · [TDD](stream-notes/tdd-astra.md) · [HLD](stream-notes/hld-astra.md) · [LLD](stream-notes/lld-astra.md)
- [ADR 0012](adr/0012-stream-notes-astra.md) · [API 说明](stream-notes/api-astra.md) · [HTTP 契约](03-specs/api/stream-notes-api-astra.md)

## 对话式需求澄清

- [Spec](spec-conversation/spec-astra.md) · [AC](spec-conversation/ac-astra.md) · [TDD](spec-conversation/tdd-astra.md) · [HLD](spec-conversation/hld-astra.md) · [LLD](spec-conversation/lld-astra.md)
- [ADR 0013](adr/0013-spec-conversation-astra.md) · [API 说明](spec-conversation/api-astra.md) · [HTTP 契约](03-specs/api/spec-conversation-api-astra.md)

## 口述定位与语音审批

- [Spec](hands-free/spec-astra.md) · [AC](hands-free/ac-astra.md) · [TDD](hands-free/tdd-astra.md) · [HLD](hands-free/hld-astra.md) · [LLD](hands-free/lld-astra.md)
- [ADR 0014](adr/0014-hands-free-astra.md) · [API 说明](hands-free/api-astra.md) · [HTTP 契约](03-specs/api/hands-free-api-astra.md)

## 全栈项目发现与联调

- [Spec](stack-discovery/spec-astra.md) · [AC](stack-discovery/ac-astra.md) · [TDD](stack-discovery/tdd-astra.md) · [HLD](stack-discovery/hld-astra.md) · [LLD](stack-discovery/lld-astra.md)
- [ADR 0015](adr/0015-stack-discovery-astra.md) · [API 说明](stack-discovery/api-astra.md) · [HTTP 契约](03-specs/api/stack-discovery-api-astra.md)

## 新文档放哪里

节点文档按[规则 4](00-workflow/agent-workflow.md#规则-4开发节点按需求算) 放在 `docs/<node>/`，技术决策统一放在 `docs/adr/`。各阶段产出放哪里见[协作流程第 10 节](00-workflow/collaboration-process-opus.md#10-产出放哪里)，其他材料按下列步骤归档。

1. 先判断环节：数据报告放 `01-requirements/data-reports/`；三份方案、合成方案和设计稿放 `02-design/<方向>/`；定稿、可验收的放 `03-specs/<方向>/`；评审记录放 `04-reviews/`；发布报告放 `05-delivery/releases/`；上线后的分析和复盘放 `06-post-launch/`。
2. 文件名保留模型后缀（`-opus`、`-neon`、`-astra`），见 [Agent 规则](00-workflow/agent-workflow.md)。
3. 新增或移动文档时同步更新本页，并检查相对链接。
