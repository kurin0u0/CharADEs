# 使用入口

在 tools/charades-lab 中，已安装依赖且可信的单应用使用 `./Project.command --repo /path/to/repo --stack . --edit-api api/index.mjs`，拆分项目使用 `./Project.command --repo /path/to/repo --stack client --edit-api server/src/index.ts`。路径相对 Git 仓库根。后端导出接收 Web Request 的默认函数或带 fetch 的对象。见[增量协议](../03-specs/api/joint-edit-api-astra.md)。

选择两端文件、口述、批准 Spec。每轮都核对候选，批准运行前检查本机执行风险，联调后选择继续修改、提交或丢弃。仅对可信的无外部副作用代码使用此模式。批准的后端与依赖可以访问本机文件和网络。
