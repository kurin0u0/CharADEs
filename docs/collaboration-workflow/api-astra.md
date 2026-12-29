# 协作流程 v2 · API 说明

2026-12-29 事后补录，Astra。**业务 API 变更**　本节点无此项。#1 只引入协作文件和检查工具，无业务 HTTP 路由、事件协议或数据迁移。以下记录人和工具实际使用的输入输出。

| 入口 | 输入 | 下游用途 |
| --- | --- | --- |
| [需求](../../.github/ISSUE_TEMPLATE/1-requirement.yml) | `ask` 必填，补用户、问题、验收条件、指标 | Owner 定稿后在标题加 P0 至 P3，进入需求池 |
| [数据需求单](../../.github/ISSUE_TEMPLATE/2-data-request.yml) | 关联需求、数据范围、抽检条件必填，另列来源、标注、交付与合规 | Gemini 核实来源和授权后处理，仓库只收合规报告 |
| [派活单](../../.github/ISSUE_TEMPLATE/3-work-ticket.yml) | 关联需求、负责人、任务、风险等级必填，另列目录、完成标准、风险类别、高危操作、开关、分支、依赖 | 负责人按单开发，审阅方核对风险与验收范围 |
| [PR 模板](../../.github/pull_request_template.md) | 派活单、节点、改动、测试、风险、开关、文档与审阅位 | 独立审阅结论留在 PR 评论，首行用 `审阅结论：批准` 或 `审阅结论：需修改（CR）`，末尾署角色、模型后缀和审阅位 |

检查命令为 `python3 tools/docs/check_docs.py [--skip-yaml] [文件 ...]`。指定文件仅限定链接检查范围。跳过 YAML 会漏掉 Issue 表单检查，完整验收使用默认参数。退出码见 [LLD](lld-astra.md)。
