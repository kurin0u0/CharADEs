# 项目发现接口

沿用[语音审批协议](hands-free-api-astra.md)。发现仅在 CLI 启动时进行。入口无效则在监听前退出，无 HTTP 选仓、任意路径、启动命令或更新路由表入口。

在启用模式的 GET /state 中增加只读 discovery。保留 vite、api_entry、base、iteration 和 selected。

| 字段 | 约束 |
| --- | --- |
| startup | 有界的本机开发工具与依据说明，只含规范化标识、路径和固定文案，不回显命令或环境变量 |
| routes | 最多 64 项。每项含 method、path、callers。方法限 GET、POST、PATCH、DELETE。path 是 /api/ 下的模板。callers 为 file 与 page 组成的列表，来源不明可以为空 |
| observed | 当前预览可用时返回已观测项数组，每项为 route 索引及 status 整数。不返回 URL、参数值、请求头、请求体或响应内容。未知、关闭、无命中时为空数组 |

路由证据只读，不改变 revision、审批资格、轮次或挑战有效期。原有 locate 接口不接受客户端提供的发现结果。页面以纯文本呈现。审批仅使用已有按钮或用户授权的双句语音，模型不能发出审批。
