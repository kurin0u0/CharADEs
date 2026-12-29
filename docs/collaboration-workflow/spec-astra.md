# 项目初始化与协作流程 v2 · Spec

2026-12-29 事后补录，Astra。依据 [PR #1](https://github.com/kurin0u0/CharADEs/pull/1) 于 2026-12-23 合入的 [d27ec50](https://github.com/kurin0u0/CharADEs/tree/d27ec50cfd98755adcddff96ecbfcea294557f60)。原始树中有流程、项目规格和检查工具，缺少流程本身的节点目录与 ADR。

**目标**　让接手的 Agent 能从仓库找到产品目标、工作边界、派单方式和合并条件。Owner 能从需求追到对应的验收结果。

| 范围 | 可复核的产物 |
| --- | --- |
| 产品方向 | [项目 spec v0.1](../01-requirements/project-spec-opus.md) 中的用户故事、验收标准和四轮路线图 |
| 协作与审阅 | [角色及流程](../00-workflow/collaboration-process-opus.md)、[分支和文档规则](../00-workflow/agent-workflow.md)、[贡献指南](../../CONTRIBUTING.md) |
| 交付入口 | [GitHub 模板](api-astra.md)、[文档检查](../../tools/docs/check_docs.py)、[更新记录](../../CHANGELOG.md)、[项目入口](../../README.md) |

范围止于流程文件、模板与检查。#1 没有交付应用、改变业务数据或提供部署产物。按[规则 4](../00-workflow/agent-workflow.md#规则-4开发节点按需求算)核验这一流程节点，历史缺口单独列出。

[AC](ac-astra.md) · [TDD](tdd-astra.md) · [HLD](hld-astra.md) · [LLD](lld-astra.md) · [ADR 0016](../adr/0016-collaboration-baseline-astra.md) · [API 说明](api-astra.md)
