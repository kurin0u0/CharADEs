# 本机语音与里程碑契约

扩展[实时会话](realtime-preview-api-astra.md)。原请求的鉴权、POST 边界和 300 秒限制不变。

- POST /realtime/open 可额外传 audio_only，若出现只能是布尔 true 且 provider 为 local。不传仍要求原看图授权与运行中的预览。纯语音允许首版前开启，按本机选区生命周期绑定。禁止在授权中升级或跨任务使用。
- 纯语音的 POST /realtime/turn 要求宽、高均为 0，只接收 PCM。图像请求拒绝处理。仅本机转写、至多三轮问答文字、阶段与版号交给本机模型。沿用原状态码和 NDJSON。关闭和取消幂等。
- GET /state 在 local 下增加 voice_scope（本次范围标识，不是凭证）和 milestone（当前阶段的固定代号）。无路径、命令、终端输出或模型原文进入新字段。只用客户端枚举映射到语音，未知代号静默。无新增写接口。
- POST /action 的 note 在 local 下另允许首版前已选齐文件的 IDLE。字段、长度、revision 校验和 TRANSCRIBED 目标同原契约。后续仍由操作者独立批准。

## 互斥和失效

同一服务最多一个实时会话，无论模式。有效授权尚未关闭时再 open（含两种方向的切换）返回 409，不替换旧授权。未知字段、显式 false 和非布尔 audio_only 返回 400。纯语音要求本机 provider，授权模式冲突、纯语音夹带帧、已过期或跨范围均返回 409。切换先 close，收到回执后由用户重新开启，不自动重试。voice_scope 是重置或改选时更换的 24 位小写十六进制随机串。

## 进度值域

服务端 milestone 只能输出下表的固定字符串。客户端使用 revision 和 milestone 去重。阶段未对应任何事件时输出 idle。

| 值 | 确认点 |
| --- | --- |
| idle | 无需播报 |
| drafting | 开始整理需求 |
| spec | 等待用户核对需求 |
| preparing | 准备任务工作区 |
| coding | 工作区已核对，开始生成修改 |
| candidate | 生成候选，等待批准运行 |
| preview | 准备或验证预览 |
| restoring | 开始回退 |
| ready | 预览已就绪 |
| restored | 已核对恢复后的 Diff |
| stopping | 正在等待任务退出 |
| cancelled | 已取消或拒绝候选 |
| failed | 失败或状态无法确认 |
| committed | 已确认本地提交 |
