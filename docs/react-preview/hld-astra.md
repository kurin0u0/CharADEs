# 从任务分支到交互页面

Project.command 的显式启动参数决定可信项目范围。主控制台负责麦克风、转写、Spec、审批和 Git，预览在另一个 loopback origin 中执行。动态页只收到前端资源和 HMR 消息，没有控制台凭证或写操作通道。控制台只使用本地服务返回的预览地址。

ProjectLab 负责授权状态和单个任务的生命周期。模型生成限定范围的替换，应用前做无输出的编译检查。Project 和 Task 仍独占 Git 写入。Vite 的 root 是已批准 worktree 中的应用目录。只在校验成功后通知 Vite 更新。相同组件签名可保留 state，入口或 Hook 结构改变时可能重新挂载或刷新。用户在页面上验证结果并决定是否提交。

由 Astra 维护 tools/charades-lab 的入口、控制台、运行器与测试，另提供可直接试用的 React 项目。Antigravity 独立审阅。重大问题按 Owner 指示追加 Claude。CI 与本机 Chrome、订阅测试分别报告。
