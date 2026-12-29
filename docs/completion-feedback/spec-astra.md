# M2.1 · 预览入口与本地提交反馈

[需求 #48](https://github.com/kurin0u0/CharADEs/issues/48) · [契约单 #49](https://github.com/kurin0u0/CharADEs/issues/49) · [项目 Spec](../01-requirements/project-spec-opus.md) US-3、US-5、US-6 · [M2 草案](../02-design/backend/m2-plan-astra.md)

## 目标与范围

用户能在当前操作区知道哪一版可试、是否已提交、收音是否结束。请求中断时能安全核对结果。最终在全新可信副本中用真人麦克风批准编码、运行和提交，对照 Git 验证。起点见 [M1 验收单](../05-delivery/m1-acceptance-astra.md)。

- 准备期间解释进度。当前 React/Vite 预览可用才提供页内入口，保留正在操作的 iframe。用户主动定位时才移动焦点。
- 以本地任务分支和短 SHA 给出结论，保留完整 SHA、位置与累计 Diff。展示实际收音和预览状态。按钮与语音使用同一判据。
- 丢失、超时、无效或冲突的回执均先读当前状态。未核实前不报告成功、不代为批准、不重发写请求。用户能重新核对并保留现场。
- 不改审批协议、模型、工作区操作、存储、网络权限、默认开关或部署设施。无新增遥测。不自动推送或合并用户项目。异步事件总线、语音打断指标、任务恢复专项留给后续节点。

## 责任与任务安排

Owner 选择 [M2 草案](../02-design/backend/m2-plan-astra.md)第一项并要求先文档后开发。本轮采用 Owner 指定的两方协作，Astra 负责文档、实现、测试和本机交付，Antigravity 中的 Gemini 独立审阅，Owner 负责三次授权与体验验收。未另行组织三份独立提案。若改变接口、权限、数据或算法，先停止扩项，退回高风险契约，按[协作流程](../00-workflow/collaboration-process-opus.md)加第二位独立审阅。重大分歧交 Claude 或 Owner。

| 顺序 | 工作与负责人 | 进入条件与交付凭证 |
| --- | --- | --- |
| D1 契约 | Astra 写设计、AC、TDD、交付安排。Gemini 核对交互、故障语义与可测性 | #49 只改 Markdown，设计、ADR 和接口影响明确，独立批准和 CI 通过后作者合入 |
| D2 实现 | Astra 在 `tools/charades-lab/` 先写失败用例，再改浏览器页面、样式和逻辑 | D1 在 main 后开派活单，从最新 main 切独立分支。记录失败基线、回归和截图外的可复核证据，覆盖 F1–F4 |
| D3 本机部署 | Astra 核对实现 head、main 合并树与 CI，干净目录按锁文件准备环境，隔离冒烟 | D2 独立审阅、复查、CI、合并。实际工具版本与启动范围在 #48 留档 |
| D4 真人验收 | Owner 操作，Astra 仅核对最小状态与 Git。按钮用独立对照任务 | 通过 F5 后更新 AC 与结果。失败保留 #48，关联修复单，固定新版本重测。完成前不关闭父需求 |

预计展示与故障验证合计约 2 个工程日，等待评审与真人时间另计。单个 PR 串行推进。后续单号从 [#48 时间线](https://github.com/kurin0u0/CharADEs/issues/48) 追溯。每次修订记录理由、新 head、复查和最终 CI。部署、停止、回退及不通过处置见[交付计划](../05-delivery/completion-feedback-astra.md)。

[AC](ac-astra.md) · [测试设计](tdd-astra.md) · [HLD 与交互稿](hld-astra.md) · [LLD](lld-astra.md) · [API](api-astra.md) · [ADR 0018](../adr/0018-read-only-reconciliation-astra.md) · [变更](../../CHANGELOG.md) · [入口](../../README.md)
