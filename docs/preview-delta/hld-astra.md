# 本机预览反馈的信任边界

[范围](spec-astra.md) · [决策](../adr/0031-preview-delta-astra.md) · [数据和失效顺序](lld-astra.md)

已有的三条路径各有用途。[固定试用](../../tools/charades-lab/recall_trial.py)没有真实任务、已应用 Spec 和累计 Diff。[框选起草](../../tools/charades-lab/project.py)的 `_draft` 会走 [project_model.draft](../../tools/charades-lab/project_model.py) 的订阅路径。普通 `clarify` 只拿发言、旧卡和范围，[关麦后仍可完成已受理整理](../03-specs/api/spec-conversation-api-astra.md#页面与服务端的分工)。三者都不能直接承担本契约的项目核对与撤权保证。

## 隔离进程

[#111](isolated-results-astra.md) 只在 [published](../../tools/charades-lab/delta_fixture.py) 的临时 Git 项目和发布替身上创建 [experiment](../../tools/charades-lab/delta_http.py)。它单独绑定 loopback 端口，不提供网页、项目选择、通用 action 或任何启动开关。宿主时钟、声窗和选择器在独立的 [Node 模块](../../tools/charades-lab/preview_delta.cjs)中接收合成数据。测试客户端模拟手势和授权，不读取实际媒体。

前版通过现有 ProjectLab 的原动作建立，旧卡和改动内容由仅限两次调用的替身生成，Vite 发布代次为受控回执。核对、采纳和恢复使用真实项目状态，未安装或执行临时项目依赖。真实页面、真实用户手势、与其他模式共用的准入锁和真实发布证明留给 C。隔离监听器没有第二种媒体模式，不能据此证明并行模式互斥。

## 单轮数据流

1. **可信宿主**先取得本人对重载的同意，做[无媒体准备](lld-astra.md#单轮授权和清退)。由受信控制器证明提供的发布代次，宿主核验新 iframe 的窗口、加载代次、预览 origin、挂载地址和可见区域。用户核实页面并分别授权后，激活成功才采样。沿用 [dialogue_frame.js](../../tools/charades-lab/dialogue_frame.js) 的限制能力和 [recall.js](../../tools/charades-lab/recall.js) 的像素选择器。预览内容、网页消息、DOM 文本、颜色和客户端区域均不可信。禁止由业务事件、按钮名、URL 参数或已知提示时刻提供答案。
2. **本机识别**按[候选声窗末端](lld-astra.md#音画对齐)冻结证据，迟到消息不能带入后续帧。由本机 SenseVoice 生成完整定稿。单独的[全句检查](lld-astra.md#自然说法和完整订正)排除控制、无效发言与范围外要求，不能削弱 #55 的控制保护。仅有唯一合格候选才调用本机 Qwen3-VL。沿用 [read_hint](../../tools/charades-lab/preview_recall.py) 的固定读字问题、单图、空历史、空音频及服务端核实的阶段和版号。视觉输入不含口述、文件名、路径、源码、Spec、Diff 或命令。不解析模型给的动作，不展示未校验的流片段。
3. **用户核对**只展示有效的限定目标和明确改动。区域、文案和版本共同帮助人辨认，区域单独不能证明目标。两条文字相似、混合、缺证或读到指令时不让用户确认。核对按钮仅指向本次不可复用的提议。拒绝后不得用另一帧再猜。
4. **本机编排**在用户核对后，从服务器重取项目快照，确认变更仍对应现有选区、累计 Diff 和已应用 Spec。将通过白名单的目标与原口述中的颜色映射到指定字段，在内存内确定性构造并比较完整卡片。无第二次生成式调用。不可证明保留项时终止。真实像素是否正确仍需本人判断。
5. **待审卡**由单次采纳动作发布。用户只提交本轮引用，不能上送替代 Spec 或 Diff。采纳前不向项目写入需求、历史或候选，不触及 Harness。采纳后退出媒体会话，标准批准流程独立生效。断线只读核对，不代发任何动作。

## 模块和职责

| 拟定位置，均在 `tools/charades-lab/` | 权限上限 |
| --- | --- |
| `preview_delta.js`、`project.js` | 核对挂载、管理同意、展示单句倒计时、失焦即停、展示候选和字段级差异，显式采纳 |
| 新入口专用 `AudioWorklet` | 仅在[有限的样本区间](lld-astra.md#截止与停采)内暂存并推测断句与插话。宿主逐包核验时间和连续性，通过后只交付一份完整首句。与原字幕和语音流隔离 |
| [Vite 控制器](../../tools/charades-lab/vite/runner.mjs) | 在更新前失效旧绑定，核验当次主文档及模块的来源。通过受信进程通道回执，不能让应用脚本决定是否放行 |
| `project_server.py`、`preview_delta.py` | 独立路由、会话互斥、输入限额、单轮识别与取消，无权调用审批或订阅 |
| `project.py` 的 `ProjectLab` 和 [project_git.py](../../tools/charades-lab/project_git.py) | 只从当前项目验证真实上下文，使用原任务校验，漂移或校验异常按[冻结条件](lld-astra.md#漂移与冻结)保留现场，采纳时原子更新待审状态 |

会话边界和项目动作见 [API](api-astra.md)。应用只信任本机控制台和服务器，不承诺识别遭控制的浏览器、伪造整套像素或恶意本机进程。目标选择、用户核对和独立批准共同限制误读影响。没有远端推理、持久化表、协议迁移或新后台服务。
