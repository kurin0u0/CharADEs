# 真人麦克风验收 SOP

适用于受支持的 React/Vite + Hono 项目。一次任务只选一个结局。已确认提交的旧任务留作证据。若要验证停止、丢弃或语音提交，分别使用新的可信副本。

## 准备

1. 固定 CharADEs 的干净提交和测试项目基线。按[实验工具说明](../../tools/charades-lab/README.md)准备 Node、工具依赖、Zipformer、SenseVoice、Qwen3-VL 和已有 Codex 订阅。试验中不切换工具版本，遇到补丁另起一轮。
2. 使用不含秘密、无外部副作用、依赖已核对的本地测试副本。以 `SOURCE` 指向它的绝对路径。记录源分支和 HEAD，`git --no-optional-locks -C "$SOURCE" status --porcelain` 应为空。运行依赖可访问本机资源。审批编码会把选定源码和 Spec 发给订阅服务，先确认允许共享。
3. 在仓库根目录运行以下命令。只用本机对话，不配置付费 API。

```sh
cd tools/charades-lab
./Project.command --repo "${SOURCE:?请设置可信副本目录}" --discover-stack --realtime local --stream-notes --hands-free
```

## 由体验者完成

| 步骤 | 操作 | 看到什么再继续 |
| --- | --- | --- |
| 1 开麦 | 检查项目、工作区和前后端路由。保持空选区，勾「本次允许语音确认」，需要语音提示时勾「朗读回答」和「外放保护」，点「只开麦 · 允许语音确认」。在系统和浏览器允许正确的麦克风 | 看到「语音确认已开启」，说话时有输入电平和字幕。保护朗读中暂停收音，等恢复后再答 |
| 2 讲需求 | 以任务列表为例，口述新增任务的长度限制，先不说上限，回答追问后再改一次数值 | 核对文件、范围、最终数值和验收条件。旧值已订正，没有待答问题 |
| 3 编码 | 满意才单独说“确认编码”。等屏显挑战、恢复收音，再说同一动作和屏幕上的四位数字 | 「在独立分支里编码…」后显示「检查候选代码。」核对本轮 Diff 和完整 API |
| 4 运行 | 核对候选，愿意运行才用同样两句方式“确认运行” | 从「正在准备联调预览…」等到「看看改得对不对。」（`PREVIEW_ALIGN`）。在同一页找到带版本号和「运行中 · HMR」的交互区。准备中、执行记录及 Diff 均不能代替此步骤 |
| 5 操作 | 用刚好达到上限、超过上限、重复名称三类输入试用。核对输入、错误提示、列表和 API 是否符合当前 Spec | 前端拦截时可能没有请求。需要验证服务端时在可信环境另测 API。要改则继续口述，再核准新一轮编码与运行 |
| 6 提交 | 满意才用相同两句方式“确认提交”。记录本次语音消费是否成功和最终状态 | 看「已提交到任务分支」与提交标识。成功后预览和收音会结束，无需再等恢复收音 |

**所有批准都要看当前动作。** 挑战限 30 秒，下一句动作和数字要在 8 秒内说完。外放提示期间先等「下一句复述完整口令」，数字按位念，不转述给协作者。若关麦、切换会话或授权到期，先核对阶段再按需重新授权。若结果未知，先完成下面的只读检查。

## 只读核验与失败处理

工具运行中不要用其他 Git 客户端刷新任务索引。以下命令禁用可选锁，避免状态检查改写 index。按页面「位置」将 `TASK` 指向本次工作树的绝对路径，`BASE` 取开始前的源 HEAD。预期源分支及 HEAD 与开始时相同，任务在不同分支。提交计数为 1，任务提交的唯一父提交是 `BASE`，路径和实际 Diff 与批准一致，两个 status 均无输出。不要把包含本地标识的输出放入 PR。

```sh
git --no-optional-locks -C "${SOURCE:?请设置源副本目录}" branch --show-current
git --no-optional-locks -C "$SOURCE" rev-parse HEAD
git --no-optional-locks -C "$SOURCE" status --porcelain
git --no-optional-locks -C "${TASK:?请设置任务目录}" branch --show-current
git --no-optional-locks -C "$TASK" rev-list --count "${BASE:?请设置原始提交}..HEAD"
git --no-optional-locks -C "$TASK" show -s --format='%H %P' HEAD
git --no-optional-locks -C "$TASK" diff --no-ext-diff --no-textconv --stat "$BASE" HEAD
git --no-optional-locks -C "$TASK" diff --no-ext-diff --no-textconv "$BASE" HEAD
git --no-optional-locks -C "$TASK" status --porcelain
```

- 若有观察者，只核对当轮 `POST /realtime/confirm` 的动作与返回阶段。语音提交须匹配 `commit` 动作、`COMMITTED` 终态和非空提交标识，并核实 Git。单有屏幕数字、`confirmed` 事件或 HTTP 200 都不够。看不到确认途径记未知，用按钮完成记按钮。无需导出请求。
- 卡住、断线或 HTTP 结果未知，先核对服务端阶段和 Git。提交已存在就停止操作。结果冲突时保留现场，禁止重复提交、强制清理或覆盖源分支。
- 编码跑偏可点「停止后台任务」。停止保留工作区。回到上一成功预览用受支持的回退动作，整项丢弃须另行确认且只在允许时使用。外部改动或状态不确定时保留工作树。
- 测试版本异常时先停止新增任务，核对并保留已有成果。另用干净目录检出上个验证过的工具版本，重新准备锁定依赖，用新测试副本冒烟。不要用旧版本接管活跃会话。这是本地恢复步骤，正式版本回滚尚未演练。

## 单次记录模板

只记录工具 SHA、输入类别、运行模式、三次审批各自的途径与结果、预览版本、按方法汇总的路由状态、终态、提交数量、父提交是否匹配、源树是否干净、异常和复测单号。每项可填通过、失败、未测或未知。禁止提交原始会话数据。示例见[首轮验收单](m1-acceptance-astra.md)。
