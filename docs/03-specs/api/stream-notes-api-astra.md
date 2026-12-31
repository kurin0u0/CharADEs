# 本机流式字幕与多轮需求

扩展[本机口述](spoken-progress-api-astra.md)。仅本机显式启用，沿用唯一 Host、Origin、令牌、固定 Content-Length、禁止分块与压缩的校验。无新增外部网络服务。GET /state 仅在开启时返回 stream_notes 为 true。

- POST /realtime/caption 接收 application/octet-stream，单声道 16 kHz PCM16LE，非空偶数字节，单包上限 64000 字节。X-Lab-Session、X-Lab-Turn、X-Lab-Chunk 唯一，同一次起声的所有字幕包与最终 /turn 共用同一个 X-Lab-Turn，包号从 1 连续递增。重新听丢弃该编号，下一句用更大的编号。每轮累计最多 5803520 字节。返回 JSON 的 caption 字符串，仅作显示。无帧、无命令、无历史写入。会话、模式、轮次或序号失效返回 409，格式错误 400，未授权 403。故障不得自动改投云端。
- POST /realtime/turn 继续用原有鉴权、revision 与帧格式，字幕不消耗最终轮次。仅新模式 PCM 上限 5803520 字节，最多 1500 字最终转写。超限沿用只读 partial。连续记录可带唯一 X-Lab-Notes，值为 1，不附图。仅在连续记录模式，正常非控制语句返回 heard 和 done，不询问对话模型。增加仅本机连续记录时生效的 organize 意图，必须匹配完整短句“整理一下方案”，接受 SenseVoice 将“一下”写为同音的“以下”。两种写法只允许整理，不是批准。记录中的独立批准和提交口令返回 ignored。
- POST /action 增加 local_spec，字段为 action、revision 和 notes。仅本机开启且项目允许时接受，notes 为有序数组，1 至 12 条，每条 1 至 1500 个可显示字符，总计最多 2400 字。服务端从当前选区确定 scope。响应沿用项目状态，轮询读取卡片。缺字段、无权操作、越界或旧版本拒绝。仅整理，不能同时批准。整理前核对当前记录，停止后台仍用 stop。开启时 /action 请求体上限 32768 字节，其余模式仍为 2048 字节。成功后 transcript 按行显示已选原话，previous 为上一版卡片。
- 原有单句起草继续使用原长度和授权。临时字幕、会话录音、画面及设备标识不写文件或日志。未提交记录及字幕不进入 /state。

## 可选本机复听

仅显式启用、已有文件选区的本机短句记录。普通结束事件可返回 `{"done":true,"tokens":null,"relisten":{"text":"十二个字","decision":"use"}}`。`text` 为可显示的本机复听整句，上限 500 字。`decision` 为 `use`（符合自动澄清条件）、`repeat`（分歧，请重说）。缺少该对象沿用原路径。原始 `heard` 不变。控制、截断和审批事件不携带此对象。客户端只在同轮单句自动澄清采用建议，不回传额外字段，不影响手动记录与定位。详见[节点说明](../../mandarin-asr/api-astra.md)。

仅工具启用本机复听时 `GET /state` 返回 `mandarin_relisten: true`。显式选择优先复听的自动澄清可以随 `POST /realtime/turn` 的 `X-Lab-Notes: 1` 携带唯一 `X-Lab-Prefer-ASR: 1`。未启用、非记录、值非法或重复均返回 400。它只决定普通发言的识别偏好，不赋予任何权限。缺省按等价修复判断，结束事件形状不变。

## #65 未选文件的本机试用

可选的 `X-Lab-ASR-Check: 1` 仅用于本机流式 `/realtime/turn` 记录请求。须有 `X-Lab-Notes: 1` 及已启用的复听模型。与帧、截断、语音批准头、首选头互斥。重复、非法值和不兼容的请求头返回 400。仅在未授权语音确认、未选文件且空闲时允许试用对照。试用仅对 12 秒内的普通完整输入解码。收到 `done` 时，可选 `asr_check` 为复听整句字符串，上限 500 字，过滤控制、挑战和疑似验证码。仅供显示，不附加 `relisten`。缺失表示没有可展示的复听结果，不能推断两份一致。过期或撤销结果丢弃。

已有选区时，明确首选请求的普通结束事件可额外附带布尔 `asr_match`，表示安全的两份转写是否相同。该字段不得作为采用、定位或批准依据。审批和控制事件不携带上述证据。

## #67 长句与局部补答

本节是第三轮协议，覆盖旧版整段 12 秒、整句 500 字及「未选文件只能对照」的限制。`/realtime/turn` 继续接受原 PCM 上限 5803520 字节。初次识别和复听各最多 1500 字。复听单段仍限 12 秒和 500 字。

### 请求路由

- 未选文件且无语音确认时，普通聊天不勾复听，沿用原本机纯音频对话，不带下述头，也不带 Notes。勾选复听则带 `X-Lab-ASR-Chat: 1`。只看转写才用 `X-Lab-ASR-Check: 1` 和 `X-Lab-Notes: 1`。Chat 和 Check 只允许空闲、无选区、无语音确认授权的纯音频会话。两者都需启用本机、字幕和复听，禁止 Partial、Voice 和画面。Chat 与 Notes、Check、Prefer 互斥。
- 已选齐文件的首选澄清用 Notes 和 `X-Lab-Prefer-ASR: 1`。启用语音确认的会话也能对普通需求补答，但补答请求永远不得携带 `X-Lab-Voice`。未选文件的定位继续只用原始转写。手动笔记不消费复听或补答结果。
- `X-Lab-ASR-Answer` 只接受一份规范正整数轮次，值为上次问题回传的 `asr_turn`，仅配 Chat 或已选区 Notes + Prefer。禁止与 Voice、Check、Partial 或帧同用。任一头重复、值非法、缺少必要头、服务配置或组合错误返回 400。会话、选区、阶段、版本、问题或轮次失效返回 409，浏览器不自动重试，禁止按新需求回退。流开始后失效返回原错误事件并废弃结果。超长截断只走旧 Partial，不带复听或补答头。

### 回执与一次消费

- 原始 `heard` 保留。普通 `done` 可带 `asr_segments`（完整复听的正整数段数）、`asr_match`（布尔）、`asr_check`（对照或聊天的完整第二份文字）和原有 `relisten`（已选区澄清）。普通聊天沿用 delta 和 done。对照不经过模型。首次普通发言无安全复听可回到原始路径，不得宣称匹配。
- 追问回执例如 `{"done":true,"tokens":null,"asr_question":"请只补充单位。","asr_turn":7}`。问题字段为固定短句，轮次等于本次 `X-Lab-Turn`。不发 delta，不进项目或历史。下一次补答带 Answer 7 及新的、更大的 Turn。每次接受请求即消费原问题凭据。若短答仍不明确或两次识别又分歧，发同类问题，以本轮新的 Turn 替换编号。旧编号不可重放。解决后 `asr_resolved` 为复原的完整文本，进入相同路径的二次理解。补答缺少完整、安全的两份证据不能直接采用。不得将裸短答当新需求。
- Chat 和首选澄清不能安全定位单个片段时，如否定、对象或多值冲突，用 `done.asr_notice` 返回 `conflict`，只提醒核对有争议的条件。撤销返回 `cancelled`，明确换话题返回 `changed`，补答没有可用证据可返回 `unavailable` 并结束本次补答。以上均无 delta、无澄清、无自动提交。控制口令沿用原独立路径，不参与拼接或签发补答批准。无合法回执不得消费补答文本。
- 待补问题只在当前 Room 内存保留，绑定会话、语音范围、版本、选区、路径与轮次，最迟与麦克风授权同时到期。授权到期的请求直接 409。丢弃问题时浏览器对该轮调用既有 `/realtime/cancel`，取消在途请求也要清理对应问题，旧取消不得清掉新问题。退出、重开、项目变化均不得复用。待补期间页面禁用批准按钮和语音挑战，服务端禁止用该问题或补答取得批准。既有 confirm 仍只接受独立的有效凭据。服务端不记录媒体或对话日志。

### 无数字对象冲突

[#86](https://github.com/kurin0u0/CharADEs/issues/86) 细化上文的对象分歧。[冻结矩阵](../../mandarin-asr/tdd-astra.md#第五轮冻结矩阵)中 C1–C4 均沿用成功响应中的两个事件。先返回原始 `heard`，再返回 `done: true`、`tokens: null`、`asr_match: false`、`asr_notice: "conflict"`，另按下表展示第二份完整转写。

| 请求模式 | done 中的差异证据 |
| --- | --- |
| 空选区 `X-Lab-ASR-Chat: 1` | `asr_check` 为第二份原文，无 `relisten` |
| 已选区 `X-Lab-Notes: 1` 与 `X-Lab-Prefer-ASR: 1` | `relisten.text` 为第二份原文，`relisten.decision` 为 `repeat`，无 `asr_check` |

无 delta、control、`asr_question`、`asr_turn` 或 `asr_resolved`。冲突不建立待补问题，后续请求以该轮次作为 `X-Lab-ASR-Answer` 且格式合法时仍返回 409。客户端不自动重发，也不提交任一份文字。纯对照、未选首选的 Notes、文件定位和语音批准不变。
