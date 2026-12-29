# 协作流程 v2 · HLD

2026-12-29 事后补录，Astra。按 [#1 的流程设计](https://github.com/kurin0u0/CharADEs/blob/d27ec50cfd98755adcddff96ecbfcea294557f60/docs/00-workflow/collaboration-process-opus.md)划分职责。下表描述约定的交接方式，历史执行情况见 [AC](ac-astra.md)。

| 阶段 | 谁把什么交给谁 | 退回条件 |
| --- | --- | --- |
| 需求与方案 | Owner 定优先级，Claude 领取。缺数据时 Gemini 补分析。Claude、Gemini、ChatGPT 独立出稿，Claude 合成给 Owner | 范围或排期尚未确定，回到合成方案 |
| 契约与开发 | Claude 出设计，Gemini 审交互，Claude 定契约并拆单。契约文档先合入，每张实现单从包含契约的主干出发 | 设计与实现不符时先更新契约 |
| 审阅与合并 | 作者开 PR，独立审阅方给结论。批准、检查全绿后作者合并 | CR 退作者修改并发回复查。分歧由 Claude 裁决，若是当事方或拿不准则交 Owner |
| 交付与反馈 | 需发布的功能由 Grok 负责预发、灰度、全量和回退，Owner 验收，Claude 核实并给报告。Gemini 分析，Claude 起草复盘，Owner 排下一轮 | 验收失败退单，指标异常关开关或回退。改库、动防火墙或删数据须 Owner 手动批准 |

本节点仅交付协作流程，按[不上线部署的完成条件](../00-workflow/agent-workflow.md#规则-4开发节点按需求算)判断。DeepSeek 可接手，已参与编写者仍须回避审阅。GitHub 保存单据和讨论，Git 保存版本化规格与测试，检查器只处理可机械验证的部分。
