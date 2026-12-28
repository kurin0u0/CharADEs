# 口述功能 HTTP 契约

只绑定 127.0.0.1 随机端口。所有请求核对 Host，写请求核对同源 Origin 和页面每次启动生成的 X-Lab-Token。不启用 CORS，不缓存。限可信本机单用户。

- `GET /state` 也需要 X-Lab-Token，返回[原快照](local-loop-api-astra.md)的阶段、版本、分支、事件、Diff、计时与用量等字段。新模式用 `step` 和 `limit` 表示需求，空草稿两者为 null。另含 `listening`、`transcript`（仅本轮内存）、`bundle`（未导出为空字符串）和布尔值 `can_discard`。退出未确认或交付待核对时禁止丢弃。无慢速选项。
- `POST /action` 只接受 application/json，1–512 字节，恰含字符串 action 和当前整数 revision。草稿期 `listen` 开新版本并废止旧卡片，`cancel` 撤销听写。合法新草稿才能 `approve`。执行中可 `stop`，预览可 `commit`，预览、取消或失败可 `discard`，已交付或已丢弃可 `reset`。无直接 revise、浏览器端指定数值或上传代码的接口。
- `POST /speech` 使用 application/octet-stream 和十进制 X-Lab-Revision。只接受单一 Content-Length，禁止 Transfer-Encoding 和重复的认证、类型、版本字段。正文为 16 kHz 单声道 PCM16LE，1 至 128000 个完整样本。仅当前听写版本可用一次。不接收文件名、编码容器或第三方 URL。

成功返回 200 和快照。400 为格式或大小错误，403 为来源、令牌、类型或写入目标错误，404 为读取目标不存在，409 为动作、版本或阶段冲突，500 为本机运行异常。错误对象只有 error 字段。听不清时可返回无有效草稿的快照，用户需重说。后台执行失败由 FAILED 阶段及 error 展示。丢失回执后读取状态，不重试 POST。
