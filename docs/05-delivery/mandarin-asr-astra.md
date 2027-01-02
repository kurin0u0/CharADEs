# #55 本地交付与验收安排

[需求](https://github.com/kurin0u0/CharADEs/issues/55) · [契约](../mandarin-asr/spec-astra.md) · [验收](../mandarin-asr/ac-astra.md)

| 顺序 | 负责人和动作 | 完成凭据 |
| --- | --- | --- |
| 1 设计 | Owner 指定优先顺序。Astra 在 [#57](https://github.com/kurin0u0/CharADEs/issues/57) 定义数据边界、对照和回退，Neon XHigh 作独立审阅 | 只改文档，PR 审阅通过后跑 CI，合入再开实现单 |
| 2 基线与实现 | Astra 从已含契约的主干开单，先跑旧版，再实现语境理解、界面和可重复的本机评测 | 对照结果、回归、失败记录与测试命令。算法与评测口径按高风险复审 |
| 3 审阅与合入 | Neon XHigh 审阅，重大算法改动请 Claude 复核。若 Claude 配额不足按 Owner 指示以独立 Neon XHigh 复核并注明，不冒充 Claude | 记录每轮改动与复审对应的提交、connector 评论及最终 CI。相同代码通过后由作者合入 |
| 4 本机部署 | Astra 从干净合并树归档，锁定依赖离线安装，核对本机模型和原有开关。使用新副本，保留 #48 | 工具版本、启动结果、测试范围及异常留在 #55。仅绑定回环，不改公网、数据库、权限或订阅设置 |
| 5 真人退出条件 | Owner 自愿在独立副本确认自然说话体验和三次授权。Astra 分开记录通过、失败和未测 | 仅留脱敏汇总。父需求等待真人验收，不把旧试验或合成通过补记成真人成绩 |

## 交付记录

契约 [#58](https://github.com/kurin0u0/CharADEs/pull/58) 已合入 `318d83e`。实现单 [#59](https://github.com/kurin0u0/CharADEs/issues/59) 及[配对结果](../mandarin-asr/evaluation-astra.md) 对应本机试用。审阅、复查和 CI 以 PR 最终提交为准。部署结果及单独的 M5 在 #55 留痕。回退基线为 `318d83e`。

## 启动和停止

按[工具 README](../../tools/charades-lab/README.md)准备可信项目，以 `--discover-stack --realtime local --stream-notes --hands-free` 启动。权限默认关闭，未批准不向编码订阅发送源码。试用前核对选区、输入设备和语音确认状态。没有付费 API 或云端回退。

发现错误批准、数字被猜测、权限变化或原始内容泄露立即停止。保留已有任务，先核对 Git 和批准阶段，禁止自动重写。另起干净目录用实现前主干和新项目副本回归。切换工具不回滚用户项目，不接管旧会话。

## 第二轮 · #61

1. Astra 提交节点契约，由 Antigravity Neon XHigh 评审，按风险另开独立复核。复核通过后再跑 CI。文档合入后单开实现 Issue。
2. 从合入点切短分支，先写测试。按[配对计划](../mandarin-asr/tdd-astra.md)记录两个模型在相同输入上的表现及不启用条件。实现与评测使用高风险双审。Claude 额度不足时依 Owner 指定用独立 Neon XHigh 复核并标明。
3. 只有满足 [A1–A4](../mandarin-asr/ac-astra.md) 的试用路径可保留，审批后跑 CI，合入再核对主干。自干净合并树部署新项目副本，仅监听回环地址。验证记录留在 #55。真人 M5 后续自愿参加。
4. 不动 #48。关闭复听开关即可停用第二个解码器。若需回退工具，用本轮前 `1fce6df` 另起副本，保留用户对话和工作区。

#62 已合入 `a987eb8`。实现单 #63 的[声学对照](../mandarin-asr/acoustic-evaluation-astra.md)分开记录原始定稿、复听与实际采用。安装和启动见[本机操作](../../tools/charades-lab/README.md)。首选识别器需要在每次开麦前单独选择。

## 第三轮 · #67

契约经两份独立审阅和 CI 合入后再开实现单。Astra 负责主实现、测试与交付。Antigravity Neon XHigh 独立审阅，Claude 周额度不足时采用 Owner 指定的独立 Neon XHigh 替补。每个 PR 修订后再次审阅当前 head，批准后重跑 CI。保留 GitHub 与 connector bot 回执。

合并后从干净版本另起独立 nodefun 副本，用本机模型与 Chrome 核对 A7–A9。新入口沿用 `--realtime local --stream-notes --mandarin-relisten`。只看转写可关闭对话。关闭复听开关恢复单一识别器。若发生授权或错误拼接问题，停止新入口、保留工作区，用 `38b9ad2` 在新副本验证回退。#48 和原试用副本不动。M5 仅由本人另行参与。

契约 PR [#68](https://github.com/kurin0u0/CharADEs/pull/68) 合入 `b8c9697` 后启动 [#69](https://github.com/kurin0u0/CharADEs/issues/69)。[长句验证](../mandarin-asr/continuity-results-astra.md)单列声学指标、模型对话和注入分歧。合并版部署检查及 CI 以实施单回执为准。

## 第五轮 · #86 对象冲突

1. [契约单](https://github.com/kurin0u0/CharADEs/issues/86)只改文档。先核对[旧版复现和冻结矩阵](../mandarin-asr/tdd-astra.md#第五轮冻结矩阵)，按算法与评测口径高风险双审。Gemini 和 Claude 独立审阅，按[交接流程](iteration-playbook-astra.md)记录最终 head、复查与 CI。作者合入后再派实现单。
2. 实现单从含契约的最新 main 开始。先复现旧版失败，补齐比较、HTTP 与隔离浏览器测试，按 [A10、A11](../mandarin-asr/ac-astra.md#第五轮--对象冲突) 逐项报告。保留原有开关和授权边界。验收失败时停止扩大试用，取消首选或关闭复听，必要时单独回退实现。
3. 本轮不部署新服务，不改变本机模型。M5 由本人单独验收，保留 #55。#48 和 #56 不参与。

契约 [#89](https://github.com/kurin0u0/CharADEs/pull/89) 合入 `79a4f14` 后，[#91](https://github.com/kurin0u0/CharADEs/issues/91) 从 `361bb56` 复现失败并修复。[分层结果与复跑命令](../mandarin-asr/tdd-astra.md#第五轮实测)供独立复核。公开 PR 记录候选 head、双审和 CI。04 独立验证相同 SHA，01 确认放行后由作者合入。若 head 变更须重新验证。仅关闭 #91。

## 第六轮交付

1. [#93](https://github.com/kurin0u0/CharADEs/pull/93) 已合入 `6103170`。[#95](https://github.com/kurin0u0/CharADEs/issues/95) 从 `5f68a6c` 冻结[验收与基线](../mandarin-asr/natural-speech-astra.md)，只改文档。算法与评测口径按高风险处理。Antigravity Gemini Neon XHigh 与 Claude Code Opus 独立审阅，另查 connector bot 和同版 CI。由 01 协调 04 复核，确认相同 head 并明确放行后由作者合入。变更 head 后重新核验。只关闭 #95。
2. 契约合入后等 01 单独派实现。先复现失败，再按 [A12–A15](../mandarin-asr/ac-astra.md#第六轮验收)分层记录，保留每层未测项和失败。不得用合成成绩关闭 #55。画面关联、部署和真人设备授权均不在本单。
3. 若误采、误拦、越权、上下文污染或错误补答，停止扩大试用。结束当前会话，取消本次首选或关闭 `--mandarin-relisten`，重新核对目标、数量及待审卡片。不得重放旧输入或自动批准。必要时另起隔离副本回到实现前版本，保留原项目与任务，针对失败项复验。旧版仍可能误采，不能据回退宣称已修复。

[#98](https://github.com/kurin0u0/CharADEs/pull/98) 合入 `bc99fc6` 后由 01 派 [#99](https://github.com/kurin0u0/CharADEs/issues/99)。[实测记录](../mandarin-asr/natural-results-astra.md)保留复听超时、首份 fallback 和重述增加。暂停扩大试用。公开 PR 须有同一 head 的双审、connector bot 记录、CI 和 04 复核，01 明确放行后作者合入。只关闭 #99，#55 的真人 M5 与口音复验保留。

## 第七轮交付

[#100](https://github.com/kurin0u0/CharADEs/pull/100) 合入 `fa2dfe3` 后，仍有[复听超时、错误回退和重述增加](../mandarin-asr/tail-latency-astra.md#历史样本)。继续暂停扩大试用。

1. [#101](https://github.com/kurin0u0/CharADEs/issues/101) 只交付文档契约。核对 [ADR 0030](../adr/0030-mandarin-relisten-latency-astra.md)、[A16–A20](../mandarin-asr/ac-astra.md#第七轮验收)、分母和默认关闭边界。高风险双审由 Antigravity Gemini Neon XHigh 与 Claude Code Opus 独立完成，同一 head 另查 connector bot 和 CI。01 协调 04 复验，明确放行后作者合并。改版后重新核验。仅关闭 #101。
2. 契约合入后由 01 另派实现。04 保管独立集原清单、合成源与参考，先在不看任何候选结果的条件下冻结[首尾、理解和清退的补充判据](../mandarin-asr/tail-latency-astra.md#独立集预检与补充评分)，只回报版本与冻结状态。此前的静态盘点不能代替验收。02 不查题、不用独立集调参。
3. 先用替身验证失败和退出，再排他安排本机实测。02 执行开发筛查。锁定两臂后，02 用按原规格新合成的公开批次复跑，04 用独立集原合成源复跑。两套报告分开提交版本、命令、失败 ID、逐层统计、观察与未测项。独立集 384 次计划热测只对应 48 个输入，8–12 秒单段不可评。不发布原始媒体、转写、模型输出或凭据。
4. 没有改善、无法确认清退或出现保护退步时停止候选，保留原 4 threads 配置。若已有会话受影响，结束会话、取消首选或关闭复听，重新核对原文和待审卡。旧版仍可能错误回退。即使实验通过，也不自行扩大试用、变更权限或部署。本人手动核对、真实口音与设备下的 M5 继续开放，#55 不关闭。

[#105](https://github.com/kurin0u0/CharADEs/pull/105) 合入 `4b5f673` 后由 01 派 [#107](https://github.com/kurin0u0/CharADEs/issues/107)。[本次筛查](../mandarin-asr/tail-results-astra.md)无合格 B，按第 4 项停止。没有运行时切换或部署。仅交付隔离工具、保护回归和失败证据。沿用同版双审、CI、connector bot、04 独立复验和 01 明确放行，作者合并仅关闭 #107。
