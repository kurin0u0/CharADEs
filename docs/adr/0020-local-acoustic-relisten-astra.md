# ADR 0020 · 本机普通口述的独立复听

[需求 #55](https://github.com/kurin0u0/CharADEs/issues/55) · [设计单 #61](https://github.com/kurin0u0/CharADEs/issues/61) · [上轮实测](../mandarin-asr/evaluation-astra.md)

## 问题

上一轮 48 条合成定稿在原始音频路径上仍有 14 条理解失败。声学模型漏掉数字、把量词听成年龄时，仅凭上下文补字可能修改用户没说过的需求。原始音频比模型猜测提供了更多证据。

## 决定

给本机自动澄清增加显式可选的短句复听。先用原来的 SenseVoice 判定控制和定位，再用独立模型直接听同一段 PCM。两个识别器都听不到项目内容、历史答案或拟议数字。整句识别完成才交给原有 Qwen3-VL 理解。复听没有操作权限。用户可核对两个结果。

| 方案 | 取舍 |
| --- | --- |
| 统一增加首静音 | 上轮多错一个数字，不采用 |
| 直接使用临时字幕 | 上轮 48 条含否定样本有 7 条丢失标记，仅供显示 |
| 使用另一套本机声学权重 | 首选实测 [Qwen3-ASR-0.6B](https://huggingface.co/Qwen/Qwen3-ASR-0.6B)，比较 [Paraformer](https://k2-fsa.github.io/sherpa/onnx/pretrained_models/offline-paraformer/paraformer-models.html)。采用固定版本的 sherpa-onnx CPU 推理。以本机数据选型，口音支持范围不能代替真人验收 |
| 让语言模型根据上一版数字改写原句 | 容易把旧值当作本轮值，拒绝 |
| 针对个人录音训练或保存声纹 | 无必要授权，超出范围 |

## 成本和退出

一次性安装额外权重，增加内存和定稿延迟。保留无新增下载的默认路径。仅在本机显式启用，标准路径不加载第二套权重。核对版本、大小、来源和 SHA-256，再测试冷启动、热推理和失效。若独立验证不达标，只交付离线对照结果，不启用试用。禁用开关即可恢复原始路径。

## 实现候选

在两款初选模型之外，加入 [FireRedASR2 的 CTC 和 AED 版本](https://k2-fsa.github.io/sherpa/onnx/FireRedAsr/pretrained.html)。在 184 条开发短句中，AED 版的原始错字数 149/1656、删除 31、数值 88/88、否定标记丢失 0/40，优先进入独立验证。此筛查仅使用自造开发句。开发阶段各候选分次重放，不用同时运行的计时作准入依据。
