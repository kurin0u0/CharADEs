# 测试设计 · 从用户看到的结果反查 Git

先在契约合入后的代码基线上运行新增断言，记录失败原因，之后才改业务逻辑。复用 [Chrome 语音回归](../../tools/charades-lab/hands_free_check.cjs) 和 [Vite 回归](../../tools/charades-lab/vite_flow_check.cjs)。测试替身只能用于自动化组。

| AC | 构造条件 | 独立断言 |
| --- | --- | --- |
| F1 | 桌面及窄屏，首版与改版，准备中仍有旧 URL，失联和重新载入 | 入口与版本一致。键盘激活后目标可见、不遮挡。焦点和现有 iframe 在非主动定位时保持，HMR 延续 |
| F2 | 按钮成功、语音成功、刷新成功页，实际分支核对 | 页面短 SHA 与 Git 完整 SHA 一致、关闭收音、Diff 可达。没有新写请求或重复播报 |
| F3 | Git 成功后丢响应、挂起 POST、挂起或拒绝 GET、读取旧预览、再点只读核对 | 网络等待有界，先未知再核实。计数两类写请求合计一次。未核实时不允许再次提交 |
| F4 | 迟到旧读、同一版本冲突、任务已换、缺失 SHA、200 携带 FAILED | 无旧版成功提示，无误报，无凭据播报，任务变更后无旧 SHA |
| F5 | 干净版本、真人麦克风和可信副本，三次双句批准；另用按钮对照 | 对照[部署和验收步骤](../05-delivery/completion-feedback-astra.md)核对服务端与 Git，缺任何一步保留未完成 |

在仓库根执行 `python3 -B tools/docs/check_docs.py` 和 `git diff --check`。按[工具 README](../../tools/charades-lab/README.md)准备锁定依赖后，在 `tools/charades-lab` 运行以下回归。完整自动化范围见 [CI](../../.github/workflows/ci.yml)。

```sh
export NODE_PATH="$PWD/vite/node_modules"
node hands_free_check.cjs --discover
node hands_free_check.cjs
node vite_flow_check.cjs --joint
python3 -B -m unittest -q test_hands_free test_project_git test_project_http
```

## 实现单 #51 的本机结果

- Red。在契约基线 `00b26c8` 上，两个新增 Chrome 用例分别因缺少常驻状态栏和核对控件失败。
- Green。上面三条 Node 命令通过。`hands_free_check.cjs` 两种模式验证桌面与 390 px 窄屏、主动导航、焦点、复用 iframe、模拟语音批准、单次 Git 提交和刷新。发现模式在实际提交后丢掉响应，再阻断第一次 GET。手动恢复只有一次 GET，音轨已关闭。
- `vite_flow_check.cjs --joint` 验证按钮提交和新任务清空。额外的隔离页面模拟旧版本、无 SHA、跨分支、同版本冲突、HTTP 200 业务失败、POST 与 GET 挂起以及迟到的旧轮询。七次独立点击只出现七次写请求。
- `vite_flow_check.cjs` 的默认与 `--stack` 路径、`project_check.cjs`、`iteration_check.cjs` 通过。Git、Chrome 与预览使用真实进程。自动化中的音频、识别及模型替身不计入 F5。
