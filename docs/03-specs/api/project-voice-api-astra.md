# 项目口述 HTTP 契约

沿用[本机听写入口](spoken-feature-api-astra.md)的随机端口、Host、Origin、X-Lab-Token、无缓存、请求大小、音频格式、状态码和只读恢复规则。独立页面与服务，不给旧入口新增真实项目权限。

- GET /state 返回快照。至少含 repo、base、files、file、revision、phase、transcript、spec、previous、branch、worktree、diff、commit、error、events、usage、elapsed_ms、can_discard。空 Spec 为 null。Spec 含字符串 goal、scope、behavior、non_goals、acceptance、question。scope 精确绑定文件。用量未知不得填充估计值。
- POST /action 只接受 JSON 对象，含当前整数 revision 和字符串 action。仅 select 另带 file，严格匹配当前清单。listen、cancel、draft、approve、stop、commit、discard、reset 严格按 [action × phase 迁移表](../../project-voice/lld-astra.md#操作和阶段) 校验。draft 才允许发送已核对的文字。approve 才可读取所选源码供模型编码。commit 仅适用于通过检查的当前预览。
- POST /speech 使用当前 X-Lab-Revision 和原有 PCM16LE 约束。只在 LISTENING 接收，识别仅生成待核对的文字。过期或重复请求返回 409。

写入失败后重读状态，禁止自动重放。模型及 Git 失败只显示受控错误。保留现场时显示本地任务位置。

快照另含 actions（当前允许的动作名数组）与 decoding（解码占用标志）。前端按清单展示，服务器仍独立校验。events 各含 message 和本轮相对时间 ms。usage 按阶段列出 stage、elapsed_ms 和可空的 tokens，已知时含 input_tokens、output_tokens。快照的 elapsed_ms 表示当前或最近阶段耗时。切换文件或 reset 清空这些记录。
