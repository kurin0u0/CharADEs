# M2 · 在候选 API 切换时停止

[需求 #87](https://github.com/kurin0u0/CharADEs/issues/87) · [契约单 #88](https://github.com/kurin0u0/CharADEs/issues/88) · [项目 Spec](../01-requirements/project-spec-opus.md) AC-4.2、5.1、6.1

用户正在试第 2 版。批准运行第 3 版，或确认退回第 1 版后，又按下 Stop。用户需要知道这次停止是否生效、第 2 版能否继续试、工作树是否需要保留。**一旦本轮 Stop 已受理，目标版本就不能再发布。** 无法证明候选已退出或发布结果可信时，保留现场并禁止继续写入。

## 范围

- 主路径是已有稳定 React/Vite 联调预览，`run` 或 `undo` 需要替换 API worker。只停止这次后台操作。打断播报、结束语音会话、拒绝未运行的候选、丢弃整个任务各有原操作。
- 沿用 [候选单独批准](../adr/0007-joint-edit-astra.md) 和 [回退一版](../realtime-preview/lld-astra.md)。先核对 Spec、候选 Diff 与完整 API，再单独批准运行。回退须有可用快照并单独确认。Stop 不批准下一轮，也不撤销已提交的 Git 历史。
- 首版启动、仅改前端、编码 CLI 停止作为对照。只适用于可信、无外部副作用的本机测试项目。恢复针对受控源码、Spec、累计 Diff、预览和 API 行为，不恢复业务内存或外部状态。

## 交付边界

契约单 #88 基于 `2068eef` 约定判据。[实施单 #92](https://github.com/kurin0u0/CharADEs/issues/92) 从 `6103170` 开始，修复本机执行编排及页面对既有预览 Stop 回执的核对。保持 HTTP、控制管道、开关、批准、权限及存储不变。

运行时证据限新建隔离项目。Owner 在新的可信副本复验按钮与本机口令、断线恢复、前后端版本和真实编码 CLI 的停止及用量。父需求 #87 保持开放。

[验收标准](ac-astra.md) · [测试设计](tdd-astra.md) · [HLD](hld-astra.md) · [LLD](lld-astra.md) · [接口边界](api-astra.md) · [ADR 0027](../adr/0027-stop-order-astra.md)
