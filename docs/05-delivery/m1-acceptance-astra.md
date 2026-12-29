# 第一轮本地验收单 · 2026-12-29

**验收结论　Owner 接受本地功能交付。** 真实项目副本中完成一次前后端改动并落到本地任务分支。真人三次语音批准只核到两次。第三次批准方式未核实，保留为 [A5 待复验项](../stack-discovery/ac-astra.md)。不需要对已成功的任务再次提交。

## 环境和版本

- 一人使用真实麦克风、浏览器、本机 ASR 与澄清模型、已有 Codex 订阅。可信 npm 双 workspace 副本，React/Vite + Hono，空选区启动，无远端。
- 会话从 [#43](https://github.com/kurin0u0/CharADEs/pull/43) 的实现开始。为保留 Spec，服务进程未随修复重启。期间刷新过页面，前端资源可能来自不同提交。[#44](https://github.com/kurin0u0/CharADEs/pull/44) 至 [#46](https://github.com/kurin0u0/CharADEs/pull/46) 分别有回归记录。完整真人流程仍需在同一干净 SHA 上复测。

## 现场核对

| 现场步骤 | 可复核的结果 | 判定边界 |
| --- | --- | --- |
| 定位与澄清 | 从 `IDLE` 开始，三轮草拟，卡片选中两个文件，最后没有待答问题 | 证明本例完成澄清。未测端到端时延 |
| 确认编码 | 语音确认请求成功，进入 `EXECUTING`，随后出现 `AWAITING_RUN` | 真实 Codex 生成候选。此时仍需审核运行 |
| 确认运行 | 第二次语音确认请求成功，进入 `RUNNING_PREVIEW`，随后 `PREVIEW_ALIGN` 第 1 版 | 有可交互的页面。未验证本次连续改版 |
| 交互 | Owner 接受长度限制和重名提示的页面效果。5 条静态关联中实测 4 条，两条 GET 为 200，POST 先 201 后 409，PATCH 为 200 | 未单测本次候选的超限响应，未观察 DELETE。状态码不能独立证明业务规则 |
| 提交 | 终态 `COMMITTED`。任务分支新增且只新增 1 个提交，父提交等于源 HEAD。变更仅 React 页面和 API 入口，源目录和任务目录均干净 | 本地 Git 通过。未观察到第三份语音消费回执，提交方式未知。没有推送或合并源分支 |

## 试用问题与处理

| 现象 | 处理与核验 | 余项 |
| --- | --- | --- |
| 追问文字完整，播放中途停止 | [#44](https://github.com/kurin0u0/CharADEs/pull/44) 增加外放保护与重听，见[播报 AC](../spoken-progress/ac-astra.md) | 分开验证外放与耳机，保护中语音暂停 |
| 重开后把审批当普通问答 | [#45](https://github.com/kurin0u0/CharADEs/pull/45) 显示授权状态，普通会话拦截保留口令 | 必须重新显式授权 |
| 编码、运行阶段缺少声音提示 | [#46](https://github.com/kurin0u0/CharADEs/pull/46) 增加条件式固定提示，[浏览器测试](../hands-free/tdd-astra.md)检查超时和回声 | 真人听感待核 |
| 准备预览时找不到页面，提交后像卡住 | 运行中与就绪有不同状态。提交成功会停预览并结束收音 | [M2 首单](../02-design/backend/m2-plan-astra.md)改进终态可见性和预览引导 |

[合成语音试验](../hands-free/ac-astra.md)单独完成过三次批准及 422、201、409 验证。[脚本联调](../stack-discovery/ac-astra.md)复用过补丁。两者均不填补本次真人记录。此处归档一次本地验收，不涉及预发、灰度、全量发布或线上签字。
