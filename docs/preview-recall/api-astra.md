# #73 契约入口

[预览回看接口](../03-specs/api/preview-recall-api-astra.md)定义本机试用的组合限制、事件与失败行为。实验仅使用进程内选帧、读字和评分接口。契约合入不改变现有请求。

## #76 进程内接口

`createRecall().push({at, width, height, data})` 接收不可变 RGBA 与单调毫秒。宿主即使无新帧也必须调用 `expire(at)`，失效时 `clear()`。`take(at)` 一次性返回 `{kind, frame}`，仅单候选附帧。服务侧 `preview_recall.answer` 接收同名 kind 与可选 RGB，返回一条只读文字。此单不接 HTTP，不修改共享授权。

## #80 HTTP

[只读回看接口](../03-specs/api/preview-recall-api-astra.md)已接入。不会升级已有授权。客户端独立处理只读回复。

## #82 试用范围

`Recall.command` 无参数，退出码零表示正常结束或已处理重复启动，非零表示启动失败。内部单实例通知只支持请求重开，不接受 URL、路径、命令或媒体。现有项目模式 API 不变。试用收窄为[回看子集](../03-specs/api/preview-recall-api-astra.md)。

## #84 就绪与本机信任范围

[专用服务说明](../03-specs/api/preview-recall-api-astra.md)记录页面令牌和样例挂载消息。[单实例通知](lld-astra.md)与 HTTP 隔离，不向客户端发送地址或令牌。
