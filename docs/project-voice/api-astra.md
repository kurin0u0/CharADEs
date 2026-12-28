# 真实项目入口

Apple Silicon Mac 使用现有本地 SenseVoice 环境，通过独立的 Project.command 启动。默认目标为本项目，也可用 `--repo` 指定可信本地仓库，`--no-open` 仅打印地址。目录只能在启动时指定。

[HTTP 契约](../03-specs/api/project-voice-api-astra.md) · [状态与并发约束](lld-astra.md) · [验收标准](ac-astra.md)

启动方式和仓库约束见[项目入口](../../tools/charades-lab/README.md)。ProjectServer 沿用 /state、/action 和 /speech，独立提供 project.html、project.css、project.js 与共享的 style.css、recorder.js、mic.js。没有切换仓库、输入命令、上传任意文件或推送远端的接口。
