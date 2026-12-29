# 本机语音与里程碑契约

扩展[实时会话](realtime-preview-api-astra.md)。原请求的鉴权、POST 边界和 300 秒限制不变。

- POST /realtime/open 可额外传 audio_only，若出现只能是布尔 true 且 provider 为 local。不传仍要求原看图授权与运行中的预览。纯语音允许首版前开启，按本机选区生命周期绑定。禁止在授权中升级或跨任务使用。
- 纯语音的 POST /realtime/turn 要求宽、高均为 0，只接收 PCM。图像请求拒绝处理。仅本机转写、至多三轮问答文字、阶段与版号交给本机模型。沿用原状态码和 NDJSON。关闭和取消幂等。
- GET /state 在 local 下增加 voice_scope（本次范围标识，不是凭证）和 milestone（当前阶段的固定代号）。无路径、命令、终端输出或模型原文进入新字段。只用客户端枚举映射到语音，未知代号静默。无新增写接口。
- POST /action 的 note 在 local 下另允许首版前已选齐文件的 IDLE。字段、长度、revision 校验和 TRANSCRIBED 目标同原契约。后续仍由操作者独立批准。
