# 全栈预览增量协议

沿用 [React 预览](react-preview-api-astra.md)。仅 --stack 时 GET /state 增加 stack 布尔值 true。vite 仍表示应用相对路径。控制台在首次批准前明确说明运行本机第三方包、配置和后端代码。旧入口不增加执行权限，旧 revision 不可写。模型不接收 API 响应、预览地址、后端和配置文件。不会从界面接收任意命令、后端地址或配置路径。

- 项目 ESM 入口为 vite.config.mjs。允许 resolve.alias 字符串映射到应用 src、define 公开标量常量、optimizeDeps.include 中明列的本地 npm 直接依赖。插件和其他配置不在可接受范围。服务接口为 api/index.mjs 的 default Web handler，调用时路径保留 /api，去掉随机前缀。
- 只有在预览 origin 与随机前缀下才提供 api/ 路径。GET 不带正文，POST 必须有精确同源 Origin 和 JSON 正文。拒绝错误 Host、异源、其他方法、越界路径和控制台专用头。前端用 credentials: omit。仅传递方法、路径、查询和必要的 JSON 内容，禁止透传 Cookie、授权头和引用来源。
- 请求和响应正文各不超过 64 KiB，响应仅允许 JSON 和正常业务状态，禁止透传重定向、Set-Cookie 或 CORS。拒绝时不泄露 API 代码、异常或宿主信息。处理超时或 worker 丢失进入服务失效流程，不自动重试。

配置只执行一次。resolve.alias 的键以 @ 或 ~ 开头，值为指向 src 或其子目录的绝对路径。define 的键为双下划线包围的大写标识符，值为布尔值、有限数字或 JSON 编码的标量。optimizeDeps.include 最多 32 个互异的第三方直接依赖包名。规范化配置不超过 16 KiB。不支持任意项目插件和服务端口。

后端入口可导出函数或带 fetch 方法的对象。只使用标准 Web Request、Response。POST 要求 Content-Length，不支持压缩或分块上传。响应只返回带有效 JSON 的 2xx 或 4xx。非法请求返回 403，worker 忙时返回 503，处理异常或无效响应返回 502。worker 启动限时 4 秒，派发后每次调用限时 2.5 秒，最多 32 次同时调用。超时或退出会停掉整次预览。预览的 Git 提交不持久化业务状态。
