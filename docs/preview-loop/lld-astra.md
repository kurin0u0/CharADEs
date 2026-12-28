# 范围、版本和写入

1. Project 枚举沿用[原文件约束](../project-voice/lld-astra.md#文件与授权边界)，新增 .html、.css。每份 1–65536 字节，最多 4 份，不重复，至多一个 HTML。Spec.scope 为本机按选择顺序拼接的路径文本，单文件仍为原路径，多文件以换行分隔。模型不可改范围。
2. 首次 draft 只发送文件名、转写和已有卡片。反馈 draft 另带当前成功预览轮次、入口、已批准 Spec 和累计 Diff，必须先明确提示并点击。approve 才发送本轮 Spec 与所选文件的全部当前文本。沿用原模型、取消、超时和严格解析约束。多文件编码使用数组，每项指向一个已选文件，含 1–8 个唯一、不重叠的 old/new 精确替换。允许只改子集。拒绝重复路径、无变化、累计变化归零或越界。
3. Task.start 校验 Git 基线与全部目标后建一次 worktree。Task.current 返回经复核的当前文本。对全部候选先在内存验证，Python 和 JS 用原语法检查，HTML/CSS 仅校验文本边界与预览构造，不能宣称通过语义检查。Task.apply 逐文件原子替换，复核清单、index、字节、Git 路径及累计 Diff。失败时仅在仍能证明归属时恢复上轮结果，否则保留现场、禁止提交和自动清理。文件系统无跨文件原子性，操作期间不允许外部并发写入。
4. 只从通过检查的同版内容构造预览。HTML 过滤为允许的结构和属性，样式仅来自本轮选择和页面自身。隔离的 iframe 不授予任何 sandbox 权限，预览自身 CSP 默认拒绝，仅允许本地内联样式。移除可导航、执行、嵌套或提交的内容和外部资源地址。不向页面开放任意路径，不读取未选文件。提示预览与完整运行环境的差异。
5. ProjectLab 保存上次成功的 Spec、预览、累计 Diff 和轮次，与待批草稿分开。所有变更复核 revision，慢操作期间拒绝并发。写入最后阶段和停止串行化。新版本只在整组验证后发布。每轮操作与用量沿用同一时间线。失败、停止或重说不重放上一次请求。返回预览和提交需重验现场。
6. 提交前复核原 HEAD、任务归属、全部文件、index、预览 Diff 和暂存树。沿用 commit-tree 和 ref 事务，仅更新任务分支一次。丢弃先核验全部归属再恢复基线和删除本任务。退出未确认、提交结果未知、发现外部修改或清理失败均保留现场。无数据库或迁移。

精确阶段与恢复规则见 [API](../03-specs/api/preview-loop-api-astra.md)。

## 预览策略

每个 ProjectLab 生成至少 128 位随机样式 nonce，独立于 X-Lab-Token。只在项目入口的父响应允许 frame-src 'self' 和 style-src 'self' 'nonce-…'，不放宽脚本、联网及其他入口。iframe 使用 srcdoc、空 sandbox 和禁设备权限。不提供独立预览路由。子文档头部先写 CSP，限制为 default-src 'none'、style-src 'nonce-…'、base-uri 'none'、form-action 'none'，不含 self、外部域名或 unsafe-inline。

重建允许的结构与属性。移除源文档中的 nonce、内联 style 属性、链接目标、外部资源和事件处理器。提取允许的 style 文本与选中 CSS，转义每个小于号，避免提前闭合 style。只用服务端生成的带 nonce 的 style 块。禁止 @import 加载和 url() 外联，依赖子文档 CSP 对实际浏览器请求的拦截，包括 CSS 转义变体，不把正则替换当成安全边界。Chrome 测试必须同时确认计算样式生效、闭合标签无法注入、外部样式与资源零请求。

## 模型回执

project_model.draft 仅在有成功预览且核对反馈后，附加 feedback 对象，含 iteration、entry（无 HTML 时为空）、spec 和 diff。previous 是待修订的卡片，可能与最后已应用的 spec 不同。禁止以语音中的单纯确认代替点击批准。

project_model.edit 在选中多个文件时要求 source 的键集合与 scope 完全一致，返回 changes 数组，每项含 file 和 edits 数组。对所有字符串做字节边界检查。先校验整个回执，逐文件以本轮输入为基准定位，禁止在前一项修改的结果上继续定位。只将有变化的文件交给 Task。单文件沿用原 edits 回执。

## 预览与 Git 校验

project_preview.render_preview 从已选 HTML 的本地 stylesheet 链接按文档顺序取已选样式表，每个匹配文件只用一次。以 / 开头的路径优先相对仓库根，找不到时尝试入口目录。未引用的已选 CSS 也会按选择顺序附加到预览，方便试样式，因此效果可能与实际应用不同。原页面的 style 块保留，外部资源、脚本和链接跳转禁用。没有 HTML 返回空预览。

Project 显式开启 web 选项才枚举 HTML 和 CSS。单文件调用仍可传字符串，多文件使用列表。Task.current 复核变更前现场，失败关闭恢复和清理资格。每轮按选中文件与原始字节差异核对 Git 的 --numstat -z 输出，允许单文件退回基线并保留其他变更。使用 --text 展示所有选中 UTF-8 文件，包括属性标记为不展示文本差异的文件。
