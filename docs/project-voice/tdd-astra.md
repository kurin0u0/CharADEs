# 测试设计

1. 在临时 Git 仓库为 P2–P5 先写失败用例。使用可控模型替身和屏障覆盖修订、迟到、权限、重复写入、越界文件、手工篡改和失败保留。校验只有选定的文件发生变化，检查提交父节点、分支、源 index 和未跟踪文件。
2. 对 P1、P2、P6 注入本机解码器与合成 MediaStream。浏览器回归拒权、取消、重读、追问、确认、预览、提交、失败和丢弃，不打开物理麦克风。保留两个旧入口的测试。
3. 明确授权的本地集成才使用真实模型。以公开的 CharADEs 源码为目标，用合成自然短句完整走一遍，另核验改动的实际行为。记录版本、耗时、回执和 commit，区分合成与真人。GitHub CI 和本地验证分开报告。

## #9 · 真实项目中的 Spec 和 Git 隔离

运行 `python3 -B -m unittest -q test_project test_project_model test_project_git test_project_flow`，覆盖状态迁移、CLI 边界、真实临时 Git 仓库、文件与引用篡改、丢弃及还原。旧入口 Chrome 回归通过。CI 在 repo-hygiene 中加入同组无订阅测试。

在 CharADEs 的本机独立 clone 中使用 Tingting 合成语音和真实 Codex。首版 8302 ms，补充“时间保留一位小数”后 9532 ms，编码 6522 ms，允许检查的 Diff 中模型猜成了 e.elapsed_ms，实际应为 e.ms。此例证明语法通过不能代替业务验收。丢弃用时 242 ms，源工作区干净。随后缩短 Spec 生成提示并要求未知 API 时返回空修改。
