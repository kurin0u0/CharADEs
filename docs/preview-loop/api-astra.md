# 入口兼容性

沿用 Project.command 的启动参数。新页面使用 [HTTP 增量契约](../03-specs/api/preview-loop-api-astra.md)，旧式单文件 select 和 file 字段保留。服务端控制选择、可用动作、版本和提交。没有执行命令、任意文件读取、上传截图或远程发布接口。

## #14 · 启用项目模式

ProjectHandler 仅对项目入口开放 2048 字节动作请求及新增 frame-src、样式 nonce。共享 Handler 默认保留 512 字节和原 CSP。新旧 select 写法都需要绑定当前 revision。涉及反馈的 draft、approve 和恢复在操作前验证原有任务，不允许浏览器上传任何预览内容。POST /speech 仍只负责本机识别。
