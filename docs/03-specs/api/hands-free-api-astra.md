# 本机文件定位与语音审批

继承[纯语音澄清契约](spec-conversation-api-astra.md)的 Host、Origin、会话令牌、大小限制和严格字段验证。仅本机字幕和新增开关同时开启可用。权限校验失败 403，请求格式错误 400，状态或凭据失效 409。不得将挑战和凭据写入日志、历史或项目状态。

- GET /state 在启用时提供 hands_free 和定位结果。展示文件依据或有限候选。沿用 selected、spec、clarification 与 actions。
- POST /action 新增 locate，仅 action、revision、notes。复用 clarify 的文字限制，拒绝自填范围。不能通过 notes 发出审批。
- POST /realtime/open 仅在 audio_only 为 true 且 provider 为 local 时可附加 hands_free 为 true，绑定本次语音审批许可。其余会话无该许可。
- POST /realtime/turn 沿用 X-Lab-Notes 整句无图 PCM。单说“确认编码”“确认运行”“确认提交”分别请求 approve、run、commit。合法请求返回 control 为 challenge，附 action 和 code。下一句同动作加当次四位数字才返回 control 为 confirmed，附 action 和 proof。控制事件不得计入澄清。失配不产生执行回执。
- POST /realtime/confirm 仅接收 session、revision、turn、action、proof。turn 是第二句的序号。核对仍在授权、阶段可用、会话和版本一致、短期一次性凭据未被消费后，调用同名项目操作并返回项目状态。原 /action 人工按钮不接受 proof。控制命令不进入 Codex。
