# 测试设计

- V1、V2、V5 在临时真实 Git 仓库测试多文件、坏替换、重复文件与越界、第二份写入失败、外部修改、重试、丢弃、最终单个提交和原分支不变。保留单文件回归。
- V3 用真实 Chrome 断言文字、计算样式和原生交互。混入脚本、远程样式、导航、内嵌框架、表单和未选路径，监视请求与父页面。只使用本机测试数据。
- V4 在模型替身和版本屏障下验证两轮口述、反馈上下文、批准前无写入、追问、停止与恢复、双击和提交回执丢失。HTTP 测试覆盖旧协议、版本、来源、Token 和正文限制。
- V6 合成中文语音经真实识别与模型在 CharADEs 自身修改至少两个文件。核对初版页面、二次反馈、第二版效果、最终父提交和累计变化。只保留测试结论和必要数字，不提交媒体或秘密。真人与 CI 分开记录。

复查补充：同一父响应验证 nonce 样式、拒绝外部 @import、url() 和提前闭合 style。注入 resume、commit、discard 失败或未知退出，逐一检查 FAILED、revision 增加、actions 为空且不允许再次恢复或丢弃。

## #13 · 在同一个 worktree 里改多份文件

在 tools/charades-lab 运行 `python3 -B -m unittest -q test_project_git test_project_model test_project_preview`。在新逻辑接入前，多文件模型用例因路径范围被拒。测试增加对 scope 与全部输入一致、反馈字段与已批准版本、第二份文件无效、跨轮只改样式以及任意路径的断言。Git 测试使用一次性仓库，模型回执使用替身。Chrome 验证使用真实渲染函数与临时页面，产品入口另验。

实际复现两类差异。恢复文件后 --name-status 可能仍包含该路径，改用 --numstat -z 对照与基线不同的文件。另一次测试在核对恢复版本时通过普通 git diff 刷新了 index，任务按预期冻结。测试读取和内部比较都关闭 diff.autoRefreshIndex，保留外部写入冻结断言。对 .gitattributes 中的 -diff 加混合回归，检查两份 UTF-8 文件均展示文本，最终提交与预览一致。

Antigravity 复查前补充 4 个文本元素回归。修复前，元素内部的标签状文本导致后续正文消失，Python 3.13.7 可复现 iframe、noscript，3.12.16 可复现 noscript。title、textarea 在两端的当前补丁版本已有特殊处理。将这四种丢弃内容按原始文本跳过后，两种环境的 10 项渲染测试全部通过，后续 style 和 h1 均保留。

## #14 · 看本地预览，继续口述

运行 `python3 -B -m unittest -q test_project_iterations test_project_http` 检查作用域、版本化写入、四类失败冻结及单次最终提交。Chrome 使用 `NODE_PATH="$deps/node_modules" node iteration_check.cjs`，模拟两次口述编码和一次撤销反馈，核对页面文字、计算样式、折叠交互、网络、父提交和 Git 树。依赖安装见工具 README。旧入口保留 project_check、spoken_check 和 browser_check 三套脚本。

实测页面支持真实预览与累计 Diff。多选、早期取消、修订、回到上次预览、旧 revision、未知退出和异常冻结见 test_project_iterations.py。test_project_http.py 同时覆盖旧 file 请求、files 请求、两者互斥、父页 nonce、2048 字节边界。真实服务测试的第一轮页面和样式都变化，第二轮只改样式。CSS 中的外链、提前闭合标签、嵌套页面、表单、脚本和导航目标均未造成外部请求。原有三个浏览器回归脚本也通过。
