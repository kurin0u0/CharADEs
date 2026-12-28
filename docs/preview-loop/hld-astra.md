# 架构与交付

浏览器选定文件 → 核对本机转写 → 生成版本化 Spec → 用户批准 → 只读模型返回分文件替换 → 本机校验并应用到独立 worktree → 从同一份结果生成静态预览与累计 Diff → 新反馈返回生成步骤，或一次提交。

Astra 负责 tools/charades-lab/ 下的 ProjectLab、模型、Git、独立预览和页面，Antigravity 中的 Gemini 独立审阅，GitHub connector 另行审阅与通知。按 Owner 要求重大问题加 Claude。契约合并后依次提交核心和测试、入口与浏览器验收、真实口述产生的项目改动。

沿用原有本机端口、Token、单标签页及独占任务。Git 操作与模型调用解耦，浏览器只接收经过筛选的预览和真实 Diff，没有 worktree 文件服务器。旧样例不增加权限。
