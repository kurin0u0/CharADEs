# 口述功能 LLD

1. `SpokenLab` 复用 `Lab`。初始为空草稿。开始听写时锁内递增 revision，清空上次候选，取消、失败和迟到的结果不能恢复旧版。一次只解码一段音频，锁外推理，返回时复核版本与阶段。短句按完整匹配提取整数对，成功后形成新版本。
2. `approve` 只接受已有有效整数对的当前草稿。沿用 `EXECUTING → PREVIEW_ALIGN`、`STOPPING → CANCELLED` 和失败路径。一次批准至多启动一个 CLI 进程。网络断开只读状态，不自动重放写请求。
3. `codex exec` 采用 ephemeral、read-only、无网页搜索和子任务的受限配置。短提示与 JSON Schema 要求单行 Python return 语句。只接收一次完成的结构化结果。验证允许的代码形状及常量，拒绝额外语句。复查源文件与任务基线后写入，校验实际字节、Diff、达到上限、再次点击与重置的行为。提交前再验证。
4. 提交成功后由本机生成唯一输出目录，导出包含任务分支历史的 Git bundle。显示 commit 和输出位置。保存失败留下可恢复的仓库和可见提示。未确认退出时禁止回收。错误不透传日志、凭据和命令行。
5. 语音使用单声道 16 kHz 有符号 16 位 little-endian PCM，最长 8 秒。默认不请求设备，显式开始，手动或超时结束，取消、隐藏或关闭释放设备。无实时流上传。状态、错误及端点见 [HTTP 契约](../03-specs/api/spoken-feature-api-astra.md)。

## 编码模块

- `spoken.py` 中的 `parse_request` 只接受完整句，`SpokenLab.recognize` 注入本机解码器。listen、cancel 和完成识别都会递增 revision。新版本未准备好不能执行。
- `generate` 只给 CLI 传 HOME、PATH、LC_ALL。先验证登录类型，再以结构化输出调用一次模型。登录检查和推理分别有 5 秒和 60 秒超时。拒绝未知事件和工具调用。解析出的 return 必须符合已批准的 min 表达式，支持交换两个参数的位置。程序替换 counter.py 中 advance 的原实现并移除不用的 STEP 常量，reset 原样保留。模型不直接写仓库。
- 在独立进程验证 23 次连续点击和重置，预览后再核对字节和 Diff。提交到样例分支后将 HEAD 与分支一同导出到仓库外的 `~/Library/Application Support/CharADEs/commits/`。即使提交回执丢失或导出失败，也保留可能已前移的仓库并禁止再次提交或丢弃。

## 本地听写与页面

- `Spoken.command` 运行独立的 `speech_server.py`。启动校验本地模型，使用同一个 SenseVoice 实例。原入口不加载模型。仅显式运行 `setup_speech.py` 会下载安装，先校验归档的 SHA-256，再读取两个指定的普通文件并逐个校验。首次安装通过 pip --require-hashes 校验固定的 arm64 wheels，在独立 venv 中运行。
- `spoken.js` 先完成 listen，再申请麦克风。AudioWorklet 按 16 kHz 取单通道，将最多 128000 个样本转换成 PCM16LE。停止采集先释放 tracks 与 AudioContext，再发本次版本的音频。通过采集对象身份隔离迟到的权限与异步回调。切走页面会取消正在采集的语音，已发送的短句可能完成识别，但不会被批准。
- 执行期间每 350 ms 读一次状态。发起写请求使尚未完成的旧读失效。新卡片暂时禁用批准、提交和丢弃，减少双击误触。通过服务端校验后，浏览器根据相同整数演示行为，展示实际 Git Diff。真人需自行核对识别内容、数值和变更。
