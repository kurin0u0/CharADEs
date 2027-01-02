# API 变更范围

[#97](spec-astra.md) 只提出[预览反馈 HTTP 契约](../03-specs/api/preview-delta-api-astra.md)，[#111](isolated-results-astra.md) 的 [HTTP adapter](../../tools/charades-lab/delta_http.py) 只由测试进程挂载。现行服务不增加路由、字段、可用参数或授权。拟议 `--preview-delta` 默认关闭，要求现有本机 `--realtime local` 及 [联调模式](../03-specs/api/joint-edit-api-astra.md) 的 `--stack` 与 `--edit-api`。禁止通过 URL、页面文字或启用其他功能间接打开。只允许进入已有的、用户授权的交互预览。与普通实时会话、只读回看、手动框选、笔记及语音审批互斥。

| 接口 | 分界 |
| --- | --- |
| [只读回看](../03-specs/api/preview-recall-api-astra.md) | 维持显式 recall、`X-Lab-Recall`、固定问题、只读回答。旧样例的四个 POST 白名单不变。无目标凭据，不得转交给新入口 |
| [普通看图](../03-specs/api/realtime-preview-api-astra.md)、[手动框选](../03-specs/api/visual-feedback-api-astra.md) | 原有帧、权限、传输与载荷上限不变。严禁把账本、源码或 Diff 附加到看图请求。新流程不调用 `/visual-draft` |
| [本机对话](../03-specs/api/live-dialogue-api-astra.md)、[澄清](../03-specs/api/spec-conversation-api-astra.md) | 不扩展 focus 枚举，不把视觉文本作为 note、clarify、local_spec 或订阅 draft 的输入。原关麦语义仅适用旧入口 |
| [#55 口述](../mandarin-asr/api-astra.md)、[独立审批](../03-specs/api/hands-free-api-astra.md) | 保留原定稿、`conflict` 和未送达语义。新入口只接收[含前卷和句尾的单句 12 秒音频](lld-astra.md#短句预算与退出)，使用[独立 VAD](lld-astra.md#独立断句与连续性)，不向旧入口传 PCM。保留[普通口述的原上限和二次理解](../03-specs/api/stream-notes-api-astra.md#67-长句与局部补答)，不继承上一轮 pending、挑战或 proof，不发 `/realtime/confirm` |
| [项目](../03-specs/api/project-voice-api-astra.md)、[停止与恢复](../m2-stop-order/api-astra.md) | 只新增受限能力、临时会话与 `adopt_delta`。不新建项目阶段，不让 `draft_ref` 通过 approve、run 或 commit 校验。原 `stop` 仍按原阶段生效，反馈自身的停止只销毁临时会话 |

拟在媒体请求前用 `prepare` 在服务端固定项目快照和总时限，用 `mounted` 核实[新挂载](lld-astra.md#服务发布与页面核对)，两者都不带媒体。仅在用户同意重载时使用本代 Vite 主文档一次性地址，沿用原有预览服务及资源限制。两次核对通过后仍须本人另点共享并独立授权麦克风，才可 `open`。无可信发布证据时禁止启用。宿主从各请求发出前起算[保守期限](../03-specs/api/preview-delta-api-astra.md#两端的裁决点)。非模板项目和同版漂移均返回 409，按[来源与完整性](../03-specs/api/preview-delta-api-astra.md#模板与漂移)分别处理。

[日常说法](lld-astra.md#自然说法和完整订正)只改变本机完整定稿的匹配范围，未增加模型载荷、可采纳字段或权限。终止时按[固定提示](../03-specs/api/preview-delta-api-astra.md#单轮结束后的提示)说明单句已结束。

只有采纳才改变待审卡。前台隐藏其他入口不构成鉴权，服务器必须验证当前可用动作、任务、媒体会话、一次性引用和版本。并发项目变更先使未采纳提议失效，原操作依其旧契约独立校验。版本、授权或结果未知时不能用普通路径补救。退出或关闭此能力不改已发布项目。
