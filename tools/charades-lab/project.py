"""One versioned, consent-gated session for a trusted local repository."""

import copy
import os
import shutil
import subprocess
import sys
import threading
import time

from project_model import draft, edit, validate_spec
from provider import Cancelled, ExitUnconfirmed, LabError

DRAFTS = ("IDLE", "TRANSCRIBED", "AWAITING_APPROVAL")
RUNNING = ("SPEC_DRAFTING", "EXECUTING")


def syntax(file, text):
    """Parse only. Never import, run, or resolve dependencies in the project."""
    if file.endswith(".py"):
        cmd = [
            sys.executable,
            "-IBS",
            "-c",
            "import sys; compile(sys.stdin.buffer.read(), '<file>', 'exec')",
        ]
    else:
        node = shutil.which("node", path=os.defpath + ":/opt/homebrew/bin:/usr/local/bin")
        if not node:
            raise LabError("未找到 Node.js，无法检查 JavaScript。")
        cmd = [node, "--check"]
        if not file.endswith(".js"):
            cmd.append("--input-type=" + ("module" if file.endswith(".mjs") else "commonjs"))
    try:
        subprocess.run(
            cmd,
            input=text.encode(),
            cwd="/",
            env={"PATH": os.defpath},
            capture_output=True,
            timeout=5,
            check=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise LabError("语法检查失败，未应用修改。") from exc


class ProjectLab:
    def __init__(self, project):
        self.project = project
        self.lock = threading.RLock()
        self.decoding = False
        self.revision = 1
        self.file = ""
        self._reset()

    def _reset(self):
        self.phase = "IDLE"
        self.error = self.transcript = self.diff = self.commit = ""
        self.previous = self.spec = self.task = self.worker = None
        self.epoch = time.monotonic()
        self.events = []
        self.usage = []
        self.cancel = threading.Event()
        self.keep = False
        self.started = None
        self.elapsed = 0

    def _elapsed(self):
        if self.started is None:
            return self.elapsed
        return round(1000 * (time.monotonic() - self.started))

    def _emit(self, message):
        self.events.append({"message": message, "ms": round(1000 * (time.monotonic() - self.epoch))})

    def _actions(self):
        if self.keep:
            return []
        if self.phase in DRAFTS:
            allowed = ["select", "reset"]
            if self.file and not self.decoding:
                allowed.append("listen")
            if self.phase == "TRANSCRIBED":
                allowed.append("draft")
            if self.phase == "AWAITING_APPROVAL" and not self.spec["question"]:
                allowed.append("approve")
            return allowed
        if self.phase == "LISTENING":
            return ["cancel"]
        if self.phase in RUNNING:
            return ["stop"]
        if self.phase in ("COMMITTED", "ROLLED_BACK"):
            return ["reset"]
        if self.phase in ("PREVIEW_ALIGN", "CANCELLED", "FAILED"):
            if not self.task:
                return ["reset"]
            allowed = ["commit"] if self.phase == "PREVIEW_ALIGN" else []
            if self.task.can_discard:
                allowed.append("discard")
            return allowed
        return []

    def state(self):
        with self.lock:
            actions = self._actions()
            task = self.task if self.phase != "ROLLED_BACK" else None
            return copy.deepcopy(
                {
                    "repo": str(self.project.root),
                    "base": self.project.base,
                    "files": self.project.files,
                    "file": self.file,
                    "revision": self.revision,
                    "phase": self.phase,
                    "transcript": self.transcript,
                    "spec": self.spec,
                    "previous": self.previous,
                    "branch": task.branch if task else "",
                    "worktree": str(task.path) if task else "",
                    "diff": self.diff,
                    "commit": self.commit,
                    "error": self.error,
                    "events": self.events,
                    "usage": self.usage,
                    "elapsed_ms": self._elapsed(),
                    "can_discard": "discard" in actions,
                    "actions": actions,
                    "decoding": self.decoding,
                }
            )

    def _listening(self, revision):
        if type(revision) is not int or revision != self.revision or self.phase != "LISTENING":
            raise LabError("本次口述已过期。")

    def recognize(self, revision, pcm, decode):
        with self.lock:
            self._listening(revision)
            if self.decoding:
                raise LabError("正在识别，请勿重复提交。")
            self.decoding = True
        text = ""
        try:
            value = decode(pcm).strip()
            if isinstance(value, str) and 0 < len(value) <= 500 and value.isprintable():
                text = value
        except Exception:  # noqa: BLE001 - do not expose local speech decoder details
            text = ""
        finally:
            # Release and consume the take atomically. A late callback cannot restore a cancelled draft.
            with self.lock:
                self.decoding = False
                self._listening(revision)
                self.transcript = text
                self.phase = "TRANSCRIBED" if text else "IDLE"
                self.error = "" if text else "未获得有效文字，请在 500 字内重说。"
                self.revision += 1
                result = self.state()
        return result

    def action(self, data):
        with self.lock:
            kind = data.get("action") if isinstance(data, dict) else None
            if (
                not isinstance(kind, str)
                or kind not in self._actions()
                or set(data)
                != ({"action", "revision", "file"} if kind == "select" else {"action", "revision"})
                or type(data.get("revision")) is not int
                or data["revision"] != self.revision
            ):
                raise LabError("操作或版本已失效，请核对当前卡片。")
            if kind == "select":
                if data["file"] not in self.project.files:
                    raise LabError("请选择当前清单中的源文件。")
                self._reset()
                self.file = data["file"]
            elif kind == "reset":
                self._reset()
            elif kind == "listen":
                self.previous = self.spec or self.previous
                self.spec = None
                self.transcript = self.error = ""
                self.phase = "LISTENING"
            elif kind == "cancel":
                self.phase = "IDLE"
            elif kind == "draft":
                self._launch("SPEC_DRAFTING")
            elif kind == "approve":
                validate_spec(self.spec, self.file)
                self.project.check()
                self._launch("EXECUTING")
            elif kind == "stop":
                self.phase = "STOPPING"
                self.cancel.set()
                self._emit("正在停止，等待确认进程退出。")
            else:
                self._finish(kind)
            self.revision += 1
            return self.state()

    def _finish(self, kind):
        try:
            if kind == "commit":
                self.commit = self.task.commit()
                self.phase = "COMMITTED"
                self._emit("已提交到独立任务分支，源分支不变。")
            else:
                self.task.discard()
                self.diff = self.error = ""
                self.phase = "ROLLED_BACK"
                self._emit("已丢弃本轮任务。")
        except (LabError, OSError, subprocess.SubprocessError):
            self.keep = True
            self.phase = "FAILED"
            self.error = "无法确认提交或清理结果，请保留并检查任务目录。"
            self._emit(self.error)

    def _launch(self, stage):
        self.phase = stage
        self.started = time.monotonic()
        self.error = ""
        self._emit("正在整理口述需求。" if stage == "SPEC_DRAFTING" else "已批准，正在创建独立工作区。")
        try:
            self.worker = threading.Thread(target=self._run, args=(stage,))
            self.worker.start()
        except (RuntimeError, OSError):
            self.worker = self.started = None
            self.phase = "FAILED"
            self.error = "后台服务未能启动。"

    def _checkpoint(self):
        if self.cancel.is_set():
            raise Cancelled()

    def _run(self, stage):
        usage = None
        try:
            self._checkpoint()
            if stage == "SPEC_DRAFTING":
                spec, usage = draft(self.file, self.transcript, self.previous, self.cancel)
            else:
                task = self.project.task(self.file)
                with self.lock:
                    self._checkpoint()
                    self.task = task
                source = task.start()
                self._checkpoint()
                with self.lock:
                    self._emit("任务分支已创建，正在生成修改。")
                text, usage = edit(self.spec, source, self.cancel)
                self._checkpoint()
                syntax(self.file, text)
                self._checkpoint()
                self.project.check()
                self._checkpoint()
                diff = task.apply(text)
            with self.lock:
                self._checkpoint()
                if stage == "SPEC_DRAFTING":
                    self.spec = spec
                    self.phase = "AWAITING_APPROVAL"
                    self._emit("请补充需求。" if spec["question"] else "请核对 Spec。")
                else:
                    self.diff = diff
                    self.phase = "PREVIEW_ALIGN"
                    self._emit("语法和 Git 检查通过，请核对 Diff。")
                self._complete(stage, usage)
        except Exception as exc:  # noqa: BLE001 - terminal state must reach the UI even after CLI failure
            with self.lock:
                if self.task and not self.task.started:
                    # An invalid selection failed before creating anything on disk.
                    self.task = None
                self.keep = isinstance(exc, ExitUnconfirmed)
                if isinstance(exc, Cancelled) or (self.cancel.is_set() and not self.keep):
                    self.phase = "CANCELLED"
                    self._emit("任务已停止。")
                else:
                    self.phase = "FAILED"
                    self.error = (
                        str(exc) if isinstance(exc, LabError) else "任务失败，请核对项目和模型状态。"
                    )
                    self._emit(self.error)
                self._complete(stage, usage)

    def _complete(self, stage, usage):
        self.elapsed = self._elapsed()
        self.started = None
        self.usage.append({"stage": stage, "elapsed_ms": self.elapsed, "tokens": usage})
        self.revision += 1

    def close(self):
        # Closing the service is never consent to remove a real branch or worktree.
        with self.lock:
            self.cancel.set()
            worker = self.worker
        if worker:
            worker.join()
