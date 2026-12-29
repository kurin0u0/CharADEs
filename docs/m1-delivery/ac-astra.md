# 产品 AC 对照 · M1 截止点

来源为[项目 Spec 第 5 节](../01-requirements/project-spec-opus.md#5-用户故事与验收标准)。M1 退出目标单独见[真人验收单](../05-delivery/m1-acceptance-astra.md)。下表覆盖四轮路线图中的产品要求，按整条 AC 判定。**限定通过**指列明的受支持路径有直接证据，**部分**指有功能或局部测量但仍缺条件，**待建**指完整能力尚未具备。小样本不推断 P95。

| User Story / AC | 验证方法 | 当前证据与判定 | 仍需验证或交付 |
| --- | --- | --- | --- |
| US-1 · AC-1.1 | 同时授权采集，检查视觉指代与 1.5 s 首响 | 部分。[本机看图](../realtime-preview/tdd-astra.md)三次首段文字 1370–1494 ms | 真实语音起播、摄像头与多源授权 |
| US-1 · AC-1.2 | 起声到外放停止 ≤500 ms，再核对上下文 | 部分。[受控插话](../realtime-preview/tdd-astra.md)起声至取消 73 ms | 实测声学中断，外放保护暂停收音须另分组 |
| US-2 · AC-2.1 | 末段有效语音至完整卡片 ≤5 s，核对范围与条件 | 部分。[首版曾达 9.594 s](../spoken-progress/ac-astra.md)，[本机澄清](../hands-free/ac-astra.md)仅请求至展示 1.44–2.14 s | 固定起止点，区分冷启动、首版与增量，重测超时 |
| US-2 · AC-2.2 | 保留问题、撤销授权、重放旧确认，检查零任务写入 | 限定通过。[审批测试](../../tools/charades-lab/test_hands_free.py)和[源树检查](../../tools/charades-lab/test_project_flow.py)覆盖本机路径 | 新适配器每次接入都要复跑 |
| US-2 · AC-2.3 | 改口后对照保留项，旧版确认应失效 | 限定通过。[订正试验](../spec-conversation/ac-astra.md)及[歧义回归](../../tools/charades-lab/test_clarify.py) | 覆盖已测场景，跨领域语义准确率待评测 |
| US-3 · AC-3.1 | 对照父提交、独立 ref、授权范围与候选 | 限定通过。[真人双文件交付](../05-delivery/m1-acceptance-astra.md)和[隔离测试](../../tools/charades-lab/test_project_git.py) | Codex 单引擎，由宿主应用补丁 |
| US-3 · AC-3.2 | 同机同输入对比空闲与编码时延，查源树 | 部分。[真实后台问答](../spoken-progress/ac-astra.md)可用，源树干净 | 对照分布、丢轮与超时数 |
| US-4 · AC-4.1 | 注入成功、失败、取消，核 UI 与去重播报 | 部分。[里程碑测试](../../tools/charades-lab/spoken_progress.test.cjs)覆盖固定提示 | 独立事件流、逐项改动与测试失败类型，真人听感 |
| US-4 · AC-4.2 | Stop 信号至进程组退出 ≤2 s，核现场和用量 | 部分。[真 CLI](../project-voice/tdd-astra.md)有强杀与空用量，[356 ms](../spoken-progress/ac-astra.md)仅为 UI 确认 | 区分优雅退出、强杀与未知，验证进程组和消耗 |
| US-5 · AC-5.1 | 候选核准、基础检查后看到 Diff 与可用预览 | 限定通过。[联调](../stack-discovery/ac-astra.md)与[真人预览](../05-delivery/m1-acceptance-astra.md) | 限受支持的构建与运行检查，不承诺自动跑项目任意测试 |
| US-5 · AC-5.2 | 授权指屏，核对帧、Diff 和增量卡 | 限定通过。[合成口述与真实浏览器](../live-dialogue/tdd-astra.md)两次增量 924、913 ms | 同一版真人多轮联调仍需复验 |
| US-6 · AC-6.1 | 回滚请求至仓库一致 ≤3 s，复验前后端 | 部分。[恢复上一版](../spoken-progress/ac-astra.md)1.267 s，[单次丢弃](../project-voice/tdd-astra.md)245 ms | 逐类测恢复、丢弃和外部改动保护。外部副作用不在 Git 恢复范围 |
| US-6 · AC-6.2 | 成功、失败、取消均核全链路耗时、帧数、用量与费用 | 待建。[当前状态](../../tools/charades-lab/project.py)只有部分事件、时长和用量 | M2 先明确缺失值，M3 完成面板，未知成本不能填零 |

## 缺口如何处理

- 交付结果已核，语音提交来源缺证。优先做[新任务复验](../05-delivery/m1-runbook-astra.md)，保留原任务。
- M2 重点关闭 AC-1.2、3.2、4.1、4.2、6.1 的证据缺口，回归 US-2 和 US-5。指标分别计量，未完成项不折成综合分。
- 摄像头、自适应抽帧、第二引擎与完整成本面板按 M3 规划。M4 用 15–20 个端到端用例重建基线。详见[下一阶段设计](../02-design/backend/m2-plan-astra.md)。
