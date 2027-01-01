# API 影响

沿用[流式字幕](../03-specs/api/stream-notes-api-astra.md)、[澄清](../03-specs/api/spec-conversation-api-astra.md)与[语音批准](../03-specs/api/hands-free-api-astra.md)。第一轮不增加公开字段、状态码、数据库、存储项、联网目的地或本机授权。

| 入口 | 本轮约束 |
| --- | --- |
| `POST /realtime/caption` | 临时结果仅显示，不能代替定稿 |
| `POST /realtime/turn` | 普通整句沿用 heard 和 done。控制、截断和挑战继续走各自路径 |
| `POST /action` | locate、clarify 仍只接受现有字段，不接受外来 scope、校正结果或批准标记 |
| `GET /state` | 当前 revision 的卡片、原转写和 clarification 继续按原规则返回 |
| `POST /realtime/confirm` | 保留原动作、绑定、时效和一次性证明。语义推理无法签发或消费凭据 |

本机推理输入与离线评测输出不是客户端授权依据。如需改变线上协议先重新评审契约。

## 第二轮 · 可选普通口述证据

启用 `--mandarin-relisten` 时，沿用请求和原始 `heard`，仅普通 `done` 可附加 `relisten`。结构和降级见[流式协议](../03-specs/api/stream-notes-api-astra.md)。现有控制、回执、权限及存储协议不变。自动澄清实际采用的文本仍按 `notes` 提交，`transcript` 与提交值一致，原话和复听的对照仅保留在当前临时界面。

### 首选模式增量

仅已启用本机复听时 `GET /state` 增加 `mandarin_relisten: true`。用户可显式选用流式协议中的单次 `X-Lab-Prefer-ASR`。既有事件结构、状态码和权限不变。

## #65 对照回执

[流式协议](../03-specs/api/stream-notes-api-astra.md) 新增可选 `X-Lab-ASR-Check` 和只读结果 `asr_check`。已选区的明确首选模式可返回 `asr_match`，仅表示两份转写是否逐字相同。保留 `relisten` 原有语义。

## 第三轮

沿用 [流式协议](../03-specs/api/stream-notes-api-astra.md) 的鉴权与本机处理边界。为无文件聊天和单次补答增加可选头，复听段数、待补问题与复原文本只属于当前轮。既有 `/action`、`/realtime/confirm`、授权凭据及 Spec 格式不变。

## 第四轮保护范围

见[自然停顿与真实分歧](neutral-differences-astra.md)。更新本机普通口述的冲突判断与完整字段上限的无图理解提示。原话、授权和协议不变。[实测与复跑](neutral-results-astra.md)。

## 第五轮 · 复用 conflict

沿用 [stream-notes 的对象冲突分支](../03-specs/api/stream-notes-api-astra.md#无数字对象冲突)。无新增 endpoint、请求头、字段、状态码或权限。发生分歧时不能把 `asr_check` 或 `relisten.text` 当作采用依据。普通控制和独立语音确认协议保持不变。

[#91](https://github.com/kurin0u0/CharADEs/issues/91) 只改变既有比较函数何时建议 `repeat`。两种模式的字段互斥、原话、无补答资格及 409 行为由 [HTTP 回归](../../tools/charades-lab/test_spoken_followup.py) 核对。

## 第六轮回执

[#95](natural-speech-astra.md#冻结矩阵) 沿用 [stream-notes](../03-specs/api/stream-notes-api-astra.md#无数字对象冲突)。无新 endpoint、请求头、事件、错误码、权限或 Spec 字段。每格 `heard` 保留首份，`asr_match=false` 只表示文字有差异。

- D、U 仅返回原话和 `done.asr_notice=conflict`。Chat 用 `asr_check` 展示第二份，Notes + Prefer 用 `relisten.decision=repeat` 和原样 `relisten.text`。不送入理解，不产生 delta、问题、`asr_turn`、challenge 或 proof。界面不自动回退、重试或发 `/action`。无 pending，伪造有效格式的补答返回 409。
- S 无核对通知或数量追问。Chat 仍用 `asr_check` 展示第二份，模型恰好收到一次指定原文，历史使用送入值。Notes + Prefer 的 S2 无 `relisten`，使用首份。其余 S 返回 `relisten.decision=use` 和第二份，只有当前单句自动澄清可用它。两种证据字段互斥。显示差异不代表批准。

[#99 回执检查](natural-results-astra.md#冻结矩阵)在 HTTP 和隔离 Chrome 分别复核两路。原有数量补答、错误码、只读对照与默认模式不变。复听超时没有第二份，不能显示为两次一致，普通完整发言仍可能使用首份。

## 第七轮 · 复听失败的可观察行为

[#101](tail-latency-astra.md) 沿用[本机流式协议](../03-specs/api/stream-notes-api-astra.md#请求路由)。线程配置、时间点、失败类别及离线对照均只供实验分析。无新增 endpoint、请求头、回执字段、错误码、权限或持久化项。没有可用第二份与两份有效但有分歧须分开核对。

- 在仍有效的首次普通发言中，复听忙、超时或失败可按原规则使用首份。保留 `heard`，没有有效第二份时不提供 `asr_match`、`asr_check`、`relisten` 或已完成段数。不能凭回执缺字段推断具体原因或两份一致。
- 已进入补答判定却缺少有效第二份时沿用 `asr_notice=unavailable`，不能将裸值送入理解。两份齐备时保留原有合法修复、数量追问与 `conflict` 分流。原有 400、403、409 及流中失效行为不变。取消、过期或撤权不能回落为新一轮普通输入。
- `/realtime/caption` 不承担复听提交。缺包、重复、乱序和字幕失败不能改变独立定稿。实验不向 `/action` 或 `/realtime/confirm` 提供新依据。

[#107 HTTP 和 Chrome 检查](tail-results-astra.md#保护回归)核对缺段与补答失败两种回执。清退、计时、计分是测试进程内部记录，沿用原协议。
