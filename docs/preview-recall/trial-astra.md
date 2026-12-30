# #80 只读回看试用与本机证据

2026-12-30 · [节点](spec-astra.md) · [合同与验收](ac-astra.md) · [HTTP](../03-specs/api/preview-recall-api-astra.md)

## 本人试用步骤

1. 按[工具说明](../../tools/charades-lab/README.md)在支持 Element Capture 的 Chrome 打开启用了 `--realtime local` 的页面，进入已经由本人批准运行、能稳定交互的 React / Vite 预览。有待保存的输入先保存好。真实项目可能显示私人内容或密钥，先移开这些内容，取得涉及人员同意。
2. 结束其他语音模式，取消勾选语音审批、记录与自动澄清。找到「刚才闪过什么？」。若显示「重载预览后再授权」，表示不能确认已显示当前版本。重载会重置当前页面的输入和组件状态。可以保留现场，稍后再试。
3. 点「开麦并共享预览 · 只读回看」。选择 **当前标签页**，单独授权麦克风。确认顶部显示「只读回看」、预览版号、倒计时和收音电平。等待一小会儿让页面稳定。保持预览可见，避免改变窗口尺寸。
4. 触发一行短暂红字，例如任务超长。消失后马上问「刚才那个」。页面以文字显示可能的内容、所在区域和版本。换一个重名提示再试。两次间隔几秒，别在提示出现前滚动页面。此入口每次只收一个短问，12 秒预算含收音前后缓冲。普通长句走原纯语音入口。
5. 再问一次空白画面。没有新提示就应说没看清。三秒内先后触发两种提示，应该请你单独再触发。无证据时不猜。做完点「结束回看并关麦」，检查浏览器已停止共享、文字已清除。需要起草或语音审批时另行开启原模式。

共享最多五分钟。浏览器只对已限制到预览的画面保留最近三秒的候选，起声时选定一次，选中的一张图可在本轮短问和本机处理期间保留。未看清、多条或被打断时不复用上句。除「结束对话」外，回看本身不会控制项目。无自动播报、写卡或跨轮引用。关闭、断线、换版、离开页面或丢失授权都需要重开。默认关闭，普通单帧看图和只开麦可继续使用。

## B 层 · 隔离

在 `tools/charades-lab` 下按工具说明安装已锁定的 Vite 依赖。除最后一步外均无需模型或真实设备。

```sh
export NODE_PATH="$PWD/vite/node_modules"
node --test dialogue_audio.test.cjs recall.test.cjs recall_frame.test.cjs
python3 -B -m unittest test_realtime_recall test_preview_recall test_realtime test_voice_session
node recall_flow_check.cjs
PYLOCAL="$HOME/Library/Application Support/CharADEs/sensevoice-20250909/venv/bin/python" node recall_flow_check.cjs --local-model
```

- [采样](../../tools/charades-lab/recall_frame.test.cjs)与 [VAD](../../tools/charades-lab/dialogue_audio.test.cjs)验证默认不采样、限制失败、停顿、撤销、误触发、静帧过期与迟到回调。旧单帧 Chrome 回归通过。
- [HTTP](../../tools/charades-lab/test_realtime_recall.py)验证本机独立授权、组合限制、取消、过期、同 URL 切版和回滚，模型阻塞时取消不等它完成。答复不进入历史与项目动作。
- [Chrome 联调](../../tools/charades-lab/recall_flow_check.cjs)使用独立临时 Git、Vite 和真实服务，麦克风与共享用合成流。核验无提示、单条、多条、插话覆盖旧答、撤权、同 iframe 热更新阻止旧回答、手动重载不自动授权。试验期间项目内容与版本不变。切版测试由隔离 fixture 另行触发。

## C 层 · 本机模型与 React 画面

- 自动脚本使用合成的 Tingting 普通话「刚才那个」、Canvas 短提示、本机 SenseVoice 与 Qwen3-VL。第 1 版中部的「任务名称过长」正确。末次有效语音到完整文字和版本核对约 1386 ms，包含 VAD 等待。仅一次复跑，未测真人首响、P95 或后台编码争用。
- 另做一次隔离手工对照。临时 React 表单依次渲染「任务名称过长」「任务名称已存在」，各约 720 ms。单独从该测试 iframe 在空白、出现、消失时取图，经合成 Canvas 轨道喂给同一条链路。页面真实渲染，浏览器授权和声音仍为模拟。原先要求全图恢复，第二轮会拒答。按[局部还原](lld-astra.md)修订后，在 1300 × 820 窗口两条均读对，约 1210 / 1246 ms。1180 × 780 窗口也通过，两者预览尺寸相同。
- 1010 × 950 窗口，稀疏回放第二条未看清。两次操作间额外供给空白基准帧后两条均读对，约 1307 / 1296 ms。保留此局限，不能据此推断持续共享实测成功率。分辨率、字体、动画、掉帧和红色之外的提示仍可能影响结果。

**D 层待验。** 用户未参与本轮，尚未核实真实系统授权、实际浏览器流、自然口音、竞争负载与整轮延迟。保留 #73 和 #55。仍不开放增量写卡或摄像头。
