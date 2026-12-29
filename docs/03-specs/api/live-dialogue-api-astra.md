# 实时对话的本机 API

仅 --dialogue 与 Vite 预览一起使用。开启时 /state 增加 dialogue 布尔值 true。以下 POST 复用唯一精确 Host、Origin、X-Lab-Token、Content-Type、Content-Length 与单个十进制 X-Lab-Revision。禁止分块和压缩。关闭或未通过来源、令牌与媒体类型校验返回 403，格式错误 400，阶段或版本冲突 409。不得自动重放。

- /utterance 接收 application/octet-stream 单声道 16 kHz PCM16LE，非空、偶数字节、最多 256000 字节。仅在可对话阶段本机识别。返回 transcript，不自动写入会话、调用外部服务或创建任务。
- /dialogue 接收 application/json，最多 8192 字节。仅允许本轮文字和有限的画面上下文。禁止像素、路径、源码、动作或自报 Diff。返回当前状态和本机答复。只允许更新待核对的增量 Spec 或追问。现有 /action 仍独占编码批准、运行、提交等操作。

音频、视频流、图片和权限凭据不进入状态。旧 /speech、/visual-draft 的授权规则不变。

## 消息结构

/utterance 返回单个字符串字段 transcript。无有效文字时为空。识别本身不消费 revision。/dialogue 只接收以下形状的 JSON，拒绝重复字段。

```json
{"transcript":"把这个按钮改成蓝色","context":{"width":640,"height":412,"focus":{"kind":"button","label":"添加任务"}}}
```

transcript 为 1 至 500 个可打印字符。width、height 为 1 至 640 的整数，表示浏览器本地缩略图尺寸。focus 可为 null，或含 kind 和 label。kind 限 button、heading、link、field，label 为 1 至 48 个可打印字符。文字字段不可全为空白。该提示不证明来源或授权，不是操作指令。

返回 state、reply 和布尔字段 updated。问答成功也消耗一次 revision，updated 为 false 时保留原卡片。追问写入 question，不能批准。更新卡片后仅用户确认的文本进入后续编码。
