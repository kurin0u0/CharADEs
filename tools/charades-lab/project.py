"""One versioned, consent-gated session for a trusted local repository."""

import copy
import difflib
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass

from dialogue_spec import respond
from execution import Execution
from local_spec import DraftTurn, validate_notes
from locator import Location, locate
from project_git import validate_selection
from project_model import _card, draft, edit, validate_spec
from project_preview import render_preview
from project_vite import Vite
from provider import Cancelled, ExitUnconfirmed, LabError, run_cli

DRAFTS = ("IDLE", "TRANSCRIBED", "AWAITING_APPROVAL")
RUNNING = ("SPEC_DRAFTING", "EXECUTING", "RUNNING_PREVIEW")


@dataclass(frozen=True)
class PreviewSnapshot:
    """One previously published selection, never supplied by the browser or a model."""

    source: str | dict[str, str]
    spec: dict[str, str]
    diff: str
    iteration: int

    def changes(self, current):
        if isinstance(self.source, str):
            return self.source
        return {name: text for name, text in self.source.items() if current[name] != text}


@dataclass
class _Approval:
    """Retain the approved input and prior publication until recovery is verified."""

    version: tuple
    task: tuple | None
    runtime: object
    address: str


def candidate_view(entry, source, changes):
    """Keep the incremental review separate from the last published Git diff."""
    lines = []
    for path, after in changes.items():
        patch = difflib.unified_diff(
            source[path].splitlines(keepends=True),
            after.splitlines(keepends=True),
            fromfile="a/" + path,
            tofile="b/" + path,
        )
        for line in patch:
            lines.append(line)
            if not line.endswith("\n"):
                lines.append("\n\\ No newline at end of file\n")
    return {
        "source": changes.get(entry, source[entry]),
        "api_changed": entry in changes,
        "diff": "".join(lines),
    }


def syntax(file, text, *, cancel=None, ordinal=0):
    """Parse only. Never import, run, or resolve dependencies in the project."""
    if file.endswith((".html", ".css")):
        return  # Render statically. No parser or browser can certify correctness.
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
    def checked(status, _stdout, _stderr):
        if status:
            raise LabError("语法检查失败，未应用修改。")

    try:
        if isinstance(cancel, Execution):
            # Each parser owns a separate process group, never a CLI usage receipt.
            return run_cli(
                cmd, "/", {"PATH": os.defpath}, text, cancel, threading.Event(), None,
                validate=checked, timeout=5, role=f"syntax_{ordinal}",
            )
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
    def __init__(self, project, *, visual=False, dialogue=False, realtime="", provider=None):
        self.provider = provider
        self.project = project
        self.visual = visual
        self.lock = threading.RLock()
        self._reply_lock = threading.Lock()
        self.vite = vars(project).get("vite", "")
        self.dialogue = dialogue and bool(self.vite)
        self.stream_notes = self.hands_free = False
        self.mandarin_relisten = False
        self.local_draft = self.clarifier = None
        self.realtime = realtime if self.vite and realtime in ("local", "openai") else ""
        self.stack = bool(vars(project).get("stack"))
        self.api_entry = getattr(vars(project).get("stack"), "api_entry", "")
        self.origin = ""
        self.closing = threading.Event()
        self.monitor = None
        self.decoding = False
        self.revision = 1
        self.style_nonce = secrets.token_hex(16)
        self.selected = []
        self._reset()

    @property
    def scope(self):
        return "\n".join(self.selected)

    def clear_clarification(self):
        # Room and project each hold their own lock. This leaf lock never
        # takes either. A revoked grant invalidates replies, not Spec work.
        with self._reply_lock:
            self.clarification = ""
            self._reply_ticket = object()
            return self._reply_ticket

    def _reset(self):
        self.voice_scope = secrets.token_hex(12)
        self.location = Location()
        self.generating = self.restoring = self.restored = False
        self._publishing = False
        self._approval = None
        self.proposal = None
        self.snapshot = None
        self.iteration = 0
        self.runtime = None
        self.lost = False
        self.preview = ""
        self.applied = None
        self.phase = "IDLE"
        self.clear_clarification()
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

    def _local_actions(self):
        if not self.stream_notes or self.realtime != "local":
            return []
        return [name for name, fn in (("local_spec", self.local_draft), ("clarify", self.clarifier))
                if callable(fn)]

    def _actions(self):
        if self.keep or self._publishing or self.closing.is_set() or self._offline():
            return []
        if self.lost:
            return ["discard"] if self.task and self.task.can_discard and not self.decoding else []
        if self.phase in DRAFTS:
            if self.decoding:
                return []
            allowed = ["resume"] if self.iteration else ["select", "reset"]
            if (self.hands_free and self.phase == "IDLE" and not self.selected
                    and self.vite and "clarify" in self._local_actions()):
                allowed.append("locate")
            if self.selected and (
                not self.api_entry or (self.api_entry in self.selected and len(self.selected) > 1)
            ):
                allowed.append("listen")
                if self.phase != "TRANSCRIBED":
                    allowed.extend(self._local_actions())
                if self.realtime == "local" and self.phase == "IDLE" and not self.iteration:
                    allowed.append("note")
            if self.phase == "TRANSCRIBED":
                allowed.append("draft")
            if self.phase == "AWAITING_APPROVAL" and not self.spec["question"]:
                allowed.append("approve")
            return allowed
        if self.phase == "LISTENING":
            return ["cancel"]
        if self.phase == "AWAITING_RUN":
            return ["run", "reject"]
        if self.phase in RUNNING:
            return ["stop"]
        if self.phase in ("COMMITTED", "ROLLED_BACK"):
            return ["reset"]
        if self.phase in ("PREVIEW_ALIGN", "CANCELLED", "FAILED"):
            if not self.task:
                return ["reset"]
            allowed = []
            if self.phase == "PREVIEW_ALIGN":
                allowed.extend(("listen", "commit"))
                if self.realtime and self.runtime and self.runtime.url and self.task.can_discard:
                    allowed.append("note")
                    allowed.extend(self._local_actions())
                    if self.snapshot is not None:
                        allowed.append("undo")
            elif self.iteration and self.task.can_discard:
                allowed.append("resume")
            if self.task.can_discard:
                allowed.append("discard")
            return allowed
        return []

    def _milestone(self):
        # A progress update must never change the revision used by spoken Stop.
        return {
            "SPEC_DRAFTING": "drafting",
            "AWAITING_APPROVAL": "spec",
            "EXECUTING": "coding" if self.generating else "preparing",
            "AWAITING_RUN": "candidate",
            "RUNNING_PREVIEW": "restoring" if self.restoring else "preview",
            "PREVIEW_ALIGN": "restored" if self.restored else "ready",
            "STOPPING": "stopping",
            "CANCELLED": "cancelled",
            "FAILED": "failed",
            "COMMITTED": "committed",
        }.get(self.phase, "idle")

    def state(self):
        with self.lock:
            actions = self._actions()
            task = self.task if self.phase != "ROLLED_BACK" else None
            live = {}
            if self.visual:
                live["visual"] = True
            if self.dialogue:
                live["dialogue"] = True
            if self.realtime:
                live["realtime"] = self.realtime
                if self.realtime == "local":
                    if self.stream_notes:
                        live["stream_notes"] = True
                        if self.mandarin_relisten:
                            live["mandarin_relisten"] = True
                        if self.clarifier:
                            with self._reply_lock:
                                live["clarification"] = self.clarification
                            if self.hands_free:
                                live.update(hands_free=True, location=self.location.public())
                    live.update(voice_scope=self.voice_scope, milestone=self._milestone())
            if self.vite:
                visible = self.iteration and self.runtime and not self.keep and not self._publishing
                url = self.runtime.url if visible else ""
                pending = bool(visible and not url)
                live.update(vite=self.vite, dev_url=url, dev_pending=pending)
                if self.stack:
                    live["stack"] = True
                    if discovery := getattr(self.project, "discovery", None):
                        observed = self.runtime.observer.snapshot() if url else []
                        live["discovery"] = {**discovery, "observed": observed}
                if self.api_entry:
                    live["api_entry"] = self.api_entry
                    if self.phase == "AWAITING_RUN" and self.proposal:
                        live["candidate"] = self.proposal[2]
                if pending:
                    actions = []
            return copy.deepcopy(
                {
                    **live,
                    "repo": str(self.project.root),
                    "base": self.project.base,
                    "files": self.project.files,
                    "file": self.selected[0] if self.selected else "",
                    "selected": self.selected,
                    "preview": self.preview,
                    "iteration": self.iteration,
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
        if (
            type(revision) is not int
            or revision != self.revision
            or self.phase != "LISTENING"
            or self._offline()
            or self.closing.is_set()
        ):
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

    def _require_preview(self, revision):
        if not (
            self.dialogue
            and revision == self.revision
            and self.iteration
            and self.phase in ("PREVIEW_ALIGN", "AWAITING_APPROVAL")
            and "listen" in self._actions()
            and self.runtime
            and self.runtime.url
        ):
            raise LabError("对话或预览已失效，请核对当前版本。")

    def utterance(self, revision, audio, decode):
        # Serialize access to the same local recognizer used by /speech.
        with self.lock:
            self._require_preview(revision)
            try:
                text = decode(audio).strip()
            except Exception as exc:
                raise LabError("本机语音识别失败。") from exc
            self._require_preview(revision)
            return {"transcript": text if 0 < len(text) <= 500 and text.isprintable() else ""}

    def converse(self, revision, text, focus):
        with self.lock:
            self._require_preview(revision)
            self._current()
            pending = self.spec if self.phase == "AWAITING_APPROVAL" else None
            card, reply = respond(
                text,
                focus,
                scope=self.scope,
                applied=self.applied,
                pending=pending,
                diff=self.diff,
                iteration=self.iteration,
            )
            self._require_preview(revision)
            if card is not None:
                if not card["question"]:
                    validate_spec(card, self.scope)
                self.previous, self.spec = pending or self.applied, card
                self.transcript, self.error = text, ""
                self.phase = "AWAITING_APPROVAL"
                self._emit(f"已结合第 {self.iteration} 版预览和累计 Diff 整理本机反馈。")
            self.revision += 1
            return {"state": self.state(), "reply": reply, "updated": card is not None}

    def action(self, data, *, image=None):
        # Only the dedicated binary handler can supply pixels. Never unpack JSON as kwargs.
        with self.lock:
            kind = data.get("action") if isinstance(data, dict) else None
            fields = {"action", "revision"}
            if kind == "select":
                fields.add("files" if "files" in data else "file")
            elif kind == "note":
                fields.add("text")
            elif kind in ("local_spec", "clarify", "locate"):
                fields.add("notes")
            if (
                not isinstance(kind, str)
                or kind not in self._actions()
                or (image is not None and (not self.visual or kind != "draft"))
                or set(data) != fields
                or type(data.get("revision")) is not int
                or data["revision"] != self.revision
            ):
                raise LabError("操作或版本已失效，请核对当前卡片。")
            if kind == "select":
                names = data["files"] if "files" in data else [data["file"]]
                validate_selection(names, self.project.files)
                self._reset()
                self.selected = names.copy()
            elif kind == "reset":
                if self.location.reasons:
                    self.selected = []
                self._reset()
            elif kind == "note":
                text = data["text"]
                if (
                    not isinstance(text, str)
                    or not 1 <= len(text) <= 500
                    or not text.isprintable()
                    or not text.strip()
                ):
                    raise LabError("口述笔记需要 1–500 个可显示字符。")
                self.previous, self.spec = self.applied or self.previous, None
                self.transcript, self.error = text.strip(), ""
                self.phase = "TRANSCRIBED"
                self._emit("已带回口述，请核对后生成 Spec。")
            elif kind == "listen":
                self.previous = self.spec or self.previous
                self.spec = None
                self.transcript = self.error = ""
                self.phase = "LISTENING"
            elif kind == "cancel":
                self.phase = "IDLE"
            elif kind in ("local_spec", "clarify", "locate"):
                validate_notes(data["notes"])
                ticket = self.clear_clarification()
                self._launch("SPEC_DRAFTING", (data["notes"].copy(), self.phase, kind, ticket))
            elif kind == "draft":
                self._launch("SPEC_DRAFTING", image=image)
            elif kind == "approve":
                validate_spec(self.spec, self.scope)
                if not self.iteration:
                    self.project.check()
                self._launch("EXECUTING")
            elif kind == "reject":
                self.proposal = None
                self.phase = "CANCELLED"
                self._emit("已拒绝候选，本轮没有写入或运行。")
            elif kind == "run":
                validate_spec(self.spec, self.scope)
                proposal, self.proposal = self.proposal, None
                self._launch("RUNNING_PREVIEW", proposal)
            elif kind == "undo":
                self._launch("RUNNING_PREVIEW", undo=self.snapshot)
            elif kind == "stop":
                self.phase = "STOPPING"
                self.cancel.set()
                self._emit("正在停止，等待确认进程退出。")
            else:
                self._finish(kind)
            self.revision += 1
            return self.state()

    def _current(self):
        source = self.task.current()
        if not self.applied or not self.diff or self.task.preview != self.diff:
            self.keep = True
            raise LabError("上次预览与任务不一致，请保留现场。")
        return source

    def _version(self):
        return (
            self.project.root, self.project.base, self.scope, self.spec, self.iteration,
            self.applied, self.diff, self.preview, self.snapshot,
        )

    def _task_identity(self):
        if self.task:
            return self.task, self.task.path, self.task.branch
        return None

    def _check_approval(self, *, files=False):
        original = self._approval
        if original is None:
            return
        if (self._version() != original.version or self._task_identity() != original.task
                or (self.iteration and not self.lost and (
                    self.runtime is not original.runtime
                    or (self.runtime and self.runtime.running and self.runtime.url != original.address)
                ))):
            self.keep = True
            raise LabError("批准范围或上次预览已改变，请保留现场。")
        if files:
            if self.iteration:
                self._current()
            elif self.task:
                self.task.current()
            else:
                self.project.check()

    def _finish(self, kind):
        try:
            # An action offered by an earlier snapshot is not proof of continued ownership.
            self._check_approval(files=True)
            if kind == "resume":
                self.restored = False
                if self._approval is None:
                    self._current()
                self.spec, self.previous = self.applied, None
                self.transcript = self.error = ""
                self.phase = "PREVIEW_ALIGN"
                self._emit("已撤销未应用的反馈，返回上次成功预览。")
            elif kind == "commit":
                self._stop_preview(require_live=True)
                self.commit = self.task.commit()
                self.snapshot = None
                self.phase = "COMMITTED"
                self._emit("已提交到独立任务分支，源分支不变。")
            else:
                self._stop_preview()
                self.task.discard()
                self.snapshot = None
                self.lost = False
                self.diff = self.preview = self.error = ""
                self.iteration = 0
                self.applied = None
                self.phase = "ROLLED_BACK"
                self._emit("已丢弃本轮任务。")
            self._approval = None
        except Exception:  # noqa: BLE001 - no recovery after an uncertain Git result
            self.keep = True
            self._retire_preview()
            self.phase = "FAILED"
            self.error = "无法确认恢复、提交或清理结果，请保留并检查任务目录。"
            self._emit(self.error)

    def _launch(self, stage, proposal=None, *, image=None, undo=None):
        self.generating = self.restored = False
        self.restoring = undo is not None
        self.phase = stage
        self.started = time.monotonic()
        self.error = ""
        if stage == "EXECUTING":
            self.cancel = Execution(local=self.provider is not None)
            self._approval = _Approval(
                copy.deepcopy(self._version()), self._task_identity(), self.runtime,
                self.runtime.url if self.runtime else "",
            )
        else:
            self.cancel = threading.Event()
        if stage == "SPEC_DRAFTING" and proposal is not None:
            self.cancel = DraftTurn(self.revision)
            self._emit("正在本机整理选中的口述，不发送源码。")
        elif stage == "SPEC_DRAFTING":
            self._emit("正在整理预览反馈。" if self.iteration else "正在整理口述需求。")
        elif undo is not None:
            self._emit(f"正在核对工作区，准备恢复第 {undo.iteration} 版。")
        elif stage == "RUNNING_PREVIEW":
            self._emit("已批准运行，正在核对候选与工作区。")
        else:
            self._emit("已批准，正在核对工作区。" if self.iteration else "已批准，正在创建独立工作区。")
        if self.provider is not None and stage in ("SPEC_DRAFTING", "EXECUTING"):
            self.cancel.lab_provider = self.provider
            self.cancel.lab_stage = stage
            self.cancel.lab_revision = self.revision + 1
        self.worker = None
        try:
            self.worker = threading.Thread(target=self._run, args=(stage, proposal, image, undo))
            self.worker.start()
        except (RuntimeError, OSError):
            # A start failure can be reported after the OS has created the thread.
            # Revoke its admission while still holding the action lock.
            ambiguous = self.worker is not None and self.worker.ident is not None
            self.worker = self.started = None
            if stage == "EXECUTING":
                self.cancel.seal()
                self.keep = ambiguous
                try:
                    self._check_approval(files=True)
                except Exception:  # noqa: BLE001 - failed verification cannot allow recovery
                    self.keep = True
                if self.keep:
                    self._retire_preview()
            self.phase = proposal[1] if isinstance(self.cancel, DraftTurn) else "FAILED"
            self.error = "后台服务未能启动。"

    def _checkpoint(self):
        if self._offline():
            raise LabError("Vite 预览服务已退出。")
        if self.cancel.is_set():
            raise Cancelled()

    def _draft(self, image):
        options = {"image": image} if image is not None else {}
        if not self.iteration:
            return draft(self.scope, self.transcript, self.previous, self.cancel, **options)
        self._current()
        self._checkpoint()
        feedback = {
            "iteration": self.iteration,
            "entry": next((name for name in self.selected if name.endswith(".html")), ""),
            "spec": self.applied,
            "diff": self.diff,
        }
        return draft(
            self.scope, self.transcript, self.previous, self.cancel, feedback=feedback, **options
        )

    def _source(self):
        if self.iteration:
            return self._current()
        task = self.project.task(self.scope if len(self.selected) == 1 else self.selected)
        with self.lock:
            self._checkpoint()
            if self._approval is None:
                raise LabError("编码批准已失效。")
            self.task = task
            self._approval.task = self._task_identity()
        return task.start()

    def _prepare(self, source, changes):
        if self.vite:
            with self.lock:
                self._checkpoint()
                if self.runtime is None:
                    self.runtime = Vite(self.task, self.origin, dialogue=self.dialogue)
                if self.stack and not self.iteration:
                    self._emit("正在核对依赖并加载已批准的项目配置。")
                self._emit("正在编译并核对 React 模块。")
            self.task.current()
            self.runtime.prepare(
                {self.scope: changes} if len(self.selected) == 1 else changes, self.cancel
            )
            return ""
        if len(self.selected) == 1:
            syntax(self.scope, changes, cancel=self.cancel)
            sources = {self.scope: changes}
        else:
            for index, (name, text) in enumerate(changes.items()):
                self._checkpoint()
                syntax(name, text, cancel=self.cancel, ordinal=index)
            sources = source | changes
        return render_preview(sources, self.style_nonce)

    def _step(self, name, operation, *args):
        # The same admission barrier covers slow Git setup and local preview preparation.
        execution = self.cancel
        if not execution.begin(name):
            raise Cancelled()
        confirmed = True
        try:
            return operation(*args)
        except ExitUnconfirmed:
            confirmed = False
            raise
        finally:
            execution.finish(name, confirmed=confirmed)

    def _run(self, stage, proposal=None, image=None, undo=None):
        # _launch owns this lock through Thread.start and revision publication.
        with self.lock:
            if threading.current_thread() is not self.worker:
                return
        usage = None
        local = stage == "SPEC_DRAFTING" and proposal is not None
        try:
            self._checkpoint()
            if local:
                notes, origin, mode, ticket = proposal
                previous = self.spec or self.applied or self.previous
                scope = self.scope
                answer = ""
                if mode == "locate":
                    location, notes, answer = locate(self.project, self.api_entry, self.location, notes, self.cancel)
                    self._checkpoint()
                    selected = [name for name, _ in location.reasons]
                    scope = "\n".join(selected)
                args = (notes, copy.deepcopy(previous), scope, self.cancel)
                if mode == "locate" and not selected:
                    spec = None
                elif mode in ("clarify", "locate"):
                    spec, answer, usage = self.clarifier(*args)
                    if not isinstance(answer, str) or not answer.strip() or len(answer) > 600 or not answer.isprintable():
                        raise ValueError
                    if spec is not None:
                        _card(spec, scope)
                else:
                    spec, usage = self.local_draft(*args)
            elif stage == "SPEC_DRAFTING":
                spec, usage = self._draft(image)
            elif undo is not None:
                source = self._current()
                changes = undo.changes(source)
                self._checkpoint()
                preview = self._prepare(source, changes)
            elif stage == "RUNNING_PREVIEW":
                original, changes, _ = proposal
                source = self._current() if self.iteration else self.task.current()
                if source != original:
                    self.keep = True
                    raise LabError("工作区已改变，候选失效。")
                self._checkpoint()
                preview = self._prepare(source, changes)
            else:
                source = self._step("task", self._source)
                with self.lock:
                    self._checkpoint()
                    self._check_approval()
                    self.generating = True
                    self._emit("工作区已核对，正在生成修改。")
                options = {"api_entry": self.api_entry} if self.api_entry else {}
                changes, usage = edit(self.spec, source, self.cancel, **options)
                if self.cancel.uncertain:
                    raise ExitUnconfirmed("无法确认编码进程退出，请保留现场。")
                self._checkpoint()
                if self.api_entry:
                    view = candidate_view(self.api_entry, source, changes)
                    self._check_approval(files=True)
                    with self.lock:
                        self._checkpoint()
                        self._check_approval()
                        self._publishing = True
                        self.proposal = (source, changes, view)
                        self.phase = "AWAITING_RUN"
                        self._emit("候选尚未写入或运行，请核对本轮差异和完整 API。")
                        self._complete(stage, usage)
                    return
                preview = self._step("prepare", self._prepare, source, changes)
            with self.lock:
                # Publish the whole round or accept stop before the first write.
                self._checkpoint()
                if stage == "SPEC_DRAFTING":
                    if local:
                        with self._reply_lock:
                            if ticket is self._reply_ticket:
                                self.clarification = answer
                        if mode == "locate":
                            # Only publish a resolved scope together with a valid card.
                            # _reset would revoke the microphone in the middle of the reply.
                            if selected and spec is None:
                                self.location = Location()
                            else:
                                self.location = location
                                self.selected = selected
                        if spec is None and mode in ("clarify", "locate"):
                            self.phase = origin
                            self._emit("已回答，方案保持不变。")
                            self._complete(stage, usage)
                            return
                        self.previous = previous
                        self.transcript = "\n".join(notes)
                    self.spec = spec
                    self.phase = "AWAITING_APPROVAL"
                    self._emit("请补充需求。" if spec["question"] else "请核对 Spec。")
                else:
                    # Keep ownership across exceptional unlock/relock. The old
                    # revision must not accept Stop after the final checkpoint.
                    if stage == "EXECUTING":
                        self._check_approval()
                        if self.cancel.uncertain and not (
                            self.runtime and not self.iteration and self.cancel.can_publish
                        ):
                            raise ExitUnconfirmed("无法确认预览准备已退出，请保留现场。")
                    self._publishing = True
                    # Save the complete selected source, not just the subset edited this turn.
                    previous = None
                    if self.realtime and self.iteration and undo is None:
                        previous = PreviewSnapshot(source, self.applied, self.diff, self.iteration)
                    if self.runtime:
                        if not self.iteration:
                            monitor = threading.Thread(
                                target=self._watch, args=(self.runtime,), daemon=True
                            )
                            monitor.start()
                            self.monitor = monitor
                        self.diff = self.task.apply(changes, publish=self.runtime.publish)
                    else:
                        self.diff = self.task.apply(changes)
                    self.preview = preview
                    self.snapshot = previous
                    if undo is not None:
                        if self.diff != undo.diff:
                            self.keep = True
                            raise LabError("回滚结果与上版 Diff 不符，请保留现场。")
                        self.restored = True
                        self.spec, self.previous = undo.spec, None
                        self.transcript = ""
                    self.applied = self.spec
                    self.iteration = undo.iteration if undo is not None else self.iteration + 1
                    self.phase = "PREVIEW_ALIGN"
                    self._emit(f"第 {self.iteration} 版已准备好，请核对累计改动。")
                self._complete(stage, usage)
        except Exception as exc:  # noqa: BLE001 - terminal state must reach the UI even after CLI failure
            with self.lock:
                if local and not self.lost and not self._offline() and not self.keep:
                    # No repository operation or preview was started. Preserve the last card.
                    self.phase = proposal[1]
                    self.error = ("已停止本机整理。" if self.cancel.is_set()
                                  else "本机整理失败，请核对记录后重试。")
                    self._emit(self.error)
                    self._complete(stage, usage)
                    return
                if self.api_entry and self.runtime:
                    try:
                        self.runtime.abort_pending()
                    except Exception:  # noqa: BLE001 - unconfirmed retirement must freeze the task
                        self.keep = True
                if self.task and not self.task.started:
                    # An invalid selection failed before creating anything on disk.
                    self.task = None
                    if stage == "EXECUTING":
                        self._approval.task = None
                self.keep = (
                    self.keep
                    or isinstance(exc, ExitUnconfirmed)
                    or (self.task is not None and not self.task.can_discard)
                )
                # Retire an unpublished first server before proving the task is disposable.
                retire_first = stage == "EXECUTING" and not self.iteration
                if retire_first:
                    self._retire_preview()
                if stage == "EXECUTING":
                    self.proposal = None
                    self.keep = self.keep or self.cancel.uncertain
                    if not self.keep:
                        try:
                            self._check_approval(files=True)
                        except Exception:  # noqa: BLE001 - ownership must be proven before recovery
                            self.keep = True
                            exc = LabError("无法核对编码任务，请保留并检查任务目录。")
                if stage == "RUNNING_PREVIEW" and self.iteration and not self.keep and not self._offline():
                    # Preparation and candidate retirement can both outlive
                    # our last ownership check. Verify V before offering any action.
                    try:
                        self._current()
                    except Exception:  # noqa: BLE001 - unverified ownership freezes recovery
                        self.keep = True
                        exc = LabError("无法核对上次预览，请保留并检查任务目录。")
                if self._offline():
                    self._service_lost()
                elif not retire_first and (self.keep or not self.iteration):
                    self._retire_preview()
                if self.lost:
                    self._complete(stage, usage)
                    return
                if not self.keep and not self._publishing and (
                    isinstance(exc, Cancelled) or self.cancel.is_set()
                ):
                    self.phase = "CANCELLED"
                    self._emit("任务已停止。")
                else:
                    self.phase = "FAILED"
                    self.error = (
                        str(exc) if isinstance(exc, LabError) else "任务失败，请核对项目和模型状态。"
                    )
                    self._emit(self.error)
                self._complete(stage, usage)

    def _offline(self):
        return bool(self.iteration and self.runtime and not self.runtime.running)

    def _stop_preview(self, *, require_live=False):
        if require_live and self.vite and not (self.runtime and self.runtime.url):
            raise LabError("预览已停止。")
        if self.runtime:
            self.runtime.close()
            self.runtime = None

    def _retire_preview(self):
        try:
            self._stop_preview()
        except Exception:  # noqa: BLE001 - An unconfirmed exit must not permit another Git action.
            self.keep = True
            # If only dependency unlink failed, preserve the unverified link. Closing the
            # lab later must not retry a filesystem mutation on this frozen task.
            if self.runtime and self.runtime.proc is None and self.runtime.home is None:
                self.runtime = None

    def _service_lost(self):
        # No running worker may publish or restore an earlier card after this point.
        self.lost = True
        self.proposal = None
        self._retire_preview()
        if not self.keep:
            try:
                self._current()
            except Exception:  # noqa: BLE001 - Preserve the worktree on any verification failure.
                self.keep = True
        self.phase = "FAILED"
        self.error = (
            "Vite 已退出，已冻结任务，请保留现场。"
            if self.keep
            else "Vite 已退出，请检查工作区或丢弃任务。"
        )
        self._emit(self.error)

    def _interrupt(self):
        if isinstance(self.cancel, Execution):
            self.cancel.cancel_without_stop()
        else:
            self.cancel.set()

    def _watch(self, runtime):
        # A stale monitor can never act on a replacement task. Reads of /state are passive.
        while not self.closing.wait(0.15):
            with self.lock:
                if self.runtime is not runtime or self.keep or self.closing.is_set():
                    return
                if runtime.running:
                    continue
                self._interrupt()
                if self.phase in RUNNING or self.phase == "STOPPING":
                    return  # The worker rechecks service health before publication and on failure.
                self._service_lost()
                self.revision += 1
                return

    def _complete(self, stage, usage):
        if stage == "EXECUTING":
            if threading.current_thread() is not self.worker or self.cancel.sealed:
                return
            usage = self.cancel.seal(fallback=usage)
            if self.phase in ("AWAITING_RUN", "PREVIEW_ALIGN"):
                self._approval = None
        self._publishing = False
        self.elapsed = self._elapsed()
        self.started = None
        self.usage.append({"stage": stage, "elapsed_ms": self.elapsed, "tokens": usage})
        self.revision += 1

    def close(self):
        # Closing the service is never consent to remove a real branch or worktree.
        with self.lock:
            self.proposal = None
            self.closing.set()
            self._interrupt()
            worker = self.worker
        if worker:
            worker.join()
        if self.monitor:
            self.monitor.join()
        with self.lock:
            self.snapshot = None
            if getattr(self.runtime, "exit_unconfirmed", False) is not True:
                self._stop_preview()
