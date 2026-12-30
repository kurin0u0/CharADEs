# 实时视觉会话接口

仅在 --realtime 开启时提供。/state 暴露 provider 名称及可用操作，不包含凭证、历史或音视频。POST 沿用唯一 Host、Origin、X-Lab-Token、媒体类型、长度校验，拒绝分块和压缩。仅绑定本机随机端口。

- /realtime/open 按当前 revision 开启与任务绑定、最多 300 秒的会话。返回随机会话标识，仅存当前页面内存。
- /realtime/turn 绑定会话、递增轮次和 revision，接收单声道 PCM16LE 16 kHz 和可选的 RGB 预览帧。云端每句最多 256000 字节音频，本机长句与残句见[本机契约](spoken-progress-api-astra.md)，图片最长边 640。按行返回 JSON，区分本机转写、控制意图、文字增量、完成和失败。停止类意图仅源自本机转写，不执行模型指令。
- /realtime/cancel 取消指定轮次，/realtime/close 关闭指定会话。重复取消不能影响新轮次。丢回执不重试。
- /action 仍独占项目操作，校验 revision、允许的阶段和字段。用户可显式带回文字，也可在稳定预览确认恢复上一版。没有自动批准、自动提交或自动丢弃。

来源或认证失败 403，格式错误 400，状态冲突 409。流内异常结束当前轮并显示失败，不能把不完整的结果计为完成。

## 模型载荷清单

以下为对话模型能收到的全部用户上下文。后端从 PCM 生成转写，补充阶段和会话文字。浏览器不得自报历史或阶段。

| provider | 目的地 | 允许的完整用户上下文 |
| --- | --- | --- |
| local | 当前用户私有 Unix socket，禁用公网转发 | 本句转写、可见时的一张预览帧、最近至多三轮已完成的问答文字、阶段名和当前预览版号 |
| openai | 固定 OpenAI Realtime WSS 地址 | 与 local 相同，另含本句音频。需单独同意费用与外发 |

其余仅固定模型参数、固定提示词及协议元数据。供应商认证只用于连接该服务，提示和输入中不得附带任何凭证。不附加文件名、路径、源码、Spec、Diff、CLI 输出、其他页面或系统声音。画面与口述自身可能暴露敏感内容，授权前须明确提醒。已有 Codex 起草和编码走独立确认及授权。

## 请求和事件

/state 的 realtime 字段取 local 或 openai。关闭时省略此字段。使用 application/json 的实时控制请求上限为 512 字节。open 只接收 revision 正整数及 provider，返回 session（48 位小写十六进制）。close 只接收 session，cancel 再附 turn 正整数。仅单活动会话，新起声取消原轮次。取消可早于同序号的媒体到达。

turn 使用 application/octet-stream，单个 X-Lab-Session 以及十进制 X-Lab-Turn、X-Lab-Revision、X-Lab-Width 和 X-Lab-Height。先非空偶数字节的 PCM，后 width × height × 3 字节 RGB。没有可见帧时宽高均为 0。控制台取帧长边最多 480，服务端硬上限 640。模型仅接收本机重编码的 PNG。响应为 application/x-ndjson，依次呈现 heard、phase 和 iteration，然后是 control 或若干 delta，模型答复以 done 和 tokens 结束。空识别只返回 control=unclear。error 或缺少最终回执时不得重放。模型返回的文字只写入文本节点，无法产生控制事件。

/action 增加 note 和 undo，均仅在稳定 PREVIEW_ALIGN 可用。note 只附 text（1–500 个可打印字符），进入 TRANSCRIBED 后由用户核对并发起草稿。undo 仅在快照可用时出现，不接收路径或文件内容。已有 stop 的版本门控不变。接口适配依据 [Realtime 事件](https://developers.openai.com/api/docs/guides/realtime-conversations)；仅 openai 模式会建立外部 WSS。

## 本机只读试验

[回看扩展](preview-recall-api-astra.md)需单独开通，替代这一会话的单帧语义和历史，不与原审批、字幕和记录共用。
