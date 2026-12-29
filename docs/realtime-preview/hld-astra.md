# 前后台并行

复用 [实时对话](../live-dialogue/spec-astra.md) 的 Element Capture、VAD、本机识别和本机中文播报。新增独立的实时会话，明确显示 provider、计时、当前转写、流式答复、结束与停止。旧授权不能迁移。模型适配器严格遵守[唯一载荷清单](../03-specs/api/realtime-preview-api-astra.md)。临时历史仅保留有限文字，不落盘。模型不持有工具、文件、执行或审批通道。

慢路径继续由 ProjectLab 和隔离任务负责。会话控制与模型 I/O 不持有后台执行锁。后台只接受版本核对通过的操作。聊天与口述笔记不直接改正在运行的 Spec。后台处理期间关联上一版已成功预览。预览不可见时不传帧，明确提示。任务身份改变必须结束会话。

持续外发、进程取消与回滚由 Gemini 和 Claude 独立审阅。见 [ADR 0010](../adr/0010-realtime-preview-astra.md)。
