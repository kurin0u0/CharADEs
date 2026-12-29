# 测试设计

1. 临时 Git 仓库分别构造单包、双工作区、不同目录名和自定义入口。验证入口证据冲突、脚本含副作用、清单与已安装依赖不一致、逃逸及基线漂移。脚本放哨文件必须始终不存在。
2. 解析真实语法树。覆盖 JSX 路由、相对导入、Hono RPC、fetch、方法区别、参数模板、字符串和注释假命中。验证有界、无匹配和多解。
3. 真实 Vite 和 worker 发请求，验证路由索引、状态、无查询参数和请求内容、拒绝请求不计入、换版重置。运行通道丢失不能撤销已生效的修改或重试操作。
4. Chrome 从不提供 API 路径开始，用可控模型验证三次授权和本地 commit。再以可信已有项目做本机试用。按[验收标准](ac-astra.md)记录用户核对结果，CI 不开真人麦克风，也不请求真实订阅。

## 回归入口

在 tools/charades-lab 下先按 README 安装工具依赖。运行 `python3 -B -m unittest test_stack_start test_stack_discovery` 核对启动证据与拒绝分支。运行 `node --test vite/route*.test.mjs` 验证解析和匹配。运行 `NODE_PATH="$PWD/vite/node_modules" node hands_free_check.cjs --discover` 验证语音、两轮独立批准、请求状态更新、版本隔离和提交回执丢失。原手动入口用不带参数的版本回归。
