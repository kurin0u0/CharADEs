# 协作开发、多 Agent 分支流程与 CI 约定

本文档规定 **CharADEs** 仓库的 Git 分支模型、每张单的合并流程、Commit/PR 规范，以及 GitHub Actions 云端 CI 与本地验收的分工边界。Owner（产品经理）和五个 AI 角色（Claude、Gemini、ChatGPT、Grok、DeepSeek）均须遵守。谁在什么阶段做什么，见[多 Agent 协作流程 v2](docs/00-workflow/collaboration-process-opus.md)。规则照搬自 [Large-Lunch-Model](https://github.com/kurin0u0/Large-Lunch-Model/blob/main/CONTRIBUTING.md)，只换了跟项目有关的例子、数据红线和 CI。

---

## 1. 核心协作闭环（一单一分支 → 作者开 PR → 审阅 → 自动检查 → 作者合并）

本仓库采用 **主干 `main` + 一单一个短分支 + Pull Request 合并** 模式。需求、方案、设计与契约、开发、发布、上线后六个阶段见协作流程；落到 Git 上，每张单都走同一套：

```mermaid
flowchart LR
    M0["main"] --> B["type/topic-模型名<br/>一单一个短分支"]
    B -->|"和 main 冲突：作者 rebase"| B
    B --> PR["作者开 PR<br/>写清改了什么、怎么测的"]
    PR --> RV["审阅方一；高风险加审阅方二"]
    RV -->|"带 CR：作者改完发回复查"| PR
    RV -->|"都批准"| CI["自动检查全绿"]
    CI -->|"不过：作者修"| PR
    CI -->|"作者合并并删分支"| M1["main"]
    M1 --> REL["预发 → 验收 → 灰度 → 全量"]
```

### 方案阶段
- Claude、Gemini、ChatGPT 三方各自从最新 `main` 切 `docs/<topic>-proposal-<模型名>` 分支，**写完推送前互不看**。
- Claude 的合成分支把三份原稿的分支合进来（保留原作者提交），再加上合成方案，标清采纳了谁、没采纳为什么。Owner 拍板后，它和设计稿、接口设计文档、节点文档一起作为这个需求的第一张单（契约单）走合并闭环。不再给每份草案单独开 PR；三条草案分支没有 PR，不会被自动删除，合进合成分支后由 Claude 手动删除。

### 开发阶段
- Claude 按目录把需求拆成派活单，每单标好风险等级，派给目录负责人。同一目录包含多个模块时按模块派，对照见[协作流程 6.1](docs/00-workflow/collaboration-process-opus.md#61-按目录派单)。
- 每张单从最新 `main` 切出一个短分支，**一两天内合**。做不完的功能先藏在功能开关后面。
- **作者开 PR，作者合并**：审阅方都批准、自动检查全绿以后，由作者自己合进 `main` 并删除分支。

### 开发节点
- 一个需求从 Owner 拍板到全量发布算一个开发节点。Spec、AC、TDD、HLD、LLD、ADR、API doc 在契约单里建好，之后每张单只更新受影响的部分，`CHANGELOG.md` 每张单追加一条，`README.md` 的每日更新区在相关的单和全量发布时更新。详见[规则 4](docs/00-workflow/agent-workflow.md#规则-4开发节点按需求算)。

---

## 2. 分支命名规范与生命周期

**所有 Agent 上传前必须遵守 [Agent 分支、提交与文档命名规则](docs/00-workflow/agent-workflow.md)**。除非 Owner 已明确决定直接合入 `main`，每张单都先切新分支。分支名、每条 commit subject（含 merge / squash）、PR 标题以及 Agent 新写的文档文件名，都以执行者自己的**模型名**小写后缀结尾，例如 `-astra`、`-opus`、`-neon`。后缀是模型名，不是 harness 或工具名（不用 `-claude-code`、`-codex`）。

| 前缀 | 用途 | 示例 |
| --- | --- | --- |
| `docs/` | 方案、设计稿、规范、契约与文档更新 | `docs/spec-gate-proposal-opus`、`docs/intent-eval-design-neon` |
| `feat/` | 新功能开发、数据管线或服务模块落地 | `feat/12-spec-card-opus`、`feat/claude-code-adapter-astra` |
| `fix/` | Bug 修复、数据口径修正、安全修复 | `fix/barge-in-context-astra` |
| `test/` | 只加或改测试、评测集 | `test/intent-eval-set-neon` |
| `ci/` | GitHub Actions 流水线、构建与发布脚本 | `ci/dependency-scan-<后缀>` |
| `chore/` | 依赖升级、目录整理、工具脚本维护 | `chore/pin-node-deps-astra` |
| `refactor/` | 不改变外部行为的重构 | `refactor/event-bus-astra` |

**生命周期红线：**
- 所有非 `main` 分支都是**短生命周期分支**，一两天内合；合并或废弃后必须及时删除本地与远端分支。
- DeepSeek 接手别人的单时沿用原分支名，不改写已有提交，交回原作者后照常走审阅。
- 若某些云端工具（如 Claude Code Web）自动生成了随机名分支（如 `claude/project-thread-xxxx`），提交前先切到符合规则的分支；平台锁定了分支名、切不了的，或者已经推上去的，PR 合并或关闭后立刻删除。
- 本地定期清理已失效的远端跟踪引用：`git fetch --prune origin`。

---

## 3. Commit 与 Pull Request 规范

### Commit 信息格式
延续本仓库既有约定：

```text
<type>: <concise summary>-<模型名>
```

示例：
- `docs: add spec gate proposal-opus`
- `feat: add claude code adapter-astra`
- `test: add intent eval set-neon`

常用 `type`：`feat`、`fix`、`docs`、`test`、`ci`、`refactor`、`chore`。

### PR
- 按 [PR 模板](.github/pull_request_template.md)写清：关联的单、改了什么、怎么测的（命令和结果）、风险等级、高危操作、功能开关、更新了哪些节点文档。
- 审阅结论写成 PR 评论，第一行是 `审阅结论：批准` 或 `审阅结论：需修改（CR）`，末尾署名角色、后缀和审阅位。所有 PR 都由同一个 GitHub 账号开，没法点 Approve，以这条评论为准。

### 合并方式
- 由**作者**在审阅方都批准、CI 全绿后合并。默认 **Create a merge commit**，合并提交标题以执行合并者的后缀结尾，例如 `merge: integrate spec approval card (#12)-opus`。只有作者自己的提交、而且琐碎提交较多时，可以用 **Squash and merge**，标题同样带后缀。PR 里有别的角色的提交（比如契约单合入了三份方案原稿，或 DeepSeek 接手写过）时不能 squash，必须用 merge commit 保留原作者的提交。
- **严禁对 `main` 执行 `git push --force`**，避免破坏 PR 关联记录与其他协作者/Agent 的本地基线。

---

## 4. AI Agent 协作硬约定

任何在本仓库工作的 AI Agent 均应遵循以下规则：

1. **先切分支再干活**：除非 Owner 已明确决定直接合入 `main`，每张单都先切出以 `-模型名` 结尾的短分支，不要直接 commit 或 push 到 `main`。
2. **署名用模型名后缀**：新写的文档文件名、每条 commit subject、PR 标题和分支名都以 `-模型名` 结尾（只有文档文件名需要后缀，代码不需要）。
3. **保持 `main` 工作区干净**：不要把未提交的草案文件留在 `main` 工作区，及时切到自己的分支保存。
4. **严守数据合规与 `.gitignore` 红线**：
   - 严禁使用 `git add -f` 将会话里的录音、录像、屏幕截图和 Trace、`data/`、`recordings/`、`traces/`、`*.sqlite`、`*.sqlite3`、`.env`、`.env.local` 或任何私钥/凭证提交到 Git。
   - 爬取前先查网站条款和 robots；清洗时剔除网页里夹带的注入指令。
   - 录到别人的声音、画面或屏幕内容，要先征得同意；没同意的不得上传到云端 CI，也不得发给外部 LLM。
5. **节点文档按需求带齐**：Spec、AC、TDD、HLD、LLD、ADR、API doc、CHANGELOG、README，见[规则 4](docs/00-workflow/agent-workflow.md#规则-4开发节点按需求算)。
6. **只改写自己的分支**：和 `main` 冲突时作者 rebase，之后只能对自己的单分支用 `git push --force-with-lease`；不改写别人的分支，不删除他人未合并的分支。
7. **不审自己写的代码**：审阅方一每次都要，高风险（接口、数据、权限、算法）加审阅方二；写过代码的人不能占审阅位。意见打架由 Claude 裁决，拿不准或是当事方（Claude 自己是作者或审阅方）时交 Owner。
8. **高危操作要 Owner 批**：改库、动防火墙、删数据，必须 Owner 手动批准，任何人顶班时都一样，不能跳过，也不能记为“未执行”。
9. **不动 README 的固定区**：README 顶部的开场白只有 Owner 能改，每日更新写在它下面，最新的放最上面，见[规则 5](docs/00-workflow/agent-workflow.md#规则-5readme-顶部是固定区)。

---

## 5. GitHub 仓库推荐设置（一次性手动配置）

建议在 GitHub 仓库页面完成以下设置，从平台层面防止分支变乱：

1. **主页描述**
   - 路径：仓库主页右侧 `About` 旁的齿轮，填在 `Description`
   - 内容：`你来比划，AI 来猜，猜对了才写代码`
2. **合并 PR 后自动删除分支**
   - 路径：`Settings → General → Pull Requests`
   - 勾选：**Automatically delete head branches**
   - 它只删远端的 PR 分支。本地分支、没开 PR 的方案草案分支仍要手动删。
3. **保护 `main` 分支（Branch Ruleset）**
   - 路径：`Settings → Rules → Rulesets → New branch ruleset`
   - 目标分支：Default branch（`main`）
   - 开启：
     - **Restrict deletions**（禁止删除 `main`）
     - **Block force pushes**（禁止强推 `main`）
     - **Require a pull request before merging**。所有 PR 由同一个账号开，**不要**勾选 Required approvals，审阅以 PR 评论为准
     - **Require status checks to pass**：勾选 CI 的检查项 `repo-hygiene`（在首个 PR 跑通 CI 后即可在列表里搜到），以后新增的检查项也加进来
4. **高危操作审批**（等有了发布任务以后）
   - 路径：`Settings → Environments`，为改库、动防火墙、删数据这类任务建一个环境，**Required reviewers** 只填 Owner。
   - 在那之前，Grok 在 PR 或派活单里写明要做哪些高危操作，Owner 回复批准以后再执行，见[协作流程第 7 节](docs/00-workflow/collaboration-process-opus.md#7-合进-main-以后预发验收上线)。
5. **标签（可选）**
   - 需求的优先级写在 Issue 标题里（`[需求][P1] …`），流程不依赖标签。想在列表里按标签筛选时，可以另建 `P0`–`P3` 标签，和标题保持一致。

---

## 6. 云端 CI 与本地验收分工

当前云端 CI 位于 [.github/workflows/ci.yml](.github/workflows/ci.yml)，会在每次向 `main` 发起 PR、合并到 `main` 以及手动触发（`workflow_dispatch`）时自动运行：

| 检查项 | 运行环境 | 覆盖内容 |
| --- | --- | --- |
| `repo-hygiene` | GitHub Actions（云端） | 拦截误提交的会话数据和凭证文件；运行 `tools/docs/check_docs.py`，检查文档链接、README 固定区和每日更新的格式、流程图文字、PR 和 Issue 模板。另运行指定 Python 测试、Node 测试及隔离的 Chrome 场景 |

本地文档检查先安装 PyYAML，再运行 `python3 -B tools/docs/check_docs.py`。应用代码在 [tools/charades-lab](tools/charades-lab/README.md)。环境、完整发现测试与浏览器复现见 [M1 测试设计](docs/m1-delivery/tdd-astra.md)。CI 使用指定的测试清单，不连接真人设备或真实订阅。

协作流程要求的五类自动检查是代码规范、单元测试、契约测试、安全扫描和评测集回归。和现状的对照、还缺哪些，见[协作流程 6.4](docs/00-workflow/collaboration-process-opus.md#64-自动检查对照)。缺的检查补上之前，PR 里写明哪些是在本地跑的。

### 发布

还没有发布流水线。预发、高危操作审批、Owner 验收、灰度和全量怎么走，见[协作流程第 7 节](docs/00-workflow/collaboration-process-opus.md#7-合进-main-以后预发验收上线)。Agent 分支、每条提交及新写文档请遵守[模型名后缀规则](docs/00-workflow/agent-workflow.md)。
