# ADR 0002 · 本机语音与受限 Codex 代码生成

2026-12-28，适用于 [spoken-feature](../spoken-feature/spec-astra.md)。

**背景**　模拟响应无法证明真实推理，浏览器本机中文包也不一定存在。需要不打字地生成一个可保存的实际功能。

**选择**　短句用本机 sherpa-onnx 与 [SenseVoice int8 权重](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models)。真实 Codex 使用现有 ChatGPT 登录。只允许模型提出单行实现，由本地程序验证和应用。保留默认模拟入口用于无费用回归。

**取舍**　云端实时语音需要额外认证和原始媒体外发。开放 Agent 自由操作工作目录会扩大权限。本轮限制在有上限的计数器，代价是固定语法、需安装模型、不能验收通用编程和视频理解。Git bundle 支持离线取回结果，避免接管用户已有项目。
