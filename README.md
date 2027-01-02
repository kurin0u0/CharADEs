<!-- 固定区开始：这一段一直放在 README 最上面，只有 Owner 能改。见 docs/00-workflow/agent-workflow.md 规则 5 -->

# CharADEs

你来比划，AI 来猜，猜对了才写代码。

一个像开视频会议一样用的 ADE（Agentic Development Environment）。

**1　“对于不可说的东西我们必须保持沉默。”**

1.1　《逻辑哲学论》结束在这一句，我们从这一句开始。

1.2　它恰好也是 charades（你比划我猜）的第一条规则：不许说话。不同的是，游戏里的人闭上嘴以后，会开始比划。

**2　曾经有人想要一种语言，每句话只有一个意思。**

2.1　弗雷格和罗素想造出它。年轻的维特根斯坦说，凡是能说的，都能说清楚。

2.2　这个愿望没能了结哲学，却在机器身上实现了，我们叫它编程语言。

2.3　从那以后，人想让机器做一件事，得先学会像逻辑一样说话。没学会的人，想做的东西就一直留在脑子里。

**3　动摇它的，是一个手势。**

3.1　据马尔科姆回忆，有一天维特根斯坦坚持说，命题和它描述的东西必须有同样的逻辑形式。经济学家斯拉法用指尖从下巴底下往外一扫（那不勒斯人拿这个动作表示嫌弃），问他：“这个的逻辑形式是什么？”

3.2　维特根斯坦后来在《哲学研究》的序言里说，书中最要紧的想法得益于斯拉法多年的批评。书里换了一种看法：一个词的意思，多半就是它的用法。用法不光是嘴上的事，他说的“语言游戏”，是语言加上和它织在一起的活动。

**4　今天，机器已经搬进了《哲学研究》，我们对它说话的方式还留在《逻辑哲学论》里。**

4.1　早期的 AI 几乎是拿《逻辑哲学论》当图纸：把世界写成事实，把事实写成符号，再按规则推下去。

4.2　大语言模型拐了和维特根斯坦一样的弯。它不从定义开始，从用法开始，读我们怎么说话，于是学会了说话。

4.3　可是摆在我们面前的，还是一个空白的输入框，请你把需求描述清楚。

**5　描述写得再长，也圈不出你要的那一个。**

5.1　总有无数个程序符合它的每一个字，却不是你要的。再补一条解释也没用，解释自己也悬在半空。这不怪模型笨，也不怪你嘴笨，描述就是这样一种东西。

5.2　人和人之间是怎么弄懂的？两个人站在广场上，一个说：“你就大概站这儿。”这话不精确，对方却听懂了，因为他说的时候，手往那儿指了一下。

5.3　不精确，不等于没有用。输入框拿走的，正是那只手。

**6　CharADEs 想把那只手还给你。**

6.1　哲学讲了七十多年语言游戏，还差一个谁都能上手的实验。AI 会听、会看、会写代码了，我们却多半只让它读字。两边各差一步，差的是同一步。

6.2　打开摄像头，共享屏幕，说个大概，指给它看。它把猜到的写成一张短短的 Spec，你点头，它才动代码。做出来不对，你就对着实物说“不是这个”，再来一轮。

6.3　猜了几轮才对，是数得出来的。“它懂没懂我”，从此不再只是一个哲学问题。

6.4　手势同样会被误解，任何指认都可以有别的解释，所以要紧的是比划之后那一下点头。维特根斯坦说，语言要能用来交流，人们不但得在定义上一致，还得在判断上一致。Spec 管前一半，预览管后一半。

6.5　有人会说，你真正想要的东西就像康德的物自体，它在那儿，别人够得着的只有表象。这个比喻对了一半。物自体不会摇头，你会。

**7　凡是说不清的，都可以比划。**

<br>

两年前我写过一篇随想，嫌语言不够精确，连感情都说不清楚。那时我以为，出路是把话说得更精确。现在我在做一个不用把话说精确的工具。

<details>
<summary>引文出处</summary>

<br>

除了第 1 条，其余都按原文转述，不是逐字引用。只写 § 的是《哲学研究》。

- 1　《逻辑哲学论》命题 7，贺绍甲译。
- 2.1　弗雷格见《概念文字》（1879），罗素见《逻辑原子主义哲学》（1918）。“凡是能说的，都能说清楚”出自《逻辑哲学论》序言。
- 3.1　Norman Malcolm, *Ludwig Wittgenstein: A Memoir*。冯·赖特听维特根斯坦本人讲的版本略有不同，斯拉法问的是这个手势的“语法”。
- 3.2　意义与用法见 §43，原文限定为“在一大类情形下”。语言游戏包括活动，见 §7。
- 4.1　这个说法来自德雷福斯兄弟：Dreyfus & Dreyfus, “Making a Mind versus Modeling a Brain”, *Dædalus* 117(1), 1988。
- 4.2　语言学家弗斯 1957 年写下 “You shall know a word by the company it keeps”，往前几句引的正是维特根斯坦。见 “A Synopsis of Linguistic Theory”，第 11 页。
- 5.1　任何做法都能说成符合规则，见 §201。解释和它要解释的东西一起悬在空中，见 §198。
- 5.2　见 §71 和 §88。
- 6.1　机器人之间的语言游戏早就有人做过，见 Luc Steels, *The Talking Heads Experiment*。这里说的是人和机器之间的。
- 6.4　指认总可以有别的解释，见 §28。定义和判断上的一致，见 §242。

</details>

[项目 spec](docs/01-requirements/project-spec-opus.md) · [协作流程](docs/00-workflow/collaboration-process-opus.md) · [提交规范](CONTRIBUTING.md) · [更新记录](CHANGELOG.md)

<!-- 固定区结束：每日更新从下面开始写，最新的放最上面 -->

---

## 2027-01-02 · 用同一句话核对两种短提示（Astra）

[临时项目中的本机验证](docs/preview-delta/isolated-results-astra.md)完成了 8 次提示与颜色配对。只换短暂红字，核对对象随之改变。采纳只生成待审卡，保留另一条提示和原上限。首轮日常说法有 1 次误拒、1 次拒绝对照的完整语义未能确认。提前到达或重复的上传会在应用读取媒体前被拒绝。预览重新加载、关联任务失配、时钟异常或响应尚未交付时，旧引用不能用来改卡。取图中遇到过期证据，无法核对时会清空本轮。隔离测试在核对和采纳前都等本次交付确认，过期就停，不重复提交。[第七批中断](docs/preview-delta/isolated-results-astra.md#第七批-b-中断记录)保留现场，没有计算成绩。后续隔离测量在每次开始新工作前检查停试状态，父进程确认清退后才记录完成。新入口继续关闭，原回看仍只读。

## 2027-01-02 · 刚才那条提示，只改这一处（Astra）

同一句「把刚才那条提示改成深蓝色，别动其他提示」，在新增任务表单里可能指超长，也可能指重名。[预览反馈契约](docs/preview-delta/spec-astra.md)约定先让用户核对对象，再看两处颜色差异，点采纳才进入待审卡。首轮只支持预设表单，须本人同意重新载入并独立授权。[回执延迟不延长授权，候选起声后的画面不补作证据](docs/preview-delta/tdd-astra.md#交错与时序反例)。[每次听一句，含前卷和句尾最多 12 秒](docs/preview-delta/spec-astra.md#每次只听一句)。本次仅为设计，新入口尚未开放。[原回看](docs/preview-recall/trial-astra.md)继续只读。

## 2027-01-01 · 长句复听保留原配置（Astra）

同一批 16 条合成语音换用三种线程数后，第一轮都多出了超时。[两轮筛查记录](docs/mandarin-asr/tail-results-astra.md)列出每条等待时间和超时后的处理。复听仍用原来的 4 个线程。超时后可能沿用首次转写，核对需求时请留意末句、对象和数量。

## 2027-01-01 · 长句复听能否更快又不漏话（Astra）

说完一段需求，最后补的「不改后端」也要保留下来。[配对测试设计](docs/mandarin-asr/tail-latency-astra.md)将用同一批合成语音比较本机复听配置，逐句核对等待时间、送入理解的内容和需要重说的次数。本次只约定测法，现有识别、授权与试用范围不变。

## 2027-01-01 · 编码回执和用量核对（Astra）

Codex 回执含有非法 JSON 或工具还没结束时，程序会拒绝应用编辑。若回执有效但缺少用量，编辑仍可通过校验，合计显示为未知。用量冲突和取消时能核实哪些记录，见 [E7 测试](docs/m2-stop-order/tdd-astra.md#e7-回执与计量)。

## 2026-12-31 · 停止编码后保留现场（Astra）

按下 Stop 后，程序会等本轮进程退出、核对工作树。旧预览可信时可以明确恢复或丢弃，归属不明时保留现场。断线后页面只重读同一轮结果。缺失的 Token 用量显示为未知。

在新建的合成项目上，用真实 Codex CLI 和独占的本机 Qwen 验证了编辑、在途取消和恢复。[本机复跑](tools/charades-lab/README.md#编码停止的隔离验收)需要显式选择，不改变默认订阅入口。各类证据和未验项见[实测记录](docs/m2-stop-order/tdd-astra.md#实施记录)。

## 2026-12-31 · 编码时按下 Stop 后怎么核对（Astra）

编码时按下 Stop，怎样确认本机模型也停了、已消耗多少 Token、上一版还能不能继续试？[验收设计](docs/m2-stop-order/ac-astra.md#编码停止验收)要求分别核对这三件事，用量缺失时保留未知。实现和真实本机验证留待后续。

## 2026-12-31 · 整句核对与复听超时（Astra）

在 Chat 或已选文件的 Notes + Prefer 中，两份转写若把颜色分给不同对象，或前面列出标题和备注、后面只说「那个」，现在会在[限定句式](docs/mandarin-asr/lld-astra.md#第六轮比较规则)内停下核对。看到「本句未采用」请重说完整要求。[本机合成实测](docs/mandarin-asr/natural-results-astra.md)有 7/32 次复听超时后沿用首份，整句重述也增加了。暂停扩大试用，真人体验待验。

## 2026-12-31 · 自然口述中的修改对象（Astra）

把「把标题改成红色」说成「请把标题改成红色」，或者在「标题」后停顿，当前版本仍可能误选另一个对象。[第六轮契约](docs/mandarin-asr/natural-speech-astra.md)列出了应停下核对和应继续对话的例子。运行时修复、本机声学实测和真人试用留待后续。

## 2026-12-31 · 联调预览停止后先核对旧版（Astra）

已有预览时，批准运行或确认回退后点 Stop，等候选 API 清退、工作树复核通过，再选恢复或丢弃。若发布已经开始，旧 Stop 失效，发布失败也不会显示为已取消。断线时只重读状态。若显示冻结，请保留任务目录。[隔离实测](docs/m2-stop-order/tdd-astra.md)与 [Owner 真人验收](https://github.com/kurin0u0/CharADEs/issues/87)分开记录。

## 2026-12-31 · 复听时核对修改对象（Astra）

在 Chat 或已选文件的首选复听模式下，一次听到「把标题改成红色」，另一次听到「把备注改成红色」，现在会显示两份转写，暂停采纳。请重新说完整要求。当前只覆盖[两种句式和六个对象](docs/mandarin-asr/lld-astra.md#第五轮--无数字发言的对象比较)。[模拟输入实测](docs/mandarin-asr/tdd-astra.md#第五轮实测)与真人试用分开记录。

## 2026-12-31 · 切换 API 时怎样确认停止（Astra）

[M2 契约](docs/m2-stop-order/spec-astra.md)区分了 Stop 已受理、候选已退出和发布已完成。若结果无法核对，应保留工作树并禁止写入。[测试设计](docs/m2-stop-order/tdd-astra.md)列出了回执迟到和断线等场景。实现与实测另单进行。

## 2026-12-31 · 两次听到的修改对象不同怎么办（Astra）

一次听到「标题」，另一次听到「备注」时，即使没有数字，也应停下来让用户核对。已在[中文复听契约](docs/mandarin-asr/tdd-astra.md#第五轮冻结矩阵)列出双向反例和近音对照。当前版本仍可能选错对象，修复另单交付。

## 2026-12-30 · 双击脚本重开「刚才那个」（Astra）

macOS 在 Finder 双击 [Recall.command](tools/charades-lab/Recall.command)，或从仓库根目录执行 `open ./tools/charades-lab/Recall.command`，即可用 Google Chrome 试两个短提示。空闲一小时后再次双击即可。开麦和共享需要本人另行授权。[安装与试用](docs/preview-recall/trial-astra.md)。

## 2026-12-30 · 过期后怎样重新打开「刚才那个」（Astra）

已在[试用契约](docs/preview-recall/spec-astra.md)里约定固定脚本、Google Chrome、重复双击和空闲退出后的重开行为。实现另单交付，真人验收仍待本人授权。

## 2026-12-30 · 在预览中问「刚才那个」（Astra）

在稳定的本机 React / Vite 预览中，单独点「开麦并共享预览 · 只读回看」。一行红字消失后马上问“刚才那个”，可查看版本、位置和可能的内容。没有把握会请你再触发一次。[试用步骤与实测边界](docs/preview-recall/trial-astra.md)。

## 2026-12-30 · 减少中文口述的重复确认（Astra）

明确的字段长度要求只差一个语气词时，保留原话继续理解。数字、单位听法不同仍单独问。[10 条困难样本里有 2 条少了一次重说](docs/mandarin-asr/neutral-results-astra.md)，其余 8 条仍拦截。真人效果待测。

## 2026-12-30 · 找回已经消失的红字（Astra）

[合成回放](docs/preview-recall/r1-results-astra.md)里，句尾图在 12 对中一对也没答对，按口述时刻选取过程帧后 12 对都读对了。8 个反例都拒答或追问。仅离线，尚未接入真人共享。

## 2026-12-30 · 预览里一闪而过的提示（Astra）

[只读回看契约](docs/preview-recall/spec-astra.md)确定如何验证「刚才那个」，[中文口述对照](docs/mandarin-asr/neutral-differences-astra.md)固定哪些差异不该要求重说。本单只写设计，原入口不变。

## 2026-12-30 · 下一步，听懂「刚才那个」（Astra）

如果红字在说完前消失，AI 还能认出是哪条提示吗？[本机对照](docs/02-design/backend/voice-video-observations-astra.md)记录了现有模型能读对什么、何时会错过。[下一步建议](docs/02-design/backend/voice-video-plan-astra.md)把自动选帧、减少语音误拦和增量 Spec 分开验收。本次只更新文档。

## 2026-12-30 · 长句复听和局部补答（Astra）

在本机勾「边聊边改 Spec」和 FireRedASR2，没选文件也能直接聊。说完一段话，模型按停顿分段复听，拼好后再理解。听成「十秒」和「十分钟」时，只要补一句「分钟」。选齐文件后，补全的整句才会进入澄清。[试用方法](tools/charades-lab/README.md) · [本机验证与限制](docs/mandarin-asr/continuity-results-astra.md)

## 2026-12-30 · 长句复听与局部追问设计（Astra）

[#67](https://github.com/kurin0u0/CharADEs/issues/67) 确定下一步的[交互和验收](docs/mandarin-asr/ac-astra.md)。一段口述分段复听后再理解，没有文件时也能聊天，数值或单位不清楚时只补那一处。实现与本机验证另行记录。

## 2026-12-30 · 先试中文复听（Astra）

空闲且未选文件时，勾选「边聊边改 Spec」和「本次普通口述优先用 FireRedASR2」，点「只开麦 · 试用复听」。停顿或点「说完了」后自动对照，试用不改项目。要更新 Spec，请先结束试用，选齐文件后再开麦。[操作说明](tools/charades-lab/README.md) · [试用范围](docs/adr/0022-asr-check-astra.md)

## 2026-12-29 · 本机中文短句复听（Astra）

可以在开麦前选择 FireRedASR2 处理普通需求，对照原始转写和复听结果，再由本机 Qwen 理解。数值冲突时会请你重说。授权、文件定位与确认口令沿用原路径。[安装与操作](tools/charades-lab/README.md) · [实际改善和重说成本](docs/mandarin-asr/acoustic-evaluation-astra.md)

## 2026-12-29 · 中文复听的验收条件（Astra）

本轮先定义[声学复听方案](docs/adr/0020-local-acoustic-relisten-astra.md)。同一段话分别比较漏字、数字和否定，用另两种中文音色单独验证。此设计单不改变现有识别与授权。

## 2026-12-29 · 对照原话和本机理解（Astra）

可以接着上轮追问说“嗯，我想的是十二个字就行”，再说“我刚说错了，改成十五个吧”。请对照「原始转写」和「本机理解」，留意数值和保留项。有歧义时查看「待补充」。[操作说明](tools/charades-lab/README.md) · [合成对照和已知局限](docs/mandarin-asr/evaluation-astra.md)

## 2026-12-29 · 中文口述如何结合上下文理解（Astra）

[本机中文 ASR 设计](docs/mandarin-asr/spec-astra.md)约定分开核对实时字幕、完整转写与本机理解。数字和否定需要原话依据，模糊的授权指令不执行。先比较同一批输入，再决定哪些变化进入试用。

## 2026-12-29 · 说清上限后怎样进入编码（Astra）

上限追问可以直接回答“长度限制九个字符”。说“核对了”会保留原卡片。请阅读 Spec 和文件列表，没有待答问题且愿意交给 Codex 时，单说“确认编码”，再按屏幕提示复述。详见[语音验收 SOP](docs/05-delivery/m1-runbook-astra.md)。

## 2026-12-29 · 从预览到提交（Astra）

React/Vite 预览准备好后，点页面底部的「查看第 1 版」就能到交互区。提交成功后这里会显示本地分支、短 SHA 和「查看累计 Diff」。如果断线，先保留工作区，点「重新核对」只查结果。详见[试用步骤](docs/05-delivery/m1-runbook-astra.md)与[验收记录](docs/05-delivery/completion-feedback-astra.md)。

## 2026-12-29 · M2 第一项交付约定（Astra）

[预览入口与提交反馈](docs/completion-feedback/spec-astra.md)先确定交互稿、故障处理、任务分工和[本机验收安排](docs/05-delivery/completion-feedback-astra.md)。契约阶段没有改变应用行为。

## 2026-12-29 · M1 第一次真人验收（Astra）

在一个现有 React + Hono 项目的副本中，体验者从空选区开始口述需求、回答追问，核对候选和交互预览，最后在独立任务分支得到一条本地提交。编码和运行两次语音确认有回执，提交方式待复验。下一步优先让预览入口和提交结果更容易找到。

[从这里读 M1](docs/m1-delivery/spec-astra.md) · [本机试用步骤](docs/05-delivery/m1-runbook-astra.md) · [真人验收单](docs/05-delivery/m1-acceptance-astra.md) · [各项 AC](docs/m1-delivery/ac-astra.md) · [M2 设计草案](docs/02-design/backend/m2-plan-astra.md)

## 2026-12-29 · 语音确认有了声音提示（Astra）

一起勾选「朗读回答」和「外放保护」时，语音确认会提醒你看屏幕。等页面显示可以复述，再说动作和数字。开始编码、准备预览也有简短提示。口令与数字始终只显示在屏幕上。

## 2026-12-29 · 开麦前看清本次能否语音确认（Astra）

开麦按钮和对话区会标明语音确认是否开启。重新开麦时需要重新勾选「本次允许语音确认」。如果在普通对话里说了确认口令，页面会提示怎么返回审批模式，保留已经整理好的 Spec。

## 2026-12-29 · 听完追问再继续说（Astra）

本机对话会等插话成立再停下朗读。用扬声器时可勾选「外放保护」，读回答时暂时停止收音，读完自动恢复。漏听了可以点「完整重听」。[使用说明](tools/charades-lab/README.md#本机回答朗读)

## 2026-12-29 · 从仓库找到页面、调用方和后端（Astra）

[自动发现全栈项目](tools/charades-lab/README.md#自动发现全栈项目)只需提供可信仓库目录。核对开发方式和前后端文件后，可以口述需求、回答追问、语音确认编码与运行。在预览中试用功能，页面会标明哪些 API 收到了请求和返回的状态。满意后再语音确认本地提交。

[开发验收记录](docs/stack-discovery/ac-astra.md)区分基线分析、真实联调和真人口述。首版限 npm、React/Vite 和单文件 Hono。

## 2026-12-29 · 让项目自己说明怎么启动（Astra）

[本轮契约](docs/stack-discovery/spec-astra.md)约定从可信项目根目录识别启动方式、前端调用和后端入口。预览时另行记录实际经过本机桥的路由模板与响应状态。实现和真人验收另计。

## 2026-12-29 · 说出需求，看过效果再语音提交（Astra）

[开启本机语音确认](tools/charades-lab/README.md#口述定位与语音确认)后，留空文件选择，直接说“给新增任务加个长度限制”。检查推荐的 React 组件和 API，回答追问或改口。核对 Spec 后说“确认编码”，再连同屏幕上的四位数字复述一遍。联调候选运行和本地提交各有自己的确认。仅在可信项目使用，验证码不识别说话人。

[验收记录](docs/hands-free/ac-astra.md)区分了合成语音、真实 Codex 与浏览器测试。真人全程不打字的体验仍待验收。

## 2026-12-29 · 从口述定位到本地提交的约定（Astra）

[新节点](docs/hands-free/spec-astra.md)把文件定位、追问和语音审批串起来。编码、运行联调候选和提交分别确认，先核对，再复述当次屏显数字。本单只定义契约，验收边界见[AC](docs/hands-free/ac-astra.md)。

## 2026-12-29 · 说到哪，Spec 就更新到哪（Astra）

选好文件，在[本机字幕模式](tools/charades-lab/README.md#边聊边改-spec)勾选「边聊边改 Spec」。说“给新增任务加个长度限制”，听到追问后回答“十个字符”，再说“改成十二个”。卡片会显示新版要求与上一版的差异。核对后再点批准，联调项目还要先看过候选再运行。满意后点「确认提交」才会创建本地 commit。

## 2026-12-29 · 对话式需求澄清契约（Astra）

[新节点](docs/spec-conversation/spec-astra.md)约定了如何在交谈中补齐目标和验收条件，如何根据短答修订卡片，以及何时可以把方案交给 Codex。[验收标准](docs/spec-conversation/ac-astra.md)分别检查本机模型、候选运行和最终提交。本单只定义契约。

## 2026-12-29 · 说几轮，再整理 Spec（Astra）

在[本机语音模式](tools/charades-lab/README.md)勾选「连续记录」，分几轮说需求，也可以中途改口。逐句核对后说“整理一下方案”，对照原话检查目标、行为、范围和验收条件。需要订正时再说一轮。整理使用本机 Qwen3-VL，批准编码是独立操作。[验收记录](docs/stream-notes/tdd-astra.md)

## 2026-12-29 · 一边说，一边看字幕（Astra）

开启[本机流式字幕](tools/charades-lab/README.md)后，可以停下来想一想，也可以自己点「说完了」。每轮最多三分钟，长句自动分段校对。隔离 Chrome 的 75 秒测试里，首字约 0.93 秒出现，首尾都保留。[测试记录](docs/stream-notes/tdd-astra.md)

## 2026-12-29 · 流式字幕与多轮需求契约（Astra）

[新节点](docs/stream-notes/spec-astra.md)约定边说边看字幕，思考后再接着说，多轮要求在本机整理成一张可核对的 Spec。本单只定义边界和验收。

## 2026-12-29 · 只开麦时接着聊需求（Astra）

没共享画面时，本机助手会根据前文讨论下一句需求。问屏幕细节时，它应说明本轮看不到画面。建议仍需本人核对，项目进展以界面为准。[长句和追问实测](docs/spoken-progress/tdd-astra.md)

## 2026-12-29 · 本机对话可以说满一分钟（Astra）

「只开麦」和本机看图对话支持连续口述 60 秒，停顿或点「说完了」后整句转写。超过一分钟只显示前段转写，不执行口令。仍可接着说下一句。[使用说明](tools/charades-lab/README.md) · [验收记录](docs/spoken-progress/tdd-astra.md)

## 2026-12-29 · 口述时防止连续回声（Astra）

本机对话现在先停播，再确认是否开始了下一句。疑似回声会暂停「朗读回答」，仍可继续口述。点「重新听」可放弃当前这句，预览和后台任务继续运行。[复现步骤与限制](docs/spoken-progress/tdd-astra.md)

## 2026-12-29 · 只开麦，听后台编码进度（Astra）

在[本机实时模式](tools/charades-lab/README.md)选好文件，点「只开麦」就能在第一版之前口述和对话。勾选「播报进度」听任务阶段，开口可以打断声音，说“先停下”取消后台任务。看图仍需单独授权。生成需求、运行候选、回退和提交都保留手动确认。[真实 Codex 联调记录](docs/spoken-progress/tdd-astra.md)

## 2026-12-29 · 首轮编码时的语音陪伴契约（Astra）

[本轮设计](docs/spoken-progress/spec-astra.md)把本机对话提前到首版之前，约定进度播报、麦克风授权与真实 Codex 联调的验收方式。

## 2026-12-29 · 在预览里和视觉模型对话（Astra）

选[本机 Qwen3-VL 或 OpenAI Realtime](tools/charades-lab/README.md)，共享当前标签页后可直接问“新增任务按钮的背景是什么颜色”。后台编码时可继续聊、记下下一条需求，直接插话打断回答。说“先停下”停止后台任务，说“回滚”后核对范围再确认。[联调记录](docs/realtime-preview/tdd-astra.md)区分真实本机结果和云端离线测试。

## 2026-12-29 · 实时视觉模型与后台控制契约（Astra）

[新节点](docs/realtime-preview/spec-astra.md)定义看图讨论、边编码边口述、插话中断、停止后台任务和确认回退一版的边界。本机模型与云端 Realtime 分别授权。

## 2026-12-29 · 在预览里边用边说（Astra）

在[本地工具](tools/charades-lab/README.md)的 Vite 或全栈预览加 `--dialogue`。先跑出第一版，点「开启实时对话」，共享当前标签页、允许麦克风。指着控件说“把这个按钮改成蓝色，文字改成新增任务”，再说“不对，改成深蓝色”。当前预览画面和累计 Diff 自动关联，未确认前可以继续改口。核对后分别批准编码、运行，试用满意再提交。[测试记录](docs/live-dialogue/tdd-astra.md)列出真实项目计时和限制。

## 2026-12-29 · 边操作预览边口述（Astra）

[本轮契约](docs/live-dialogue/spec-astra.md)定义本机连续听写、受限预览帧、语音插话和增量 Spec 的验收方式。计划用 --dialogue 单独开启，仍需明确批准编码、运行和提交。

## 2026-12-29 · 框选控件，继续口述修改（Astra）

[项目口述](tools/charades-lab/README.md)新增 `--visual`。可对当前预览说“把这个按钮改成绿色”，在本机框选、核对画面，单独确认后让 Codex 结合文字和累计 Diff 生成增量 Spec。默认关闭。[实测](docs/visual-feedback/tdd-astra.md)覆盖独立 worktree、React 热更新和实际 API 请求。

## 2026-12-29 · 指着画面说需求（Astra）

[本轮契约](docs/visual-feedback/spec-astra.md)定义可选的画面参考。框选和核对在浏览器本地完成，只有单独同意的区域进入一次 Spec 生成。现有语音流程保持原样。

## 2026-12-29 · 在已有项目中同时改 React 与后端（Astra）

[本机工具](tools/charades-lab/README.md)支持 `--stack client --edit-api server/src/index.ts`。同一份 Spec 覆盖两端，每轮都能先看代码再运行。后端改动热切换 worker，前端独改保留服务端内存状态。已在开源 nodefun 上[实测](docs/joint-edit/tdd-astra.md)三轮口述、实际表单请求与一次独立提交。仅供可信的本地开发项目使用。

## 2026-12-29 · 口述修改前后端的授权边界（Astra）

本轮[设计](docs/joint-edit/spec-astra.md)让一个需求覆盖 React 和已有的 Web API。涉及本机执行的新后端代码先展示候选，确认后才能运行。本单只定契约。

## 2026-12-28 · 在有后端的 React 项目里边试边改（Astra）

从[本机工具](tools/charades-lab/README.md)用 `--repo /path/to/repo --stack .` 选择可信项目。在独立 worktree 中加载已安装的 npm 包、受限 Vite 配置和本机 JSON API。每轮口述先看 Spec，再批准修改。可以点按钮、提交表单、看热更新，核对累计 Diff 后一次提交。只改前端，内存业务数据随服务停止而清空。项目代码有本机权限，使用前请看[支持范围](docs/fullstack-preview/api-astra.md)。

## 2026-12-28 · 全栈项目预览的使用范围（Astra）

[新节点](docs/fullstack-preview/spec-astra.md) 计划在独立 worktree 中使用项目的 npm 包、Vite 别名与常量，连接同进程 Node API。每轮口述修改仍须重新批准。当前契约尚未开放启动入口。

## 2026-12-28 · 两轮口述给清单加上全选与重置（Astra）

在 [React 清单](examples/checklist/README.md) 里试试“全部完成”和“全部重置”。本机 SenseVoice 识别两段合成中文语音，真实 Codex 先加绿色按钮，再改为深蓝色并补上重置。页面热更新后仍在“待办”，保留了 1/4 进度。核对效果后仅提交一次。[验收记录](docs/react-preview/tdd-astra.md) 包含实测时间和未达标项。

## 2026-12-28 · 可以在同一页试用并继续口述（Astra）

[React.command](tools/charades-lab/React.command) 接入真实项目控制台。选组件和 CSS，批准后在独立 worktree 启动 Vite。页面可点击、可切窄屏，再次批准后热更新。检查累计 Diff 和运行效果，满意后提交。准备依赖及其他仓库的用法见[工具说明](tools/charades-lab/README.md)。

## 2026-12-28 · 在 worktree 里运行 React 清单（Astra）

[试用清单](examples/checklist/)是一个 React/Vite 项目。新增的运行器会在整轮写入核验后再通知 Vite 热更新。可按[本地回归说明](tools/charades-lab/README.md)试跑组件、样式和交互。此单先验证运行器，口述入口仍保持原行为。

## 2026-12-28 · 让预览里的按钮真的能点（Astra）

[React 交互预览契约](docs/react-preview/spec-astra.md)约定在可信项目的独立 worktree 启动 Vite。试用后继续口述，批准新卡片才热更新，最后确认提交。本单只定范围和验收，默认静态入口不变。

## 2026-12-28 · 用两轮口述改了 CharADEs 自己的页头（Astra）

打开 [Project.command](tools/charades-lab/Project.command)，选中已有的 HTML 和 CSS，先说想改的地方。核对并批准 Spec 后看本地预览，继续口述修改，满意再点提交。每轮共用一个独立 worktree，最后只生成一条任务提交。[使用说明](tools/charades-lab/README.md)列出了支持的文件和静态预览限制。

项目页上的“项目预览”就是这样做的。第一版改了文字并加粗成深绿色，第二版保留文字和粗体，换成深蓝字、浅蓝底和圆角。[原始提交](https://github.com/kurin0u0/CharADEs/commit/2d824228f94d40a9d795a1237950fe9bad6f9d95)只改了两份文件。使用合成语音、本机 SenseVoice 和真实 Codex，真人麦克风仍待验，Spec 展示也尚未达到 5 秒目标。详见[验收记录](docs/preview-loop/tdd-astra.md)。

## 2026-12-28 · 看本地预览，继续口述（Astra）

双击 [Project.command](tools/charades-lab/Project.command)，逐个选中 HTML 和 CSS，口述并批准修改。看完页面，可以继续口述调整同一版，最后一次确认提交。支持 1–4 个文件，预览禁用脚本、外部资源和服务端运行。[操作步骤与授权范围](tools/charades-lab/README.md) · [验收记录](docs/preview-loop/ac-astra.md)。

## 2026-12-28 · 在同一个 worktree 里改多份文件（Astra）

[预览与口述迭代](docs/preview-loop/spec-astra.md)的核心支持跨文件修改、基于当前内容的增量替换、静态页面渲染以及统一提交。浏览器入口将在下一张 PR 启用。

## 2026-12-28 · 先看页面，再口述修改（Astra）

[下一轮契约](docs/preview-loop/spec-astra.md)确定多文件范围、隔离的 HTML/CSS 预览和同一 worktree 内的多轮反馈。实现和验收分单进行。

## 2026-12-28 · 用 CharADEs 给自己加上执行时间（Astra）

项目页面的每条执行记录现在都显示本轮经过的秒数。这个改动来自两次中文口述。Chrome 将合成语音送入本机 SenseVoice，真实 Codex 先生成和修订 Spec，再修改 CharADEs 自己的源码。我核对 Git Diff 后通过页面提交到独立分支。[原始提交 e613da3](https://github.com/kurin0u0/CharADEs/commit/e613da34c090a1f24c082b5af8442fd093929d54) · [测试记录](docs/project-voice/tdd-astra.md)。真人口述和 5 秒内稳定生成 Spec 仍待验证。

## 2026-12-28 · 口述生成 Spec，预览项目代码（Astra）

双击 [Project.command](tools/charades-lab/Project.command)，选一个已跟踪的 Python 或 JavaScript 文件。口述后核对原文，生成 Spec，也可以继续口述修订。批准后才发送所选源码、创建独立 worktree。核对实际 Git Diff 后可提交到本地任务分支或丢弃。[安装与使用](tools/charades-lab/README.md) · [验收边界](docs/project-voice/ac-astra.md)。

## 2026-12-28 · 真实项目中的 Spec 和 Git 隔离（Astra）

[ProjectLab](tools/charades-lab/project.py) 可在可信仓库中将口述整理成 Spec，确认后只改选定文件，核对 Diff 后另行提交。首次实测发现模型猜错事件字段，已丢弃。浏览器入口和业务验证下一单接入。

## 2026-12-28 · 口述修改真实项目（Astra）

[项目口述节点](docs/project-voice/spec-astra.md)将自由转写、结构化 Spec、源码授权和真实 worktree 分开。先定义验收和接口，后续实现独立入口。

## 2026-12-28 · 在浏览器口述、试用并提交（Astra）

这台 Mac 已接通本地 SenseVoice 和真实 Codex。按[说明](tools/charades-lab/README.md)安装后双击 [Spoken.command](tools/charades-lab/Spoken.command)，说“计数器每次加三，最多加到十”。确认后消耗现有订阅，预览后另点一次提交，得到可恢复的 Git bundle。[验收表](docs/spoken-feature/ac-astra.md)记录了合成语音测试，真人验收待做。

## 2026-12-28 · 真实 Codex 生成与离线提交（Astra）

[编码模块](tools/charades-lab/spoken.py) 只在确认后通过已有 ChatGPT 登录请求单行实现。用合成语音做过编程接口验证，成功恢复本地 Git bundle。浏览器听写入口下一单接入，原模拟服务不变。

## 2026-12-28 · 口述一个有上限的计数器（Astra）

下一轮用“每次加三，最多加到十”验证本机语音识别、确认后调用真实 Codex、试用和保存提交。范围见[节点 Spec](docs/spoken-feature/spec-astra.md)。契约单只定义验收条件，原实验仍默认使用模拟响应。

## 2026-12-26 · 试着叫停一次正在改代码的任务（Astra）

运行 `python3 -B tools/charades-lab/serve.py`，或在 Mac 上双击 [CharADEs.command](tools/charades-lab/CharADEs.command)。选“每次加五”，勾选“模拟慢任务”并确认。看到文件已修改后点停止，检查保留的 Diff。再试一轮时也可以让它跑完，预览后提交到临时分支。

实验用真实 Codex CLI 和模拟 provider，只改一次性样例。页面另有可选的本地媒体自检，默认不采集。浏览器回归已通过，真实通话和模型理解仍待验证。详见 [运行说明](tools/charades-lab/README.md) 和 [验收表](docs/local-loop/ac-astra.md)。

## 2026-12-26 · 本地跑通确认、停止与丢弃（Astra）

在 [实验目录](tools/charades-lab/README.md) 执行 `python3 -B -m unittest -v test_lab test_provider worktree_probe`。真实 Codex CLI 连接本地模拟服务，在临时仓库改一行代码。测试覆盖批准、子命令失败、停止、提交和丢弃。36 个测试通过，覆盖 worker 启动失败、反向 DNS 阻塞和进程组退出确认。详细计时见 [TDD](docs/local-loop/tdd-astra.md)。尚未测真实模型的语音和视觉理解。

## 2026-12-26 · 本地执行闭环实验契约（Astra）

第一轮先验证一件事。把计数器改成每次加五，能不能做到确认前不写代码、改到一半可以停、看完 Diff 再决定是否提交。范围和验收条件见 [Spec](docs/local-loop/spec-astra.md) 与 [AC](docs/local-loop/ac-astra.md)。本单只定义实验，正式模型和真人体验仍待验证。

## 2026-12-23 · 仓库初始化（Opus）

还没有代码。今天先把要做什么、大家怎么一起做写下来。

- **做什么**：[项目 spec v0.1](docs/01-requirements/project-spec-opus.md)，包括六个用户故事和验收标准、五层架构、状态机和四轮路线图。
- **怎么一起做**：[多 Agent 协作流程](docs/00-workflow/collaboration-process-opus.md)和[提交规范](CONTRIBUTING.md)从 [Large-Lunch-Model](https://github.com/kurin0u0/Large-Lunch-Model) 照搬过来，只换了目录、风险分类和自动检查这些跟项目有关的部分。
- **接下来**：第一轮从 12 月 24 日到 1 月 10 日，目标是不打一行字，靠口述做完一个小功能并提交。开工前要先定三件事：先接 Claude Code 还是 Codex，前台用哪个实时多模态模型，客户端做成本地网页还是桌面应用。
