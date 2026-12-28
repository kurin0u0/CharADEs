# 测试设计

1. J1 在临时 Git 仓库中验证单应用及拆分目录。改变入口、依赖、锁、链接，检查拒绝路径。旧模式回归通过。
2. J2 注入模型回执，检查确认前磁盘原文、无 API 执行、可取消与不可提交。伪造 revision、重复点击、外部修改必须失败。确认候选不再请求模型。
3. J3、J4 在真实 Vite、Node 和 Chrome 中检查表单、HTTP、HMR、API 切换及源码隔离。注入语法错误、初始化错误和失联，核对 task 状态与回收。对照 git diff 和最终提交。
4. J5 在工具仓库外克隆可追溯的现有开源项目，逐轮记录实际请求、修改与验收。单列合成语音、真人试用、模型耗时、失败和限制。不上传音频、屏幕或来自项目运行时的数据。

审阅后补充验证首轮拒绝、后续拒绝后恢复、选中两端但只改一端、阻止后端导入客户端、旧 worker 回收不明时冻结，以及写入失败后的恢复。

## #23 · 在已有项目中同时改 React 与后端

J1–J4 由 test_project_stack、test_joint_edit、vite/*.test.mjs 和 vite_flow_check.cjs --joint 等覆盖。回归单应用与拆分工作区、入口与直接依赖、旧 revision、拒绝与恢复、编译错误、worker 异常、切换中停止、服务回执丢失、在途请求和提交回收。Chrome 以测试替身提供 ASR 和编辑回执，实际运行 Git、Vite 和 HTTP。

### J5 · 真实项目验证

直接克隆 MIT 项目 [saxeum/nodefun](https://github.com/saxeum/nodefun/tree/8d32efc1241084813e799a3f39701f63e2666da8)，从原 master 的 8d32efc 开始。两份 npm workspace 未做源码适配，npm ci 禁用安装脚本。原有 React + TypeScript、Hono RPC、Zod、内存 CRUD。核对 server/node_modules/zod 4.6.7 与根 4.6.6 的不同版本。原 API 接受同名和大小写不同的名称，均返回 201。

用 macOS 合成中文音频作 Chrome 麦克风输入，经过本机 SenseVoice 和已登录的 Codex CLI。只选择 client/src/App.tsx 与 server/src/index.ts。逐轮核对 Spec、增量 Diff 与 API 原文，再分别确认运行，未使用真人麦克风或屏幕传输。

| 口述目标 | Spec 模型 / 含界面等待 | 模型编辑 / 本机联调 | Spec 输入 / 输出 tokens | 编辑输入 / 输出 tokens |
| --- | --- | --- | --- | --- |
| 重名不保存，显示中文提示 | 5.973 / 6.902 s | 13.427 / 1.288 s | 8783 / 68 | 10510 / 428 |
| 忽略英文大小写，橙色提示 | 6.247 / 7.288 s | 8.886 / 1.187 s | 9549 / 87 | 10660 / 231 |
| 仅前端按冲突状态码判断颜色 | 5.900 / 6.990 s | 15.316 / 1.265 s | 9748 / 89 | 10723 / 540 |

第一轮同名 POST 返回 409，中文提示可见，GET 数量仍为 2。正常 POST 返回 201，数量变成 3。第二轮两端一起更新，worker 重置为 2 条，原页面保持不变。大写名称返回 409，提示为 rgb(255, 165, 0)。发现颜色依赖中文文案，第三轮仅改 React，以 status 判定。转写有同音字，核对 Spec 意图正确后批准。再次验证通过。两次 App.tsx 的 js-update，无 full-reload。共 18 次 GET 和 4 次 POST，无写请求重放。

三轮共 59973 / 1443 tokens。三次 Spec 都超过 AC-2.1 的 5 秒。另在副本核对前后端类型，并检查 11 次 Hono 请求，含 PATCH 自身与冲突、无局部写入、合法新增和 DELETE 204。确认实际 Git Diff 与控制台一致后一次本地提交 30608c8，父提交 8d32efc，源 master 保持干净，端口和依赖链接回收。Git bundle 重建后 npm run typecheck 和上述 API 检查通过。未推送上游、部署或使用持久数据。
