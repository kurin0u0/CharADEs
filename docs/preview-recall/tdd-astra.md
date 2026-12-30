# #73 先冻结盲测输入

基线 `3dc5903`，合成版本 R1。先用非验收文本「请输入日期」和独立尺寸测试开发。评分用 Chrome Canvas 480 × 270、白底黑字「新增任务」、输入框与 16 px sans-serif 红字 `#bb0000`。固定 8 fps，t = 0 到 2875 ms，每 125 ms 一帧。指认时刻即取证截止点。句尾一律用 2875 ms。没有真实录音。

- 12 对取三个提示基线 y（70、151、231 px），两个持续时间（375、625 ms），两种起声延迟（消失后 250、1000 ms）的笛卡尔积。框在提示上方且尺寸随可用高度适配，x = 30。t = 625 ms 起显示，各对分别写「任务名称过长」「任务名称已存在」。问法统一「刚才那个」。首尾像素分别核对一致。
- 8 个反例在 2500 ms 问。空白表单、光标闪烁、移动色块、仅一帧红字均须说没看清。两条提示先长后重、先重后长、同一位置无缝替换、同一时刻不同位置均须追问。顺序例在 [500,1000)、[1375,1875) ms，中部。替换在 1000 ms 直接换到第二条，至 1500 ms。并发例上下区同时显示 500 ms，从 500 ms 开始。
- 选择器只接收单调时间与像素，测试按时间推进，在起声时读取。场景 ID、正确文字、位置和出现时间仅由生成与评分侧使用。逐段计采样命中、单选命中、文字命中、位置命中、最终成对正确。文字仅去首尾空白、外围引号和句末标点，不做近义评分。真实模型逐项独立空历史。超时记失败。
- 句尾与候选各至多一帧一次调用，用同一模型与问题。首尾逐像素比较作信息量对照，已知时刻的图只估读字上限。另报全图差阈值 12 与局部变化命中数、调用数、耗时、可得 Token。失败后重测须保留尝试与参数变更，不能宣称盲测。

## 生命周期回归

独立假时钟测 3 秒边界、静帧无下一次回调、越序、丢帧、尺寸突变、事件替换和释放。模拟媒体测授权失败、未 restrict、同 iframe 切版再回滚、异步开通和模型迟到、切后台、失联、撤权、打断、停止后重开。用合成指令和假模型验证画面或回答不能进入操作链。真实模型另跑，CI 不拉权重。

## #76 复跑

在 `tools/charades-lab` 按[工具说明](../../tools/charades-lab/README.md)准备 Chrome、Vite 依赖。以下前三步进入 CI。最后一步需要已校验的本机视觉模型与项目 Python 3.13 环境。测试不访问用户项目或设备。

```sh
export NODE_PATH="$PWD/vite/node_modules"
node --test recall.test.cjs
node recall_check.cjs
python3 -B -m unittest test_preview_recall
python3.13 -EBs recall_probe.py
```

[回放](../../tools/charades-lab/recall_check.cjs)按逻辑时钟合成帧。真实模型路径通过内存管道单独提供句尾、候选和已知时刻图给[评分器](../../tools/charades-lab/recall_probe.py)。评分器不向选择器回传标签，不把场景数据加入模型问题。首尾比较不额外调用模型。

## #80 试用

[单元测试、集成与本人步骤](trial-astra.md)。保留中间缺少空白基准帧的失败记录。

## #82 脚本生命周期

基线 `978b4ad` 缺少此入口。先验证原试用端口退出后不可访问，新增用例再实现。禁止使用 #48、#56 或真人设备做自动测试。

- **CI** 用模拟 Chrome 打开器、假模型和真实临时 loopback 服务检查 L1–L5。覆盖参数、启动失败、重复启动、失效通知、错误来源、旧令牌、非回看请求与退出。用可控时钟测 3599 和 3600 秒，确保轮询不会意外续期。用隔离 Chrome 验证样例交互、授权前无媒体和断线提示。
- **本机** 从其他目录使用含空格的路径和桌面入口，验证实际 Google Chrome 与两个按钮。实测完整空闲周期，检查旧监听和子进程清理，再以相同脚本启动。记录版本、时间差、清理与重开结果。若只测快进须明确标注。
- **本人** 按[试用手册](trial-astra.md)独立完成 D 层。不得把模型加载、合成音频或页面打开计为真人成功。

## #84 可执行检查

在 `tools/charades-lab` 按[安装说明](../../tools/charades-lab/README.md)准备对应依赖。

```sh
python3 -B -m unittest test_recall_trial
export NODE_PATH="$PWD/vite/node_modules"
node recall_trial_check.cjs
PYLOCAL="$HOME/Library/Application Support/CharADEs/sensevoice-20250909/venv/bin/python" node recall_trial_check.cjs --local-model
```

前两组进入 CI。[生命周期测试](../../tools/charades-lab/test_recall_trial.py)覆盖本机脚本、启动失败、旧令牌、允许的 HTTP 子集、重入、时限和退出。缺少 zsh 时跳过桌面快捷方式的 shell 检查。[隔离 Chrome](../../tools/charades-lab/recall_trial_check.cjs)阻断 JSX、伪造宿主挂载消息、再经按钮重载，核对可见控件、短提示、窗口宽度及断线提示。最后一组另在本机以合成语音和样例画面验证模型路径。
