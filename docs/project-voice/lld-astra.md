# 真实项目模式 LLD

- ProjectLab 持有 revision、锁、取消事件、阶段、转写、当前和上一份 Spec、任务句柄及各阶段用量。IDLE → LISTENING → 核对原文 → SPEC_DRAFTING → AWAITING_APPROVAL → EXECUTING → PREVIEW_ALIGN → COMMITTED 或 ROLLED_BACK。取消、失败另列。长操作交给后台线程，返回时复核取消和版本。录音和改选立即废止旧批准资格。
- 自由文本有长度上限。模型返回固定字段 goal、behavior、non_goals、acceptance、question，scope 由本地补上。question 非空或没有可执行的验收条件都不能批准。修订使用上一版及新转写，保留未涉及的约束，展示差异。模型输出仅按结构解析，拒绝重复键、多余字段、非法事件和工具调用。
- 选择器从当前 HEAD 枚举有限大小的已跟踪普通源码。排除链接、隐藏路径、敏感或数据目录及异常路径。固定仓库、分支、完整 HEAD、所选文件及其原文。approve 必须命中当前 revision，复核源工作区后才创建唯一任务路径和分支。
- 编码模型只返回原文和替换内容的列表。原文必须非空、唯一且不重叠，限制大小。应用前复核任务归属，原子替换一个普通文件。验证 Git 只出现预期字节和路径，做语法、git diff --check 检查，展示完整 Diff。确认提交前复查原分支和任务，再核对提交树与父节点。提交异常保留现场，不重试。
- 丢弃前确认分支、worktree、HEAD、index、工作区与本轮预期一致。出现额外文件、外部变动、子进程状态未知或提交结果不明即保留。不执行全仓 reset 或 clean。关服不会擅自丢弃真实任务。无数据库和迁移。
