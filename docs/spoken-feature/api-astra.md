# 口述功能接口说明

新启动入口独占随机端口，沿用 [local-loop](../03-specs/api/local-loop-api-astra.md) 的 HTTP 来源和令牌校验，扩展快照并新增限长音频输入。原模拟入口不接收音频，不得在运行时切换 provider。详见[接口契约](../03-specs/api/spoken-feature-api-astra.md)。没有持久 API、迁移或外部客户端兼容要求。
