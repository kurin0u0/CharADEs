"""Disposable local-loop experiment. It accepts no repository path, commands, or model credentials."""

import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from provider import Cancelled, ExitUnconfirmed, LabError, codex_turn, environment

COUNTER = """STEP = 1


def advance(value):
    return value + STEP


def reset():
    return 0
"""
CHECK = """
import sys
step = int(sys.argv[1])
assert reset() == 0
assert advance(0) == step
assert advance(advance(0)) == 2 * step
assert reset() == 0
"""


class Lab:
    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix="charades-lab-")).resolve()
        self.source = self.root / "example"
        self.source.mkdir()
        self._env = environment(self.root)
        self.git(self.source, "init", "--template=", "-b", "main")
        (self.source / "counter.py").write_text(COUNTER)
        self.git(self.source, "add", "--", "counter.py")
        self.git(self.source, "commit", "-m", "test: create counter fixture-astra")
        self.base = self.git(self.source, "rev-parse", "HEAD")
        self.index = (self.source / ".git/index").read_bytes()
        self.lock = threading.RLock()
        self.keep = False
        self.worker = None
        self.revision = 0
        self._draft()

    def git(self, cwd, *args):
        cmd = [
            "git",
            "-c",
            "user.name=CharADEs Lab",
            "-c",
            "user.email=lab@example.invalid",
            "-c",
            "core.hooksPath=/dev/null",
            *args,
        ]
        return subprocess.run(
            cmd,
            cwd=cwd,
            env=self._env,
            timeout=10,
            check=True,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
        ).stdout.rstrip("\n")

    def _draft(self):
        self.revision += 1
        self.step = 5
        self.phase = "AWAITING_APPROVAL"
        self.started = None
        self.elapsed = 0
        self.branch = self.diff = self.commit = self.error = ""
        self.task = None
        self.slow = False
        self.usage = None
        self.cancel = threading.Event()
        self.exit_unconfirmed = False
        self.owned_dir = None
        self.owned_branch = False
        self.events = []
        self._emit("draft", "等待确认，尚未创建任务分支。")

    def _emit(self, kind, message):
        self.events.append(
            {"seq": len(self.events) + 1, "type": kind, "ms": self._ms(), "message": message}
        )

    def _cancel_point(self):
        if self.cancel.is_set():
            raise Cancelled()

    def _source_unchanged(self):
        return (
            self.git(self.source, "symbolic-ref", "HEAD") == "refs/heads/main"
            and self.git(self.source, "rev-parse", "HEAD") == self.base
            and (self.source / ".git/index").read_bytes() == self.index
            and self.git(self.source, "status", "--porcelain", "--ignored") == ""
        )

    def _check_base(self):
        if not self._source_unchanged():
            raise LabError("主工作区已变化，停止本轮。请重启实验。")

    def _check_task(self):
        self._check_base()
        if (
            not self.owned_dir
            or self.task.is_symlink()
            or self.task.parent != self.root
            or self.task.stat().st_ino != self.owned_dir
            or self.git(self.task, "rev-parse", "--path-format=absolute", "--git-common-dir")
            != str(self.source / ".git")
            or self.git(self.task, "symbolic-ref", "HEAD") != "refs/heads/" + self.branch
            or self.git(self.task, "rev-parse", "HEAD") != self.base
        ):
            raise LabError("任务分支或基线已变化，已阻止后续操作。")

    def _expected(self):
        return COUNTER.replace("STEP = 1", f"STEP = {self.step}").encode()

    def _behavior(self):
        return CHECK

    def _change(self):
        self._check_task()
        target = self.task / "counter.py"
        expected = self._expected()
        if (
            target.is_symlink()
            or not target.is_file()
            or target.stat().st_size != len(expected)
            or target.read_bytes() != expected
            or target.stat().st_mode & 0o111
            or self.git(self.task, "status", "--porcelain", "--ignored", "-z") != " M counter.py\0"
        ):
            raise LabError("变更与已确认的 Spec 不符，已阻止提交。")
        diff = self.git(
            self.task, "diff", "--no-ext-diff", "--no-textconv", self.base, "--", "counter.py"
        )
        if not diff:
            raise LabError("未检测到预期改动。")
        return expected, diff

    def _verify(self):
        checked, diff = self._change()
        # Execute only checked bytes, never import from the writable task directory.
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-S",
                "-B",
                "-c",
                checked.decode("ascii") + self._behavior(),
                str(self.step),
            ],
            cwd=self.task,
            env=self._env,
            stdin=subprocess.DEVNULL,
            timeout=5,
            capture_output=True,
            check=True,
        )
        return diff

    def _tool_returned(self):
        self._cancel_point()
        self._change()
        with self.lock:
            self._cancel_point()
            self._emit("file_changed", "counter.py 已修改，等待 CLI 最终回执。")

    def _execute(self):
        spec = {
            "base": self.base,
            "branch": self.branch,
            "revision": self.revision,
            "step": self.step,
            "slow": self.slow,
            "scope": ["counter.py"],
            "initial": 0,
            "after_two": 2 * self.step,
            "reset": 0,
        }
        return codex_turn(self.task, spec, cancel=self.cancel, progress=self._tool_returned)

    def _run(self):
        try:
            self._cancel_point()
            self._check_base()
            self._cancel_point()
            self.git(self.source, "worktree", "add", "-b", self.branch, str(self.task), self.base)
            self.owned_dir = self.task.stat().st_ino
            self.owned_branch = True
            self._check_task()
            with self.lock:
                self._cancel_point()
                self._emit("started", "已隔离 worktree，启动 Codex CLI。")
            usage = self._execute()
            with self.lock:
                self.usage = usage
                self._cancel_point()
                self._emit("testing", "检查 Diff 和计数器行为。")
            diff = self._verify()
            with self.lock:
                self._cancel_point()
                self.diff = diff
                self._emit("completed", "变更和测试均通过，等待预览确认。")
                self.elapsed = self._ms()
                self.phase = "PREVIEW_ALIGN"
        except Cancelled:
            # A verified file may be inspected after a stop. It is never committable.
            partial = ""
            if self.owned_dir:
                try:
                    _, partial = self._change()
                except (LabError, OSError, subprocess.SubprocessError):
                    pass
            with self.lock:
                self.diff = partial
                self.elapsed = self._ms()
                self.phase = "CANCELLED"
                self._emit(
                    "cancelled", "已停止，保留现场供检查。" if self.owned_dir else "已在创建任务前停止。"
                )
        except Exception as exc:  # noqa: BLE001 - worker boundary must always publish a terminal state
            with self.lock:
                self.exit_unconfirmed = isinstance(exc, ExitUnconfirmed)
                self.elapsed = self._ms()
                self.phase = "FAILED"
                self.error = str(exc) if isinstance(exc, LabError) else "本地校验未通过，未自动重试。"
                self._emit("failed", self.error)

    def _ms(self):
        return round((time.monotonic() - self.started) * 1000) if self.started else 0

    def state(self):
        with self.lock:
            return {
                "phase": self.phase,
                "step": self.step,
                "slow": self.slow,
                "revision": self.revision,
                "base": self.base[:7],
                "branch": self.branch,
                "commit": self.commit,
                "diff": self.diff,
                "usage": self.usage.copy() if self.usage is not None else None,
                "events": [e.copy() for e in self.events],
                "error": self.error,
                "elapsed_ms": self._ms() if self.phase in ("EXECUTING", "STOPPING") else self.elapsed,
            }

    def _approve(self):
        self._check_base()
        self.phase = "EXECUTING"
        self.started = time.monotonic()
        run = secrets.token_hex(8)
        self.branch = f"feat/counter-{run}-astra"
        self.task = self.root / run
        self.events = []
        self._emit("approved", f"已锁定 Spec v{self.revision}，准备独立分支。")
        try:
            self.worker = threading.Thread(target=self._run)
            self.worker.start()
        except (RuntimeError, OSError):
            # No worker owns resources yet. Keep this approval consumed.
            self.worker = self.task = None
            self.branch = ""
            self.elapsed = self._ms()
            self.phase = "FAILED"
            self.error = "无法启动后台任务，未执行改动。请丢弃本轮后重试。"
            self._emit("failed", self.error)

    def _subject(self):
        return f"feat: increment counter by {self.step}-astra"

    def _commit(self):
        try:
            if self._verify() != self.diff:
                raise LabError("Diff 已变化，请重新核对。")
            self.git(self.task, "add", "--", "counter.py")
            staged = self.git(self.task, "diff", "--cached", "--no-ext-diff", "--no-textconv", self.base)
            if staged != self.diff:
                raise LabError("暂存内容与预览不同，已阻止提交。")
            self.git(self.task, "commit", "-m", self._subject())
            self._check_base()
            self.commit = self.git(self.task, "rev-parse", "--short=7", "HEAD")
            self._emit("committed", "已提交到样例分支，main 保持原样。")
            self.phase = "COMMITTED"
        except (LabError, OSError, subprocess.SubprocessError) as exc:
            self.error = str(exc) if isinstance(exc, LabError) else "提交结果待核对，不会重试。"
            self.phase = "FAILED"
            self._emit("failed", self.error)

    def _discard(self):
        if self.exit_unconfirmed:
            raise LabError("无法确认进程已停止，不能丢弃。")
        self._check_base()
        if self.owned_dir:
            self._check_task()
            self.git(self.source, "worktree", "remove", "--force", str(self.task))
            self.owned_dir = None
        if self.owned_branch:
            self.git(self.source, "update-ref", "-d", "refs/heads/" + self.branch, self.base)
            self.owned_branch = False
        self._check_base()
        self.phase = "ROLLED_BACK"
        self.error = self.diff = ""
        self._emit("discarded", "本轮临时任务已清理，主工作区保持原样。")

    def action(self, data):
        if not isinstance(data, dict):
            raise LabError("请求格式错误。")
        with self.lock:
            kind = data.get("action")
            expected = {"action", "revision"}
            if kind == "revise":
                expected.add("step")
                if "slow" in data:
                    expected.add("slow")
            if (
                set(data) != expected
                or type(data.get("revision")) is not int
                or data["revision"] != self.revision
            ):
                raise LabError("请求字段或版本不符，请核对当前 Spec。")
            if kind == "revise" and self.phase == "AWAITING_APPROVAL":
                slow = data.get("slow", self.slow)
                if (
                    type(slow) is not bool
                    or type(data["step"]) is not int
                    or data["step"] not in (2, 5, 10)
                ):
                    raise LabError("请选择 2、5 或 10，并检查慢任务选项。")
                if self.step != data["step"] or self.slow != slow:
                    self.step = data["step"]
                    self.slow = slow
                    self.revision += 1
                    self.events = []
                    self._emit("draft", "Spec 已调整，旧版本的确认已失效。")
            elif kind == "approve" and self.phase == "AWAITING_APPROVAL":
                self._approve()
            elif kind == "stop" and self.phase == "EXECUTING":
                self.phase = "STOPPING"
                self.cancel.set()
                self._emit("stopping", "正在停止任务。")
            elif kind == "commit" and self.phase == "PREVIEW_ALIGN":
                self._commit()
            elif kind == "discard" and self.phase in ("PREVIEW_ALIGN", "FAILED", "CANCELLED"):
                self._discard()
            elif kind == "reset" and self.phase in ("COMMITTED", "ROLLED_BACK"):
                self._draft()
            else:
                raise LabError("当前阶段不支持此操作，已阻止重复执行。")
            return self.state()

    def close(self):
        self.cancel.set()
        if self.worker:
            self.worker.join()
        if not self.keep and not self.exit_unconfirmed and self.root.exists():
            shutil.rmtree(self.root)
