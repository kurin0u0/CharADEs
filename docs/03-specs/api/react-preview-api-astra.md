# React 交互预览 HTTP 增量

沿用[预览与反馈协议](preview-loop-api-astra.md)的 Host、Origin、Token、revision、状态转换和冻结规则。GET /state 在动态模式提供 vite（应用相对目录）和 dev_url（本轮可用的临时地址，未就绪或已停止为空串）。preview 保持为空，静态模式不使用 dev_url。控制台不能把 dev_url 当作 Spec、日志或远程链接发送。所有 action、speech 正文限制不变。

- 首次 approve 后才启动 dev server，成功时进入 PREVIEW_ALIGN。新一轮批准前仍显示旧页面。批准后 iteration 增加，dev_url 不变。反馈的 entry 保持原协议，无所选 HTML 时为空串。模型不接受运行命令或预览地址。
- 服务失效后不能提交、恢复或派发下一轮。已确认可清理时可丢弃，无法证明归属或退出时 actions 为空。GET /state 不产生重派、写入或重启。提交与丢弃成功均不再提供预览地址。
- 动态子页面与 HMR 使用独立服务，不提供 /action、/state 或 /speech。浏览器无法指定任意文件路径来修改项目。
