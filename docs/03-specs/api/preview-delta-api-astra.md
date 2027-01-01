# 本机预览反馈 HTTP 契约

[#97 设计稿](../../preview-delta/spec-astra.md) · [状态和时限](../../preview-delta/lld-astra.md) · [调用方](../../preview-delta/api-astra.md)。以下为拟新增接口，尚未提供。关闭时无新增字段或动作，入口不可用。

## 传输和来源

沿用[项目协议](project-voice-api-astra.md)的随机 loopback 端口、唯一 Host、同源 Origin、`X-Lab-Token`、精确类型和无缓存。仅 POST，禁止重定向、压缩、分块、额外参数、重复头或 JSON 键。单一十进制 Content-Length 与实际正文一致。控制请求为 UTF-8 `application/json`，至多 512 字节，顶层对象只接收下表字段。拒绝隐式转换。正整数至多为 JS 安全整数，布尔值不能充当整数。session、target_ref、draft_ref 各用独立的 24 个随机字节，编码为 48 位小写十六进制。禁止用作 URL 参数、审批 proof 或跨会话引用。

仅显式启用时，原 `GET /state` 可增加 `preview_delta: true` 表示支持。原 `actions` 仅在当前草案有效时增加 `adopt_delta`。不经该快照传输任何媒体、会话引用、识别过程或未采纳草案。刷新不能接管已有会话。宿主在每次显示和提交前核对项目状态及本页挂载。预览 iframe 不接收令牌或快照。

## 单次调用

| POST 路径 | 唯一允许的请求内容 | 成功回执与作用 |
| --- | --- | --- |
| `/preview-delta/open` | `revision` | 当前稳定预览且无其他授权时返回 `session, revision, iteration`，限本页一次指认。服务器独立冻结项目，客户端不能指定项目或 provider |
| `/preview-delta/live` | `session, revision` | 返回 `active: true`。仅证明当前绑定存活，不延长总时限、核对或采纳期限 |
| `/preview-delta/turn` | 下述二进制格式，每 session 一次 | 完整返回目标供核对，或终止本轮。请求一经占用即禁止第二次上传 |
| `/preview-delta/target` | `session, revision, target_ref` | 核对并消费目标引用，重验上下文后返回草案。不得改项目卡 |
| `/preview-delta/close` | `session` | 返回 `closed: true`，释放本次授权。已关闭时幂等，不作用于新 session。可在其他请求执行中先行取消 |
| `/action` | 仅新动作 `action: "adopt_delta"` 加 `revision, session, draft_ref` | 只允许同一已核对草案，成功一次即结束会话，返回原项目状态格式，进入下一 revision 的待审卡。不能携带 text、notes、Spec、diff、proof 或其他动作 |

`turn` 只收 `application/octet-stream`。附唯一的 `X-Lab-Session`、`X-Lab-Revision`、`X-Lab-Delta-Region`、`X-Lab-Width`、`X-Lab-Height`。尺寸与 revision 为 ASCII 十进制整数。区域为 `top/middle/bottom` 时宽高各 1–480，`none/multiple` 时宽高均为 0。正文依次为 2–384000 偶数字节的单声道 16 kHz PCM16LE 和恰好宽 × 高 × 3 字节逐行 RGB，无其他数据。无图不得入视觉模型。上限包含前卷和尾部，过长整轮拒绝。不接受旧 `X-Lab-Recall`、字幕、Notes、复听、补答、批准或其他模式头。反向混用同样拒绝。

成功均为 200 JSON，正文一次给全，不消费半包。目标和草案响应带当前 `revision, iteration`，页内只交给发起请求时仍存活的同一 session。

- `turn` 识别成功另含 `kind: "target", heard, region, target, color, target_ref`。heard 只允许本机完整的可显示原话，1–500 字。target 仅 `length/duplicate`，color 仅 `deep_blue/deep_green`。宿主按固定表显示待核对文案、颜色和保护项。
- `turn` 无法指认时仅另含 `kind`，取 `unseen, ambiguous, clarify_color, clarify_number, unchanged, unsupported, ignored` 之一。按枚举显示对应说明或追问，禁回显口令，不能获得引用。控制指令最多终止本轮。无旧会话的控制、历史、挑战或自动补答语义。
- `target` 成功另含 `kind: "draft", target, color, draft_ref, spec`。spec 严格使用原六个字符串字段，`question` 为空。与当前已应用卡比对后展示逐字段差异。服务端单独保留副本，采纳不信任浏览器回传的卡。不能证明受限格式时只返回版本和 `kind: "unsupported"`，无引用。

## 失效和错误

宿主只在授权有效且预览仍可核对时每秒一次串行发送 live。两端分别按单调时钟判定。服务器从签发 session 开始，只有在截止前收到并核验成功的同一 session 和 revision 的 live 才重置 3 秒时限。宿主从收到有效 open 回执起算，只由当前未超时的 live 成功回执刷新。开通请求本身从发出计 3 秒无回执即停轨，未认领的服务端会话自行到期。任一端满 3 秒、校验失败或关闭则不可续活。turn、target、采纳和状态轮询均不续期。live 和 close 不排在推理后。轨道丢失、失焦、撤权或连接明确失败时立即终止，不等待超时。超时断线期间服务器无法即时获知本地事件，故禁止自动采纳或重发。已受理采纳与取消的顺序见[提交点](../../preview-delta/lld-astra.md#竞争和提交点)。

来源、能力、鉴权或类型错误 403，格式、字段、越界、头部混用 400，阶段、重复、错绑、失效或超时 409，模型或运行服务不可用 503。错误只返回固定的 `error` 说明，不含模型原文和路径。未知回执、丢包或异常结束均停用当前交互。旧会话的请求不能消耗新会话。丢失采纳回执只重读 `GET /state`，核对同项目、相邻 revision、同版、预期卡与阶段，无法归属则保持只读。其他项目 action 的合法性仍由原接口判断，现有 Stop 与恢复优先，不因新入口被阻断。
