# 本机需求澄清

在[流式口述 HTTP 契约](stream-notes-api-astra.md)基础上扩展。沿用 loopback、Host、Origin、会话令牌、请求体限制和严格 JSON 校验。未启用本机字幕时不提供新操作。

- POST /realtime/turn 复用 X-Lab-Notes 为 1 的整句无图模式。已知控制词返回 control，普通口述只有 heard 和 done。字幕、超长前缀、回声与控制事件不得派发澄清。
- POST /action 增加 clarify。仅允许 action、revision 和 notes 三个字段。沿用 local_spec 的文字上限与校验规则，按顺序提供 1 至 12 句定稿，每句至多 1500 字，共至多 2400 字。不接受 scope、批准标记、模型参数或图像。校验失败无副作用。请求格式错误 400，来源错误 403，状态、字段或版本不符 409。
- 返回项目状态，后续 GET /state 按 revision 取最新结果。仅在新模式可用时允许携带 clarification 字符串，表示本轮助手答复。spec 仍包含 goal、behavior、non_goals、acceptance、question、scope，previous 用于显示差异。追问未解决不得暴露 approve。非需求问答不修改已有卡片。
- stop 可中断整理。approve、run、undo 和 commit 使用原接口与各自最新的 revision，彼此不可替代。澄清不会发起 Codex 调用。

## 页面与服务端的分工

- 开麦前二选一。自动模式只在定稿后调用 `clarify`，手动记录保留 `local_spec`。录音授权和未发记录归页面所有，退出清空。服务端对两个操作分别检查本机能力、选区、阶段与 revision。
- 接收后阶段为 `SPEC_DRAFTING`，回复完成再推进一次 revision。页面仅消费该次成功回执，丢失回执时不自动重发。咨询只更新助手答复，保留原卡和阶段。新一轮整理、重置、开麦或结束授权时清空旧答复。关麦后，已受理的整理仍可更新 Spec，迟到的答复不会再次出现在状态中。
- 朗读只消费当前会话的答复。涉及执行的用语仅显示。用户可以插话，疑似回声不作为订正。助手答复、进度和临时字幕不进入 notes。
