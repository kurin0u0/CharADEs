# 实时对话架构

控制台管理独立的会话期限，麦克风经 AudioWorklet 和 VAD 断句，SenseVoice 在本机识别。使用 Chrome Element Capture 将视频源限制到本标签中只承载预览的元素。只在语音轮次取一帧用于本机核对。图像像素留在浏览器。Vite 仅在对话模式支持有范围限制的指向信息，跨源预览无控制台权限、无麦克风、无屏幕授权。

本地 Fast Path 把口述、画面上下文和实际预览版本整理成可核对的文字卡片。画面、控件文本与转写均为不可信数据。项目锁和 Git 校验负责绑定范围、上版卡片、累计 Diff 和 revision。仅显式批准后由已有 Slow Path 发送文字 Spec 与选中源码至 Codex。对话上下文不得自动进入外部服务。HMR 期间保留同一 iframe 和 worktree，任务终止后不重新开启采集。

Astra 负责实现及验证。持续采集、意图判断与审批边界由 Gemini 与 Claude 独立审阅。见 [ADR 0009](../adr/0009-live-dialogue-astra.md)。
