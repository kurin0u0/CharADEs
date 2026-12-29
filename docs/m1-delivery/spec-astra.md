# M1 交付基线 · 第一次真人验收

2026-12-29 补录 · 维护者 Astra · 本地工具 · 代码基线 [#46](https://github.com/kurin0u0/CharADEs/pull/46)（`70f5def`）

**Owner 接受第一轮本地功能交付。** 开发者在已有 React + Hono 项目中口述一个小需求，回答追问，核对候选，操作预览，最终在独立任务分支得到一条提交。下一步先让用户能明确判断「已提交」和「结果待核对」，再做 M2 并发与停止验收。最后一次提交的输入方式仍待单独复验。

| 我想知道 | 入口 |
| --- | --- |
| 交付了什么，哪些目标还没达到 | [验收单](../05-delivery/m1-acceptance-astra.md) · [6 个 User Story 与 13 条 AC](ac-astra.md) |
| 从哪里查代码和决策 | [15 个功能节点与 PR](../05-delivery/m1-traceability-astra.md) · [HLD](hld-astra.md) · [LLD](lld-astra.md) · [API](api-astra.md) |
| 如何重做验收、处理失联 | [测试设计](tdd-astra.md) · [真人 SOP](../05-delivery/m1-runbook-astra.md) |
| 过程是否可追溯 | [流程起点](../collaboration-workflow/spec-astra.md) · [审阅处理](review-resolution-astra.md) · [ADR 0017](../adr/0017-acceptance-evidence-astra.md) · [变更记录](../../CHANGELOG.md) |
| 下一张单做什么 | [M2 技术草案与排期](../02-design/backend/m2-plan-astra.md) · [交接与派单](../05-delivery/iteration-playbook-astra.md) |

## 验收对象

沿用[项目 Spec 第 8 节](../01-requirements/project-spec-opus.md#8-路线图)。用户不写 Prompt 或代码即可交付小功能。准备依赖、打开可信项目、系统授权、操作业务页面和人工核对属于试验前提与用户行为。全程三次都用语音批准是 [stack-discovery A5](../stack-discovery/ac-astra.md) 的加严路径，单独判定。

| 阶段 | 需要交付 | 不通过的条件 |
| --- | --- | --- |
| 说清需求 | 说明启动依据与候选文件，口述补齐目标、行为、边界、验收条件 | 仍有追问就可批准，或把临时字幕当授权 |
| 生成候选 | 核对最新卡片后才建独立任务、调用一次编码流程，展示 Diff 和完整后端候选 | 自动运行候选、未经确认发送源码、污染源目录 |
| 看效果 | 另行批准运行，本机交互，对照实际路由，可继续改口和重审 | 把静态路由当实测，沿用上一版批准 |
| 满意再交付 | 只提交当前任务分支，核实父提交、文件范围、提交数与源目录 | 未批准写入、重复提交、自动合并或推送 |

## 适用范围

- 本次使用本地 Web、麦克风、本机语音与澄清模型、已有 Codex 订阅、Git worktree 和受支持的 npm 项目。前台在本机推理，批准编码后选定源码和任务上下文会发给订阅服务。没有使用另计费的 Realtime API。
- 屏幕与 Diff 对齐有独立试验。本轮纯语音审批和看图会话分别测试。不声称支持任意项目脚本、生产数据库、摄像头、双引擎或无人值守提交。
- 这份文档把既有契约和结果连起来。原 PR 的设计、AC 和提交时间仍可独立查阅。本轮没有新增产品接口、数据采集、部署或 GitHub 管理配置。
