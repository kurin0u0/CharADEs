# HLD · 已有全栈项目如何从口述走到提交

范围为 [M1](spec-astra.md) 的 `--discover-stack --realtime local --stream-notes --hands-free` 路径。下图按当前实现划分职责，和[五层目标架构](../01-requirements/project-spec-opus.md#6-架构与数据流)对照。

```mermaid
flowchart TD
    U["浏览器 · 麦克风、卡片、Diff、交互预览"]
    F["本机快路径 · VAD、字幕、整句识别、澄清"]
    P["已提交基线 · 启动声明与静态路由"]
    C["ProjectLab · 选区、Spec、revision、可用动作"]
    V["Room · 本次授权与两轮确认"]
    W["Task · 独立 worktree"]
    M["订阅 Codex CLI · 只读生成结构化 edits"]
    K["候选 Diff 和完整 API"]
    R["内置 Vite + API worker · 带版本的观测"]
    G["本地任务分支 · 一条提交"]
    U --> F --> C
    P --> C
    F --> V
    V -->|一次有效消费| C
    C -->|批准编码| W --> M --> K
    K --> U
    C -->|另行批准运行| R --> U
    U -->|新一轮反馈| F
    C -->|批准提交且树一致| G
    C -->|状态快照| U
```

| 层 | 现有实现与信任边界 |
| --- | --- |
| Client UI | [project.js](../../tools/charades-lab/project.js) 展示候选、当前动作和预览。[realtime.js](../../tools/charades-lab/realtime.js) 管理前台会话和音轨。页面操作者决定是否放行，各步互不代签 |
| Fast Path | [流式字幕](../../tools/charades-lab/streaming_asr.py)可修订，完整语句才参与澄清或控制。本机模型输出没有写权限。纯语音不共享屏幕，授权取帧见[独立路径](../realtime-preview/hld-astra.md) |
| ADE Core | [ProjectLab](../../tools/charades-lab/project.py) 持有状态，后台 worker 处理耗时操作，前台取快照。当前有有限事件和里程碑，完整异步事件总线留给 M2 |
| Harness Adapter | [project_model.py](../../tools/charades-lab/project_model.py) 约束输出与选区，[spoken.py](../../tools/charades-lab/spoken.py) 连接订阅。只把已批准范围交给编码流程。宿主校验候选并控制实际写入 |
| Guardrails | [project_git.py](../../tools/charades-lab/project_git.py) 核对源基线、独立分支与文件清单，[Vite 管理](../../tools/charades-lab/project_vite.py)控制发布。[观测](../../tools/charades-lab/route_observer.py)只说明当前预览收到哪些响应 |

**隔离边界。** worktree 隔离版本，运行项目依赖仍可能访问本机文件和网络。只接入无秘密和外部副作用的可信副本。预览用工具内置运行时，静态发现的开发脚本仅作证据。提交后不会替用户把分支并入源分支。详见 [LLD](lld-astra.md) 和 [API 边界](api-astra.md)。
