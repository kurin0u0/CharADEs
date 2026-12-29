# M1 测试设计与复核结果

2026-12-29 补录。原始节点各自的测试设计、历史执行与退出限制见[节点矩阵](../05-delivery/m1-traceability-astra.md)。这里定义跨节点复核顺序。补测只说明被测版本的行为。

| ID | 关联 AC | 用例与失败判据 | 入口 |
| --- | --- | --- | --- |
| T1 | 2.2、3.1 | 构造不可信启动声明、歧义路由、脏树。发现前执行脚本或把未知入口当可运行即失败 | [启动](../../tools/charades-lab/test_stack_start.py) · [路由](../../tools/charades-lab/test_stack_discovery.py) |
| T2 | 2.1–2.3 | 空选区口述，回答追问、改口，特意保留歧义。旧值残留、未答就能批准、改掉无关条款均失败 | [澄清](../../tools/charades-lab/test_clarify.py) · [定位](../../tools/charades-lab/test_locator.py) |
| T3 | 2.2、3.1 | 交替使用错码、跨版本、关麦、并发消费。核对零次越权和一次有效消费 | [HTTP 语音确认](../../tools/charades-lab/test_hands_free.py) |
| T4 | 3.1、5.1、5.2 | 前后端联调两版，检查批准前无候选代码执行，切版不沿用响应记录，提交断线不重发 | [浏览器检查](../../tools/charades-lab/hands_free_check.cjs) · [联调](../../tools/charades-lab/test_joint_edit.py) |
| T5 | 3.2、4.1、4.2、6.1 | 后台对话、停止、恢复、注入外部变动。旧进度覆盖新任务、覆盖人工编辑或重复清理即失败 | [回滚](../../tools/charades-lab/test_realtime_rollback.py) · [Git](../../tools/charades-lab/test_project_git.py) |
| T6 | 1.1、1.2、4.1 | 模拟播报和插话后，真人分别测耳机、外放。记录真实声音起止，分开报告文字首字 | [播报](../../tools/charades-lab/spoken_progress.test.cjs) · [原测量](../spoken-progress/ac-astra.md) |
| T7 | 6.2 | 成功、失败、取消各核对一次耗时与用量。缺少回执要显式记未知 | [当前缺口](ac-astra.md) |
| T8 | M1 退出、A5 | 全新可信副本走一次真人验收。逐项区分语音批准和实际提交 | [真人 SOP](../05-delivery/m1-runbook-astra.md) |

## 可重复的本地检查

在干净环境按[工具说明](../../tools/charades-lab/README.md)准备依赖和 Chrome，安装 PyYAML。首次安装工具依赖只在独立副本进行。仓库根目录执行以下命令，浏览器脚本用模拟输入。

```sh
python3 -B tools/docs/check_docs.py
git diff --check
cd tools/charades-lab
npm ci --prefix vite --ignore-scripts --no-fund --no-audit
python3 -B -m unittest discover -q
node --test vite/*.test.mjs dialogue_audio.test.cjs spoken_progress.test.cjs
NODE_PATH="$PWD/vite/node_modules" node hands_free_check.cjs --discover
```

本次在 `70f5def` 的应用代码上用已有依赖，Python 3.13.7 全量发现 301 项通过，Node 25.7.0 共 43 项通过。Chrome 发现模式独立通过定位、GET/POST 证据、改版清空、错码和丢失提交回执场景。没有调用真人麦克风或订阅重跑这批测试。[CI 清单](../../.github/workflows/ci.yml)使用 Python 3.12 和 Node 24，按指定模块和浏览器脚本运行，两组数字不相加。

## 文档一致性

1. 以 `git log --first-parent --merges 70f5def` 和逐次 `git diff --name-only <merge>^1 <merge>` 核对 46 次合并、首次引入的 15 组节点文件和两份共享记录。
2. 将[产品 Spec](../01-requirements/project-spec-opus.md)的全部 AC 编号与[验收对照](ac-astra.md)逐条比对，重复或遗漏均失败。审阅记录逐项回查公开评论链接。
3. 暂存新增文件后运行文档检查器，并单独逐字比较 README 固定区。合入证据取本单最终 head 的审批、CI 和合并后的 main 结果。
