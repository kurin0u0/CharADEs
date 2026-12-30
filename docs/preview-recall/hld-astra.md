# #73 画面、口述与项目隔离

| 组件 | 职责 | 不可越过的边界 |
| --- | --- | --- |
| 预览宿主 | 已限制到预览的 Element Capture，检查可见、来源、挂载与授权 | 不向预览索取 DOM、标题、答案或访问整个屏幕 |
| 选帧器 | 逐帧识别局部出现、稳定和消失，起声锁定候选 | 不访问文件、模型或网络 |
| 语音入口 | 用本机 ASR 定稿识别指认语，单独取消这一轮 | 暂定字幕与画面不能触发指令 |
| 只读回答 | 本机视觉模型只抄提示，宿主提供区域和版本。歧义走固定追问 | 不给模型会话历史、源码或卡片。答案只作不可信文本展示 |
| 评测器 | 隔离生成与评分，复用生产选择器和读字路径 | 不读用户页面，不存媒体，不接 Harness |

沿用 [Realtime](../03-specs/api/realtime-preview-api-astra.md) 的本机进程与单轮取消。只读回看使用独立授权，不混用连续口述、语音审批、当前单帧对话或手动圈选。全图变化会漏掉小字，决策依据见 [ADR 0024](../adr/0024-preview-recall-astra.md)。

## #80 调用链

[预览挂载](../../tools/charades-lab/project.js)核对首次加载的版本。[限制取帧](../../tools/charades-lab/dialogue_frame.js)只在专用授权后启动。[对话](../../tools/charades-lab/realtime.js)在起声绑定证据、完整答复后核对最新状态。[服务](../../tools/charades-lab/realtime.py)独立校验、解码和取消。回看结果不经过可执行的口令分发。现有手动控制与普通口述另行授权。

## #82 本机试用

Finder 或 Terminal → 固定脚本 → 本用户的启动锁 → SenseVoice、Qwen3-VL 和隔离的 Vite 样例 → 就绪检查 → Google Chrome。重复启动仅向本机实例提出重开请求。实例选址和打开地址都在持锁进程内完成。

样例由固定的 HTML、JSX 和样式组成，Vite 用现有受限 runner。宿主复用挂载校验、Element Capture、回看服务与授权结束路径。模型不读样例源码或标准答案。无工作仓库、外部项目配置、Git 操作、编码会话或审批入口。

## #84 隔离方式

[入口](../../tools/charades-lab/Recall.command)调用[专用控制器](../../tools/charades-lab/recall_trial.py)。控制器提供回看所需的固定版本快照和专用 HTTP 白名单，不创建 ProjectLab。临时目录中将[样例](../../tools/charades-lab/recall_sample/index.html)和 Vite 缓存分开放置。只有本机模型、控制器和这个固定预览参与试用。共享与收音仍需本人在 Chrome 授权。
