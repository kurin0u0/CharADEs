# M1 审阅意见处理记录

按 [Large-Lunch-Model 处理记录](https://github.com/kurin0u0/Large-Lunch-Model/blob/fed24e4c1e3c7ce597fecde4def5bc3b7244287c/docs/github-native-workflow/review-resolution-opus.md)的做法，将问题、作者处理和复查证据放在一起。保留原 PR 的署名、所审提交和上下文。以下只做历史索引，Astra 未代替审阅人给出结论。

## 截至 #46

逐个检查 [46 个已合并 PR](../05-delivery/m1-traceability-astra.md) 的公开讨论。以评论正文开头的 `审阅结论：需修改` 和 `审阅结论：批准` 为计数单位。共 128 条，其中 21 条要求修改，涉及 14 个 PR。#2–#46 均能找到批准评论，#1 缺少按这一格式可查的结论。未计入单独的 inline 建议、connector bot 摘要和作者自查。

一条 CR 可含多个问题，一张单也可多轮变更。下表列出所有上述 CR 的原始链接、代表性处理和末轮可查的批准。统计用来找证据，不表示每个历史 head 均通过了今天的审阅规则。

| PR | 原始意见 | 处理与核验重点 | 批准记录 |
| --- | --- | --- | --- |
| [#2](https://github.com/kurin0u0/CharADEs/pull/2) | [CR](https://github.com/kurin0u0/CharADEs/pull/2#issuecomment-8140253744) | 统一契约先后顺序与冻结说明 | [Neon](https://github.com/kurin0u0/CharADEs/pull/2#issuecomment-8140286658) |
| [#3](https://github.com/kurin0u0/CharADEs/pull/3) | [CR1](https://github.com/kurin0u0/CharADEs/pull/3#issuecomment-8140483423) · [CR2](https://github.com/kurin0u0/CharADEs/pull/3#issuecomment-8140512859) | 修正 CLI 进程退出、管道清理与结果不确定时的保留策略 | [Neon](https://github.com/kurin0u0/CharADEs/pull/3#issuecomment-8140565258) |
| [#8](https://github.com/kurin0u0/CharADEs/pull/8) | [CR](https://github.com/kurin0u0/CharADEs/pull/8#issuecomment-8144381725) | 补齐项目状态、动作、大小上限和 worktree 边界 | [Neon](https://github.com/kurin0u0/CharADEs/pull/8#issuecomment-8144411448) |
| [#12](https://github.com/kurin0u0/CharADEs/pull/12) | [CR](https://github.com/kurin0u0/CharADEs/pull/12#issuecomment-8145807406) | 明确静态预览隔离与父页面 CSP | [Neon](https://github.com/kurin0u0/CharADEs/pull/12#issuecomment-8145837680) |
| [#13](https://github.com/kurin0u0/CharADEs/pull/13) | [CR](https://github.com/kurin0u0/CharADEs/pull/13#issuecomment-8146164731) | 修复丢弃子树中的伪标签影响后续内容，补四类元素回归 | [Neon](https://github.com/kurin0u0/CharADEs/pull/13#issuecomment-8146194049) |
| [#16](https://github.com/kurin0u0/CharADEs/pull/16) | [CR](https://github.com/kurin0u0/CharADEs/pull/16#issuecomment-8149104650) | 明确 Vite 服务失联时的迁移与动作优先级 | [Neon](https://github.com/kurin0u0/CharADEs/pull/16#issuecomment-8149140757) |
| [#17](https://github.com/kurin0u0/CharADEs/pull/17) | [CR](https://github.com/kurin0u0/CharADEs/pull/17#issuecomment-8149393300) | 预览退出状态未知时冻结，阻止再次准备或清理 | [Neon](https://github.com/kurin0u0/CharADEs/pull/17#issuecomment-8149598158) · [Opus](https://github.com/kurin0u0/CharADEs/pull/17#issuecomment-8149597761) |
| [#22](https://github.com/kurin0u0/CharADEs/pull/22) | [CR1](https://github.com/kurin0u0/CharADEs/pull/22#issuecomment-8157864718) · [CR2](https://github.com/kurin0u0/CharADEs/pull/22#issuecomment-8157865116) | 联调每轮都核对候选，前端单改也须单独批准运行 | [Neon](https://github.com/kurin0u0/CharADEs/pull/22#issuecomment-8157931482) · [Opus](https://github.com/kurin0u0/CharADEs/pull/22#issuecomment-8157931008) |
| [#24](https://github.com/kurin0u0/CharADEs/pull/24) | [CR](https://github.com/kurin0u0/CharADEs/pull/24#issuecomment-8163093936) | 明确带图任务的临时会话和禁止重放 | [Neon](https://github.com/kurin0u0/CharADEs/pull/24#issuecomment-8163116431) · [Opus](https://github.com/kurin0u0/CharADEs/pull/24#issuecomment-8163116812) |
| [#26](https://github.com/kurin0u0/CharADEs/pull/26) | [CR](https://github.com/kurin0u0/CharADEs/pull/26#issuecomment-8169584167) | 朗读仅使用已确认的本机中文声音，无可用声音时停用 | [Neon](https://github.com/kurin0u0/CharADEs/pull/26#issuecomment-8169600421) · [Opus](https://github.com/kurin0u0/CharADEs/pull/26#issuecomment-8169600782) |
| [#28](https://github.com/kurin0u0/CharADEs/pull/28) | [CR](https://github.com/kurin0u0/CharADEs/pull/28#issuecomment-8170564507) | 按 provider 区分发送的数据与授权条件 | [Neon](https://github.com/kurin0u0/CharADEs/pull/28#issuecomment-8170590304) · [Opus](https://github.com/kurin0u0/CharADEs/pull/28#issuecomment-8170590703) |
| [#30](https://github.com/kurin0u0/CharADEs/pull/30) | [CR](https://github.com/kurin0u0/CharADEs/pull/30#issuecomment-8171449397) | 将实时会话互斥与失效条件写入 HTTP 契约 | [Neon](https://github.com/kurin0u0/CharADEs/pull/30#issuecomment-8171471563) · [Opus](https://github.com/kurin0u0/CharADEs/pull/30#issuecomment-8171471870) |
| [#39](https://github.com/kurin0u0/CharADEs/pull/39) | [CR1](https://github.com/kurin0u0/CharADEs/pull/39#issuecomment-8175466448) · [CR2](https://github.com/kurin0u0/CharADEs/pull/39#issuecomment-8175676305) · [CR3](https://github.com/kurin0u0/CharADEs/pull/39#issuecomment-8175760030) · [CR4](https://github.com/kurin0u0/CharADEs/pull/39#issuecomment-8175770816) · [CR5](https://github.com/kurin0u0/CharADEs/pull/39#issuecomment-8175851869) · [CR6](https://github.com/kurin0u0/CharADEs/pull/39#issuecomment-8176037808) | 处理数字、改口和验收条件歧义，保留待确认项，禁止提前放行 | [Neon](https://github.com/kurin0u0/CharADEs/pull/39#issuecomment-8176405095) · [Opus](https://github.com/kurin0u0/CharADEs/pull/39#issuecomment-8176403751) |
| [#40](https://github.com/kurin0u0/CharADEs/pull/40) | [CR](https://github.com/kurin0u0/CharADEs/pull/40#issuecomment-8176935900) | 把语音挑战与消费绑定到同一会话、轮次和版本 | [Neon](https://github.com/kurin0u0/CharADEs/pull/40#issuecomment-8176964170) · [Opus](https://github.com/kurin0u0/CharADEs/pull/40#issuecomment-8176961425) |

## 如何核对一次修复

以 [#40](https://github.com/kurin0u0/CharADEs/pull/40) 为例。从 CR 取得当时的 head，对照复查 head 运行 `git diff 9b192cabe4 c9d17fc69a -- docs`。再查实现单 [#41](https://github.com/kurin0u0/CharADEs/pull/41) 的 [test_hands_free.py](../../tools/charades-lab/test_hands_free.py)，其中 `test_receipt_cannot_cross_turn_session_revision_or_action` 验证凭据不能跨轮次、会话、版本或动作复用。契约批准和运行证据分开核对。

## 现场反馈跟进

真人验收中追加的三次修复分别有[朗读复核](https://github.com/kurin0u0/CharADEs/pull/44#issuecomment-8179888705)、[普通会话复核](https://github.com/kurin0u0/CharADEs/pull/45#issuecomment-8180078828)、[提示音复核](https://github.com/kurin0u0/CharADEs/pull/46#issuecomment-8180296912)。余项见[现场验收单](../05-delivery/m1-acceptance-astra.md)。新 CR 应先在对应 PR 解决，跨节点问题再补索引。
