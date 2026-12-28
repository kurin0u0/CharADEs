# 测试设计

1. 无订阅测试用临时 Git 和模型回执，覆盖 R1、R4、R5。注入启动失败、构建失败、丢回执、停止、外部修改、服务异常和退出未知。断言旧卡片失效、坏版本不可提交、未知结果不再写入。
2. 本机 Chrome 和真实 Vite 验证 R2、R3、R5。勾选并切换筛选，记录页面标记与地址，二次修改 JSX 和 CSS。断言 HMR 消息、原交互状态、计算样式和新点击行为。检查请求、权限、项目配置未执行、端口关闭和仓库清单。回归旧入口。
3. R6 使用可公开的 React 项目，合成中文语音通过真实录音流程、SenseVoice 和 Codex。逐次查看卡片与页面再点击，比较父提交和最终累计 Diff。计时与用量缺口如实记录。真人麦克风、Owner 验收和 CI 单列，不保留录音或截屏。

补充 R2、R4。检查禁 CORS、拒绝错误 Host、Origin、无前缀、非授权 /@fs/ 和异源 WebSocket。模拟有反馈时服务丢失、迟到识别和发布回执丢失。分别断言原服务可恢复、只能丢弃或完全冻结。构建时验证候选路径命中模块图，拒绝未解析依赖。

## #17 · 在 worktree 里运行 React 清单

在 tools/charades-lab 按 README 安装固定工具链。运行 `python3 -B -m unittest -q test_project_git test_project_model test_vite_process` 与 `NODE_PATH="$PWD/vite/node_modules" node vite_check.cjs`。新 Git 测试在原版分别因不接受 JSX 与缺少 publish 参数失败，接入后检查失败回执回滚并冻结。

真实 Chrome 使用示例副本，项目自带的 Vite 和 PostCSS 配置一旦加载就会抛错。无输出预检分别拒绝语法错误、缺失模块和未从入口加载的修改文件。页面在预览 origin 上加载，拒绝未授权的 HTTP 与 WebSocket，忽略项目环境文件。勾选、筛选后原地更新组件和 CSS，仍保留同一页面与选中项，点击新版按钮能清空状态。关闭管道后端口拒绝连接，工作区无额外文件。此脚本无需模型订阅。

#17 复查。修复前在临时目录重现选择范围外的 CSS 被间接读取、额外文件写入仍获回执、退出未知时仍写回旧内容。新增对间接样式引用、服务端依赖入口、react-dom 的实际导入、候选与写入集合相等以及 ExitUnconfirmed 后保留现场的回归。

编译进程退出未知的回归在修复前仍可丢弃任务。修复后再次预检、提交和丢弃均被禁止。扩展样式、HTML 资源、模块调用及本地模块入口检查，重新验证真实 HMR。

## #18 · 可以在同一页试用并继续口述

工具目录执行 `python3 -B -m unittest -q test_vite_process test_vite_flow test_project_http` 和 `NODE_PATH="$PWD/vite/node_modules" node vite_flow_check.cjs`。临时 Git 与真实 Vite、HTTP、Chrome 下脚本化语音和模型回执。首次批准前无任务和端口，再次批准前无新写入。勾选并筛选后修改 JSX 和 CSS，观察同页标记、HMR、状态、窄屏、计算样式和新交互。核对累计 Diff、唯一提交、原仓库、缓存与端口。另用 iteration_check.cjs 和 project_check.cjs 回归静态入口。

覆盖无工具链、被动轮询、停止及恢复、无效候选、丢失服务时的旧按钮、迟到识别和推理、退出结果未知与外部修改。服务丢失时关闭操作，能证明现场一致且已退出时只允许丢弃。真实推理和真人试用分开记录。
