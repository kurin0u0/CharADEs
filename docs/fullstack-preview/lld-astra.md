# 运行与一致性

- --stack DIR 与 --vite DIR 互斥。复用 configure 的应用路径、源码清单和大小限制。附加 package.json、package-lock.json、vite.config.mjs、api/index.mjs 均需已跟踪的普通文件。校验 npm 直接依赖与锁定版本，使用可信项目本地已安装的 node_modules。安装与检查由项目持有人预先完成，不从网页传入路径。版本一致不代表包内容鉴真。
- stack 任务独占私有父目录，repo 子目录才是 Git worktree。node_modules 链接位于同级，仅指向已核对的应用依赖。保留 Git inventory、HEAD、index、逐文件和累计 Diff 验证。仓库内不放链接和临时缓存。停服确认后仅解除自己创建并能验明归属的链接。丢弃仅移除已校验的任务并清理空父目录。异常时保留现场。
- 首次批准后在任务目录读取可信 ESM 配置。只接受指向 src 内的 alias、简单公开常量、明确的前端包入口。拒绝其他选项，包括 proxy、服务器地址、插件、外部文件目录或依赖扫描。固定客户端依赖保持原有约束。用户配置不能改 Vite 的根、端口和 CSP。后续轮次不重新执行配置，后端不加载模型改写的前端代码。检查和运行使用同一份规范化结果。
- 首轮启动时等待 API 模块加载成功，再对外报告可用。API worker 意外终止、初始化失败或请求超时会令会话失效。常规业务 4xx 或处理异常仅该次请求失败，界面需要用户核实。请求不能触发 Git 操作。服务丢失、退出未知、发布失败、反馈停止和迟到识别沿用 [React 预览处理](../react-preview/lld-astra.md)。
- 两次授权之间运行相同的前端与后端，只有用户批准的前端更新进入发布流程。提交前停止整个运行器，核对包含依赖清理在内的现场，Git 提交只含累计变化。禁止静默回退到模拟 API 或自动重新发起模型请求。

配置解析由 stack_config.mjs 子进程完成。stack_api.mjs 负责 HTTP 边界和请求编号，api_worker.mjs 负责调用项目入口。两处使用 Node 24 module hooks 限制常规模块解析范围，无法约束项目主动使用 Node 内置能力。worker 的输出不复用控制通道。全栈 iframe 允许 DOM 表单事件，用 CSP form-action 'none' 禁止原生表单导航，其他入口保持既有 sandbox 属性。
