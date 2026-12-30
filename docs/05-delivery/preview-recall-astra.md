# #73 与 #55 交接清单

[验收](../preview-recall/ac-astra.md) · [口述回归](../mandarin-asr/neutral-differences-astra.md) · [工作流](iteration-playbook-astra.md)

| 顺序 | 交付与依赖 | 负责人和回退 |
| --- | --- | --- |
| #74 契约 | 冻结 R1、口述差异和试用权限。文档先合 | Astra。无运行时变化 |
| R1 | 契约合入再开单。合成回放、自动选择、真实本机模型、分层结果 | Astra。单独运行，停止脚本即退出 |
| #55 | R1 后单开。验证口述保护与长句预解码可行性 | Astra。回退此单恢复原保护，原复听开关不变 |
| 只读试用 | R1 达标后另单实现 B 并在隔离预览验 C。本人授权才验 D | Astra。未通过禁止扩大，结束共享恢复原入口 |

每单从最新 main 开分支，更新节点与日志，作者自查。涉及算法、评测或权限，按 Owner 指定由 Antigravity Neon XHigh 独立审阅，另按[审阅交接](iteration-playbook-astra.md)核对 Claude Code。按 head 留下修改和复查记录。GitHub connector 发起 review，批准后核 CI，作者合入再查主干。若重大风险未解则停在 PR。仅本机，无线上部署、付费 API、原现场迁移或高危操作。

记录版本、通过数、失败类型、时延口径和停用结果。不得提交媒体、私人对话、验证码或凭证。#48 和 #56 保留，#55 与 #73 父需求不随派活单关闭。

## #76 离线回放

[R1 记录](../preview-recall/r1-results-astra.md)保留基线误读和真实模型用量。CI 仅复核合成帧和模拟模型，未对用户开放新入口。

## #78 中文 ASR

[本机联调与估算](../mandarin-asr/neutral-results-astra.md)。沿用原有本机授权，首选复听和聊天需主动开启。字段上限的理解提示用于本机无图问答。发现数量、否定或指令回归就回退本单。未部署在线预解码，M5 仍待真人验收。

## #80 本机试用

[启动、验证与失败条件](../preview-recall/trial-astra.md)。仅在本机主动选择，退出回看即停用。发生错版或授权异常时结束共享并回退此单，不迁移数据。未部署线上，D 层仍由本人独立验收。

## #82 修复失效的试用入口

先合[启动契约](../preview-recall/spec-astra.md)，再开实现单。Astra 交付脚本和隔离检查，Antigravity Neon XHigh 审阅，涉及媒体与试用隔离时请 Claude Code 的 CharADEs 项目独立复核。作者按最终 head 验证批准、CI 和主干。之后从干净 main 再启动一次，附脚本和终止方法，Owner 自选时间验 D。

入口不稳定、串到真实项目或出现默认采集就停用该脚本，退出本次进程，必要时用单独 PR 回退。原有项目入口继续使用，保留 #48 和 #56。不得靠延长权限、后台常驻或替用户授权来修复重开。

## #84 重开试用

安装依赖后，在干净的 main 从 Finder 双击 [Recall.command](../../tools/charades-lab/Recall.command) 或从仓库根目录执行 `open ./tools/charades-lab/Recall.command`。检查实际 Google Chrome 中的初始无授权状态、两个按钮、服务退出和重新启动。[手册](../preview-recall/trial-astra.md)列出 D 层步骤与排错。[交付单](https://github.com/kurin0u0/CharADEs/issues/84)记录长时试验、最终 head 审阅、CI 与主干复验。停止时先结束共享，再在原 Terminal 按 Ctrl+C。若有回归，停用固定样例并按 #82 回退，不改变原项目或复用原授权。
