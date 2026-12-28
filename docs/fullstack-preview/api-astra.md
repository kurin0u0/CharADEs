# 入口和兼容性

工具目录运行 `./Project.command --repo "/path/to/repo" --stack .`。仓库内子项目使用 `--stack apps/web`。使用事先检查并安装好的 npm 依赖。配置导出 Vite ESM 对象，后端默认导出接收一个 Web Request、返回 JSON Response 的函数。前端使用 `import.meta.env.BASE_URL + "api/items"`。详见[增量协议](../03-specs/api/fullstack-preview-api-astra.md)。

仅适用于已检查的本机项目。配置和后端在当前账户下运行，可读写文件与访问网络。使用开发数据。禁止接入真实凭据、持久化写入与外部服务。工具不执行 npm install 或项目 scripts。保留[客户端入口约束](../react-preview/api-astra.md)。

应用根目录需包含已跟踪的 package.json 和 package-lock.json v3。dependencies 与 devDependencies 支持正式版 x.y.z 及简单 ^x.y.z、~x.y.z。直接依赖需安装在该应用的 node_modules。前端仍使用工具固定的 React 和 Vite。以下为库存项目用到的 vite.config.mjs 写法。

```js
import { resolve } from 'node:path'

export default {
  resolve: { alias: { '@': resolve(import.meta.dirname, 'src') } },
  define: { __SHOP_NAME__: JSON.stringify('青屿咖啡') },
  optimizeDeps: { include: ['clsx'] },
}
```

在 api/index.mjs 默认导出 handler 或含 fetch 方法的对象。例如使用已经安装的 Hono。

```js
import { Hono } from 'hono'

const app = new Hono()
app.get('/api/items', c => c.json({ items: [] }))
export default app
```

组件用 `fetch(import.meta.env.BASE_URL + 'api/items', { credentials: 'omit' })`，检查 response.ok 后读取 JSON。表单用 onSubmit 并调用 event.preventDefault()。POST 指定 Content-Type 为 application/json，并用 JSON.stringify 序列化。后端验证请求内容并处理重复操作。热更新不会重置 worker 内存，停服会清空。
