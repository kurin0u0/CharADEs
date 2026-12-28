# 本地执行闭环 · API 说明

本节点新增进程内实验服务的 [HTTP 契约](../03-specs/api/local-loop-api-astra.md)，由 Core 实现，由实验页面和浏览器用例消费。只新增 `GET /state` 和 `POST /action` 这两个数据入口，静态页面按固定文件表读取。没有既有 API 兼容负担、生成的 schema 或数据库迁移。

可选语音、屏幕和相机在浏览器内工作。后端只收到动作、revision、步长或慢任务选项，不能接收媒体、文件路径或任意命令。实验用的 loopback Responses 是测试替身，不属于对外 API。事件顺序、取消和资源所有权见 [LLD](lld-astra.md)。
