# ADR 0016 · 以需求串联协作单据和节点文档

2026-12-29 事后补录，Astra。记录 [#1](https://github.com/kurin0u0/CharADEs/pull/1) 已写入仓库的规则。本条编号按补录顺序分配，原始拍板经过未核实。

**背景**　一项口述开发需求可能依次交付契约、实现、测试和修复。需要长期保留同一组验收条件，也要能单独追踪每次改动。

**选项对照**　每张 PR 独立编写全部节点材料容易产生多份相互冲突的验收口径。只留 PR 讨论则需要从多条时间线重建一次需求。这两种做法仅供本次复核时比较。

**仓库采用的方式**　按[规则 4](../00-workflow/agent-workflow.md#规则-4开发节点按需求算)为同一需求维护一套节点文档，在契约单建立规格和测试设计，后续按改动更新。GitHub Issue 分需求、数据需求单和派活单，PR 关联派活单。无适用业务接口也在节点中保留说明。

**后果**　可沿派活单回到需求和验收条件，关闭子单时仍能保留整个需求。审阅人需要逐单检查文档是否同步。流程自身也受这条规则约束，#1 缺失的材料及核验边界见[流程节点 AC](../collaboration-workflow/ac-astra.md)。

**对照来源**　Large-Lunch-Model 的 [ADR 0022](https://github.com/kurin0u0/Large-Lunch-Model/blob/fed24e4c1e3c7ce597fecde4def5bc3b7244287c/docs/adr/0022-node-per-requirement-opus.md) 和 [ADR 0023](https://github.com/kurin0u0/Large-Lunch-Model/blob/fed24e4c1e3c7ce597fecde4def5bc3b7244287c/docs/adr/0023-issues-for-requirements-and-tickets-opus.md)。这里使用补录时的参考版本，CharADEs 的模板、审阅和权限仍由本仓库规则决定。
