# 本机文件定位与语音审批

继承[纯语音澄清契约](spec-conversation-api-astra.md)的 Host、Origin、会话令牌、大小限制和严格字段验证。仅本机字幕和新增开关同时开启可用。权限校验失败 403，请求格式错误 400，状态或凭据失效 409。不得将挑战和凭据写入日志、历史或项目状态。

- GET /state 在启用时提供 hands_free 和定位结果。展示文件依据或有限候选。沿用 selected、spec、clarification 与 actions。
- POST /action 新增 locate，仅 action、revision、notes。复用 clarify 的文字限制，拒绝自填范围。不能通过 notes 发出审批。
- POST /realtime/open 仅在 audio_only 为 true 且 provider 为 local 时可附加 hands_free 为 true，绑定本次语音审批许可。其余会话无该许可。
- 项目启用 hands_free 时，普通问答的完整语句若包含保留审批口令，POST /realtime/turn 只返回已有的 `{"control":"ignored"}`，不回显、不生成模型回复或写入历史。普通问答无权领取挑战。明确提出修改同名按钮文案的需求保留原有例外。
- POST /realtime/turn 沿用 X-Lab-Notes 整句无图 PCM。单说“确认编码”“确认运行”“确认提交”分别请求 approve、run、commit。合法请求返回 control 为 challenge，附 action 和 code。下一句同动作加当次四位数字才返回 control 为 confirmed，附 action 和 proof。控制事件不得计入澄清。失配不产生执行回执。
- 在已授权的纯语音 notes 回合，独立表达已看过方案、重复确认等非执行短句返回现有 `{"control":"ignored"}`，无 heard、challenge 或 proof。照常消费上一次挑战的下一句机会。含具体修改的业务句继续按原流程处理。
- POST /realtime/confirm 仅接收 session、revision、turn、action、proof。turn 是第二句的序号。核对仍在授权、阶段可用、会话和版本一致、短期一次性凭据未被消费后，调用同名项目操作并返回项目状态。原 /action 人工按钮不接受 proof。控制命令不进入 Codex。

## 按版本签发与消费

- 沿用每句必填的 X-Lab-Session、X-Lab-Turn 和 X-Lab-Revision。页面在开口时固定版本。语音授权只允许在版本仍相同且无排队口述、回声或待处理记录的完整 notes 轮附 X-Lab-Voice 为 1。其他轮次不能产生挑战或凭据。
- 首句签发 challenge 时冻结 session、voice_scope、revision、阶段、action 和轮号。第二句必须是下一轮，逐项与首句和项目当前状态核对，proof 继承同一组绑定并绑定第二句轮号。confirm 重新核对这组绑定与当前 actions，禁止把 rev 1 的挑战或凭据带到 rev 2。追问未解决、版本变化、凭据失效或重复消费都拒绝执行，confirm 返回 409。
- locate 每次最多展示三个候选项。前端候选和联调 API 的最终组合仍受原选区校验约束。

## 返回字段

`location.candidates` 和 `location.reasons` 为 file、reason 字符串组成的数组，分别描述待选项和已选项。没有匹配时继续处于 IDLE。挑战的 code 为四位数字字符串，保留前导零。proof 为 48 个小写十六进制字符。审批事件是独立的终止事件，无 heard、音频或助手正文。不能确认的口令只提示忽略或未听清，不会替用户重试。消费成功返回原项目操作的状态快照。
