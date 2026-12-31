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
