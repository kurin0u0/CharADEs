# #55 本地交付与验收安排

[需求](https://github.com/kurin0u0/CharADEs/issues/55) · [契约](../mandarin-asr/spec-astra.md) · [验收](../mandarin-asr/ac-astra.md)

| 顺序 | 负责人和动作 | 完成凭据 |
| --- | --- | --- |
| 1 设计 | Owner 指定优先顺序。Astra 在 [#57](https://github.com/kurin0u0/CharADEs/issues/57) 定义数据边界、对照和回退，Neon XHigh 作独立审阅 | 只改文档，PR 审阅通过后跑 CI，合入再开实现单 |
| 2 基线与实现 | Astra 从已含契约的主干开单，先跑旧版，再实现语境理解、界面和可重复的本机评测 | 对照结果、回归、失败记录与测试命令。算法与评测口径按高风险复审 |
| 3 审阅与合入 | Neon XHigh 审阅，重大算法改动请 Claude 复核。若 Claude 配额不足按 Owner 指示以独立 Neon XHigh 复核并注明，不冒充 Claude | 记录每轮改动与复审对应的提交、connector 评论及最终 CI。相同代码通过后由作者合入 |
| 4 本机部署 | Astra 从干净合并树归档，锁定依赖离线安装，核对本机模型和原有开关。使用新副本，保留 #48 | 工具版本、启动结果、测试范围及异常留在 #55。仅绑定回环，不改公网、数据库、权限或订阅设置 |
| 5 真人退出条件 | Owner 自愿在独立副本确认自然说话体验和三次授权。Astra 分开记录通过、失败和未测 | 仅留脱敏汇总。父需求等待真人验收，不把旧试验或合成通过补记成真人成绩 |

## 交付记录

契约 [#58](https://github.com/kurin0u0/CharADEs/pull/58) 已合入 `318d83e`。实现单 [#59](https://github.com/kurin0u0/CharADEs/issues/59) 及[配对结果](../mandarin-asr/evaluation-astra.md) 对应本机试用。审阅、复查和 CI 以 PR 最终提交为准。部署结果及单独的 M5 在 #55 留痕。回退基线为 `318d83e`。

## 启动和停止

按[工具 README](../../tools/charades-lab/README.md)准备可信项目，以 `--discover-stack --realtime local --stream-notes --hands-free` 启动。权限默认关闭，未批准不向编码订阅发送源码。试用前核对选区、输入设备和语音确认状态。没有付费 API 或云端回退。

发现错误批准、数字被猜测、权限变化或原始内容泄露立即停止。保留已有任务，先核对 Git 和批准阶段，禁止自动重写。另起干净目录用实现前主干和新项目副本回归。切换工具不回滚用户项目，不接管旧会话。
