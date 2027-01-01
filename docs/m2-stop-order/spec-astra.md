# M2 · 在编码或候选 API 切换时停止

[需求 #87](https://github.com/kurin0u0/CharADEs/issues/87) · [契约单 #88](https://github.com/kurin0u0/CharADEs/issues/88) · [项目 Spec](../01-requirements/project-spec-opus.md) AC-4.2、5.1、6.1

用户正在试第 2 版。批准运行第 3 版，或确认退回第 1 版后，又按下 Stop。用户需要知道这次停止是否生效、第 2 版能否继续试、工作树是否需要保留。**一旦本轮 Stop 已受理，目标版本就不能再发布。** 无法证明候选已退出或发布结果可信时，保留现场并禁止继续写入。

## 候选 API 切换范围

- 主路径是已有稳定 React/Vite 联调预览，`run` 或 `undo` 需要替换 API worker。只停止这次后台操作。打断播报、结束语音会话、拒绝未运行的候选、丢弃整个任务各有原操作。
- 沿用 [候选单独批准](../adr/0007-joint-edit-astra.md) 和 [回退一版](../realtime-preview/lld-astra.md)。先核对 Spec、候选 Diff 与完整 API，再单独批准运行。回退须有可用快照并单独确认。Stop 不批准下一轮，也不撤销已提交的 Git 历史。
- 首版启动、仅改前端、编码 CLI 停止作为对照。只适用于可信、无外部副作用的本机测试项目。恢复针对受控源码、Spec、累计 Diff、预览和 API 行为，不恢复业务内存或外部状态。

## 交付边界

契约单 #88 基于 `2068eef` 约定判据。[实施单 #92](https://github.com/kurin0u0/CharADEs/issues/92) 从 `6103170` 开始，修复本机执行编排及页面对既有预览 Stop 回执的核对。保持 HTTP、控制管道、开关、批准、权限及存储不变。

运行时证据限新建隔离项目。Owner 在新的可信副本复验按钮与本机口令、断线恢复、前后端版本和真实编码 CLI 的停止及用量。父需求 #87 保持开放。

[验收标准](ac-astra.md) · [测试设计](tdd-astra.md) · [HLD](hld-astra.md) · [LLD](lld-astra.md) · [接口边界](api-astra.md) · [ADR 0027](../adr/0027-stop-order-astra.md)

## 编码期间的 Stop

[契约单 #96](https://github.com/kurin0u0/CharADEs/issues/96) 承接 [#94 清退记录](https://github.com/kurin0u0/CharADEs/issues/87#issuecomment-8247960100)。[实施单 #103](https://github.com/kurin0u0/CharADEs/issues/103) 覆盖首次生成和已有可用预览两种场景。用户能停住本次编码、核对已知用量和保留的工作树，再决定是否回到上一版或丢弃任务。只得到部分用量时，项目页面保持未知。分来源观测仅用于本机验收。

- 从 `ProjectLab.action` 的 `approve` 进入 `EXECUTING` 开始，包含创建任务、调用 CLI、模型在途、解析结果、准备预览和交付结果。受理 Stop 后不得再交出可运行的候选、应用编辑或触发提交。完成先赢时原 Stop 失效。候选的 `run` 和 `undo` 仍按 ADR 0027 独立裁决。
- [项目 Spec](../01-requirements/project-spec-opus.md) AC-4.2 要分别回答进程是否在 2 秒内优雅退出、实耗能否核实、现场能否恢复。AC-6.1 的 3 秒从另一次明确丢弃开始。对 AC-6.2 仅提供编码阶段耗时与 Token 证据，整链路、抽帧、其他模型和费用仍需单独验收。
- 只在新建合成仓库验真。真实 Codex CLI 连接本机 Qwen、真实 CLI 连接 fixture、受控进程及 Owner 亲验分别出结果。保留订阅模式及默认行为。本轮不访问订阅、付费 API、私人项目或采集设备，不推广到共享模型进程、远程推理或任意不受控工具。

[编码验收](ac-astra.md#编码停止验收) · [复现实验](tdd-astra.md#编码停止实验) · [ADR 0029](../adr/0029-codex-stop-accounting-astra.md) · [交付与回退](../05-delivery/codex-stop-accounting-astra.md)
