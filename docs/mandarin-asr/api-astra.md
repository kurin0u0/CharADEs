# API 影响

沿用[流式字幕](../03-specs/api/stream-notes-api-astra.md)、[澄清](../03-specs/api/spec-conversation-api-astra.md)与[语音批准](../03-specs/api/hands-free-api-astra.md)。本契约不增加公开字段、状态码、数据库、存储项、联网目的地或本机授权。

| 入口 | 本轮约束 |
| --- | --- |
| `POST /realtime/caption` | 临时结果仅显示，不能代替定稿 |
| `POST /realtime/turn` | 普通整句沿用 heard 和 done。控制、截断和挑战继续走各自路径 |
| `POST /action` | locate、clarify 仍只接受现有字段，不接受外来 scope、校正结果或批准标记 |
| `GET /state` | 当前 revision 的卡片、原转写和 clarification 继续按原规则返回 |
| `POST /realtime/confirm` | 保留原动作、绑定、时效和一次性证明。语义推理无法签发或消费凭据 |

本机推理输入与离线评测输出不是客户端授权依据。如需改变线上协议先重新评审契约。
