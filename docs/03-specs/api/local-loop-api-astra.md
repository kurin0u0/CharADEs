# 本地实验 HTTP API

本契约仅供 [local-loop](../../local-loop/spec-astra.md)。服务只绑定 `127.0.0.1` 随机端口。页面使用相同 origin，响应禁止缓存。每次启动生成 token，写入根页面 `meta[name=lab-token]`。所有 GET（含 `/`、`/state`）与 POST 都校验 Host。写请求还检查 Origin、`X-Lab-Token` 与 `Content-Type: application/json`，请求体 1–512 字节。没有 CORS、外部模型或自选文件路径接口。

## GET /state

返回当前快照。执行中可轮询。所有字段均为本次实验的数据。

| 字段 | 类型 | 语义 |
| --- | --- | --- |
| phase、revision | string、integer | 见 [状态表](../../local-loop/lld-astra.md)，版本从 1 递增，防过期操作 |
| step、slow | integer、boolean | 2、5 或 10。slow 使 fixture 在工具运行后延迟最终回执 |
| base、branch、commit | string | 短 OID、任务分支、短提交号。尚未生成用空字符串 |
| diff、error | string | 经过约束的样例 Diff，固定错误说明。无内容用空字符串 |
| elapsed_ms | integer | 待批准为 0。批准后按单调时钟计时，首次进入预览、失败或已取消时冻结，不含用户查看 Diff 和后续操作耗时 |
| events | array | 按序返回 `{seq, type, ms, message}`。修改草稿、批准、重置时重新从 1 编号。ms 为相对批准的毫秒数，批准前为 0。message 为可展示的固定文本 |
| usage | object 或 null | 有回执时为 `{input_tokens, output_tokens}`。只表示 fixture 的模拟数值，无回执时用 null |

事件 `type` 取值为 `draft`、`approved`、`started`、`file_changed`、`testing`、`completed`、`stopping`、`cancelled`、`failed`、`committed`、`discarded`。界面用 `phase` 判断可操作状态。

## POST /action

每次提交 `action` 和快照中的整数 `revision`。只允许 `revise` 带额外字段，必传整数 `step`，可传布尔 `slow`，省略保留原值。类型严格匹配，禁止额外字段。成功返回 200 和新快照，批准与停止的最终状态需再读。

```json
{"action":"revise","revision":1,"step":10,"slow":true}
```

- `revise` 只改草稿，值变化才递增版本。`reset` 总是递增版本。其余动作不改变 `revision`，由状态表限制重复执行。`approve` 只接受待确认的当前版本。
- `stop` 终止进行中的任务并保留现场。`commit` 只提交验证过的预览。`discard` 仅清理本轮资源。`reset` 从已提交或已丢弃状态进入新一轮。
- 请求失败返回 `{"error":"可展示的说明"}`。400 表示长度或 JSON 错误，403 表示Host、Origin、token、写入目标或 Content-Type 错误，404 表示读取目标不存在，409 表示非法动作、字段或状态，500 表示本地操作异常。处理失败后重读快照，不自动重发。
- 已接受的后台任务失败会出现在快照 `FAILED` 和 `error` 字段里。保留现场不代表测试通过。
