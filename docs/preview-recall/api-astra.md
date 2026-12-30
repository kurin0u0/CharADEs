# #73 契约入口

[预览回看接口](../03-specs/api/preview-recall-api-astra.md)定义本机试用的组合限制、事件与失败行为。实验仅使用进程内选帧、读字和评分接口。契约合入不改变现有请求。

## #76 进程内接口

`createRecall().push({at, width, height, data})` 接收不可变 RGBA 与单调毫秒。宿主即使无新帧也必须调用 `expire(at)`，失效时 `clear()`。`take(at)` 一次性返回 `{kind, frame}`，仅单候选附帧。服务侧 `preview_recall.answer` 接收同名 kind 与可选 RGB，返回一条只读文字。此单不接 HTTP，不修改共享授权。

## #80 HTTP

[只读回看接口](../03-specs/api/preview-recall-api-astra.md)已接入。不会升级已有授权。客户端独立处理只读回复。
