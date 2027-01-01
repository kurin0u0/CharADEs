# HLD · 谁能决定本轮结果

沿用本机 [ProjectLab](../../tools/charades-lab/project.py) 的状态机。下图中的箭头表示因果顺序。浏览器轮询可能跳过中间状态。

```mermaid
flowchart TD
    A["用户批准 run 或确认 undo"] --> B["复核基线，准备候选 API"]
    B --> C{"项目锁内谁先取得操作权"}
    C -->|"Stop 先受理"| D["STOPPING，禁止本轮写入和发布"]
    D --> E{"能确认候选已清退且旧版可信吗"}
    E -->|"能"| F["CANCELLED，可由用户选择 resume 或 discard"]
    E -->|"不能"| G["FAILED，按现场证据限制操作"]
    C -->|"发布先进入临界区"| H["核对写入、切换及发布回执"]
    H -->|"全部通过"| I["PREVIEW_ALIGN，原 Stop 版本失效"]
    H -->|"结果不明"| G
    B -->|"准备失败"| G
```

| 模块 | 责任与交接 |
| --- | --- |
| 本机控制端 | 按钮或有效的本机停止口令携带原操作的 `revision`。模型输出、字幕和进度没有控制权。页面只按可信快照和 `actions` 展示结果 |
| Astra · Python 编排 | 在项目锁内裁决 Stop 和发布，保存取消意图。在进入发布前检查取消与服务状态，核对清退结果后决定终态 |
| [Vite 适配层](../../tools/charades-lab/project_vite.py) 与 [Node runner](../../tools/charades-lab/vite/runner.mjs) | 串行处理准备、撤销和发布。候选与旧版分开，只有发布能切换。切换期间请求可能收到 503，禁止重放业务请求 |
| [API worker](../../tools/charades-lab/vite/stack_api.mjs) 与 [进程管理](../../tools/charades-lab/provider.py) | 旧版与候选是同一 Vite 进程中的不同 worker。正常取消只清退候选。整组退出另核进程组，不能用旧 worker 仍存活推断候选未退出 |
| [Git 任务](../../tools/charades-lab/project_git.py) | 复核工作树与源基线，只让已批准且检查通过的内容进入发布。停止不提交、不删除 worktree。无法确认归属时禁止覆盖现场 |

浏览器丢回执与 Python 丢失 Node 回执的后果不同。前者先只读核对服务端，后者可能令服务端也无法确认实际版本。具体判据见[终态表](lld-astra.md)。

## 编码调用的归属

[#96](spec-astra.md#编码期间的-stop) 复用一条执行路径。进入 `EXECUTING` 后，本机验收入口只替换 provider 的启动配置和连接方式。下面是实施边界，当前版本尚未接入。

| 责任方 | 必须保留或补齐的行为 |
| --- | --- |
| [ProjectLab](../../tools/charades-lab/project.py) | 唯一裁决 `approve → EXECUTING`、Stop、交付和恢复。持有本轮取消标志与用量记录，先绑定任务，再允许启动。即使编辑校验抛错也能取回计量结果，每次执行仅完成一次 |
| [project_model.edit](../../tools/charades-lab/project_model.py) → [spoken.query](../../tools/charades-lab/spoken.py) | 从批准的范围构造输入，保留原结构化单轮、无工具、合法编辑及文件选择校验。CLI 在独立空目录读 stdin，不能写任务树。写入仍归 [Task.apply](../../tools/charades-lab/project_git.py) |
| [provider.run_cli](../../tools/charades-lab/provider.py) | 两种模式共用启动与取消互斥、进程组管理、输出读取和退出证明。订阅模式保留原登录检查和命令，准备进程也受取消约束，不能把它计为编码推理。验收入口跳过订阅登录，全程无账号依赖 |
| 本机验收入口 | 一次执行独占临时目录、受限转发器和离线模型进程。只转发本次 CLI 的 Responses 流，记录请求边界，独立确认上游推理结束。入口不能代替项目锁、成功校验或恢复检查 |

### 本机隔离

[#103](https://github.com/kurin0u0/CharADEs/issues/103) 提供[独立命令](../../tools/charades-lab/README.md#编码停止的隔离验收)。[合成项目](../../tools/charades-lab/codex_acceptance.py)在构造 `ProjectLab` 时显式绑定 `LocalTrial`。网页没有选择器。批准前仅使用合成输入和草拟卡片，编码用原 `edit`、`json_receipt` 和 `Task.apply`。丢失绑定、阶段错误或重复消费均拒绝。默认项目保留订阅检查和原命令。

[进程隔离](../../tools/charades-lab/codex_isolation.py)为三个角色各建私有目录。预检用同一 profile 验证进程和后代能读写本目录、不能读写邻目录的合成标记，并测试许可和禁止的本机端口及 Unix socket。CLI 仅访问一次性入口，模型仅监听指定 socket。转发器只能接收入站请求并连接该 socket，不转发 HTTP 凭证。每轮清退由 [LocalCall](../../tools/charades-lab/codex_local.py) 负责，模型和转发器分别退出，CLI 不必先退。

[转发器](../../tools/charades-lab/codex_relay.py)只接受一个带本轮随机能力值的请求。`llama-b13792` 拒绝同时带工具与输出 schema 的请求，CLI 在关闭 shell 后仍声明 `message_user`。因此只接受无工具或这一项声明，去除 `tools`、`tool_choice` 和 `parallel_tool_calls`。保留模型输入、指令和 schema，原样传递 SSE 响应字节。流的核对信息另走私有管道，不保留生成内容。上游重定向、非 SSE、超时和意外工具均中止。

显式选择验收入口后才允许启动。所有生成步骤均禁止使用默认订阅路径。CLI 使用空白 `HOME`、`CODEX_HOME`、`TMPDIR` 和最小环境，固定可执行文件、模型及唯一 custom provider（`wire_api=responses`、`requires_openai_auth=false`、`request_max_retries=0`、`stream_max_retries=0`）。用隔离配置或显式参数，验证实际生效，不能依赖被 `--ignore-user-config` 忽略的配置。禁止读取用户配置、凭证、历史、插件或项目指令，关闭联网搜索、MCP、子代理、更新、遥测及云端 fallback。保留只读 sandbox、`--json`、`--ephemeral` 和输出 schema。

CLI 仅能连本次私有 loopback 入口，入口仅能转发到专属 Unix socket 上的离线 `llama-server` 和固定 Qwen 权重。入口只接受本轮绑定的 `POST /v1/responses`，拒绝外来请求、凭证、重定向及重放，不记录正文，不改写响应或补造用量。身份须由受限通道或一次性本机能力验证，不能只认源地址。模型无 IP 出口。用 OS 级隔离限制 CLI、后代及转发器的网络和文件访问，不改系统防火墙，不以清空代理代替隔离。

批准前对推理环境只做静态检查。首轮和后续轮均经 `listen → recognize → draft` 准备待审卡片。隔离 harness 用合成输入和固定解码结果，不开麦克风。仅在 `SPEC_DRAFTING` 的 `project_model.draft` 请求 `SPEC_SCHEMA` 时，由本轮预置的 Spec fixture 在 `query` 边界返回无源码、无编辑结果的结构化需求字段，`tokens=null`。保留原 `_draft` 的反馈复核、作用域绑定、卡片校验和批准动作。该阶段单列为受控准备，不计入真实推理。

执行 worker 成功启动并核对任务后才可为本轮创建模型、转发器和 CLI，创建方从第一项资源起负责清退。`EXECUTING` 的 `EDIT_SCHEMA` 或 `CHANGES_SCHEMA` 只能走真实本机 provider。按调用身份、阶段与预期 schema 共同分流，禁止全局替换 `query`。卡片缺失、错轮、阶段或 schema 不符均立即拒绝，不进入默认订阅。配置、隔离、模型、流格式或资源条件不满足即中止，报告具体阻塞点。不能探测云端、复用共享服务或为编码改用 fixture。取舍见 [ADR 0029](../adr/0029-codex-stop-accounting-astra.md)。
