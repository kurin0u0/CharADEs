# 本机对话到候选的路径

1. 浏览器以纯语音授权进入澄清模式。Zipformer 提供临时字幕，SenseVoice 输出定稿。前端只让完整用户发言进入本机澄清，按序缓冲后续发言。
2. ProjectLab 在项目锁内核对当前状态和选区，在锁外让本机 Qwen3-VL 根据新口述、上一版卡片及其追问，返回对话答复或需求更新。UI 展示差异，朗读追问，允许补充。
3. Spec Approval Gate 独立于语音和推理。用户点击批准后交给既有 Codex CLI 适配器。CLI 在只读环境中生成结构化编辑，控制器检查并在隔离 worktree 应用。Vite 和 API 运行、版本回退和本地提交继续使用既有项目流程。

Astra 负责 tools/charades-lab 中模型编排、交互、审批衔接和测试。Antigravity 独立审阅，涉及意图算法与审批边界由 Claude 加审。
