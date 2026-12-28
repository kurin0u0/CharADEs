# 框选画面增量协议

仅开启 --visual 时 GET /state 增加 visual 布尔值 true，控制台获得自身的 display-capture 权限。旧的 [POST /action 和 /speech](project-voice-api-astra.md) 不接收图片，不改变上限。

POST /visual-draft 要求精确本机 Host、同源 Origin、X-Lab-Token、application/octet-stream 和当前 X-Lab-Revision。X-Lab-Width 与 X-Lab-Height 为 1 至 960 的十进制正整数，各字段只出现一次。正文为不带行填充的 8 位 RGB，按行自左向右、自上向下。要求唯一 Content-Length 精确等于宽 × 高 × 3，不接受压缩或分块传输。不传文件名、URL 或路径。

只允许尚可 draft 的 TRANSCRIBED 版本。成功消费后返回 200 状态快照，进入 SPEC_DRAFTING，之后按原状态机读取结果。格式错误 400，未开启、来源、媒体类型或令牌错误 403，阶段或版本冲突 409。请求未收到回执时只重读状态，不重放。
