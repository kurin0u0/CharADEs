# 本机流式字幕与多轮需求

扩展[本机口述](spoken-progress-api-astra.md)。仅本机显式启用，沿用唯一 Host、Origin、令牌、固定 Content-Length、禁止分块与压缩的校验。无新增外部网络服务。GET /state 仅在开启时返回 stream_notes 为 true。

- POST /realtime/caption 接收 application/octet-stream，单声道 16 kHz PCM16LE，非空偶数字节，单包上限 64000 字节。X-Lab-Session、X-Lab-Turn、X-Lab-Chunk 唯一，同一次起声的所有字幕包与最终 /turn 共用同一个 X-Lab-Turn，包号从 1 连续递增。重新听丢弃该编号，下一句用更大的编号。每轮累计最多 5803520 字节。返回 JSON 的 caption 字符串，仅作显示。无帧、无命令、无历史写入。会话、模式、轮次或序号失效返回 409，格式错误 400，未授权 403。故障不得自动改投云端。
- POST /realtime/turn 继续用原有鉴权、revision 与帧格式，字幕不消耗最终轮次。仅新模式 PCM 上限 5803520 字节，最多 1500 字最终转写。超限沿用只读 partial。连续记录可带唯一 X-Lab-Notes，值为 1，不附图。仅在连续记录模式，正常非控制语句返回 heard 和 done，不询问对话模型。增加仅本机连续记录时生效的 organize 意图，必须匹配完整短句“整理一下方案”，接受 SenseVoice 将“一下”写为同音的“以下”。两种写法只允许整理，不是批准。记录中的独立批准和提交口令返回 ignored。
- POST /action 增加 local_spec，字段为 action、revision 和 notes。仅本机开启且项目允许时接受，notes 为有序数组，1 至 12 条，每条 1 至 1500 个可显示字符，总计最多 2400 字。服务端从当前选区确定 scope。响应沿用项目状态，轮询读取卡片。缺字段、无权操作、越界或旧版本拒绝。仅整理，不能同时批准。整理前核对当前记录，停止后台仍用 stop。开启时 /action 请求体上限 32768 字节，其余模式仍为 2048 字节。成功后 transcript 按行显示已选原话，previous 为上一版卡片。
- 原有单句起草继续使用原长度和授权。临时字幕、会话录音、画面及设备标识不写文件或日志。未提交记录及字幕不进入 /state。

## 可选本机复听

仅显式启用、已有文件选区的本机短句记录。普通结束事件可返回 `{"done":true,"tokens":null,"relisten":{"text":"十二个字","decision":"use"}}`。`text` 为可显示的本机复听整句，上限 500 字。`decision` 为 `use`（符合自动澄清条件）、`repeat`（分歧，请重说）。缺少该对象沿用原路径。原始 `heard` 不变。控制、截断和审批事件不携带此对象。客户端只在同轮单句自动澄清采用建议，不回传额外字段，不影响手动记录与定位。详见[节点说明](../../mandarin-asr/api-astra.md)。

仅工具启用本机复听时 `GET /state` 返回 `mandarin_relisten: true`。显式选择优先复听的自动澄清可以随 `POST /realtime/turn` 的 `X-Lab-Notes: 1` 携带唯一 `X-Lab-Prefer-ASR: 1`。未启用、非记录、值非法或重复均返回 400。它只决定普通发言的识别偏好，不赋予任何权限。缺省按等价修复判断，结束事件形状不变。
