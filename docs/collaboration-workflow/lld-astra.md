# 协作流程 v2 · LLD

2026-12-29 事后补录，Astra。原有[合并流程](../00-workflow/collaboration-process-opus.md#63-合并闭环)规定如何判定审阅与合并，以下区分人工判断和程序检查。

## 单据和审阅

一条需求可以有多张派活单。派活单通过 `requirement` 引用需求和节点，通过 `depends` 表达前置工作。PR 正文中的 `Closes` 只指向派活单，避免提前关闭整个需求。遇到主干冲突时由作者 rebase 并重测。

先排除写过该 PR 代码的角色。首位按 Gemini、DeepSeek、Claude、ChatGPT 顺序取可用者。接口、数据、权限、算法改动还要另一位独立审阅者，优先相关领域负责人。两位不能重合。没人可选交 Owner 指定。CR 回到提出意见的一方复查，涉及另一方已审范围时同时复查。以各审阅位最新结论核对，模板不会自动阻止合并。

## 静态检查

| [check_docs.py](../../tools/docs/check_docs.py) 入口 | 校验和失败处理 |
| --- | --- |
| `tracked_markdown`、`check_links` | 默认枚举 Git 已跟踪的 Markdown。检查本地目标和锚点，跳过外部 URL |
| `check_readme` | 开头固定区标记、每日更新标题格式和日期倒序。无法鉴别修改人 |
| `check_flow_prose`、`check_flow_diagrams` | 以检查器内录入的文字核对正文及两个 Mermaid 区段。图形连线需人工复核 |
| `check_templates`、`check_form` | 核对 PR 标题段和 Issue 表单字段。默认缺少 PyYAML 会报错 |

`main` 汇总错误并以状态码 1 表示检查失败，全部通过返回 0。无数据库迁移、并发写入或业务事务。更改模板字段时需同步检查器和[反例](tdd-astra.md)。
