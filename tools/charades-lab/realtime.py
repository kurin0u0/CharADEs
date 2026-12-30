"""A short-lived, interruptible voice conversation. All model outputs are advisory."""

import json
import re
import secrets
import threading
import time

import acoustic
import preview_recall
import spoken_quantity
import voice_approval
from provider import Cancelled, LabError
from serve import unique_fields
from streaming_asr import MAX_PCM, finalize
from visual import encode_png

SHORT_PCM = 8 * 16000 * 2
RECALL_PCM = 12 * 16000 * 2
# 60 s of local speech plus 60 pre-roll and 8 tail windows of 20 ms.
LOCAL_PCM = (60 * 50 + 60 + 8) * 640

PHASES = {
    "IDLE": "等待口述",
    "PREVIEW_ALIGN": "正在预览",
    "AWAITING_APPROVAL": "等待核对需求",
    "TRANSCRIBED": "等待核对转写",
    "SPEC_DRAFTING": "正在整理需求",
    "EXECUTING": "正在编码",
    "AWAITING_RUN": "等待核对候选",
    "RUNNING_PREVIEW": "正在准备预览",
    "STOPPING": "正在停止",
    "CANCELLED": "后台任务已停止",
    "FAILED": "后台任务失败",
}
CONTROLS = {
    "stop": {
        "先停下",
        "停止编码",
        "停止任务",
        "停止后台任务",
        "停止生成代码",
        "取消编码",
    },
    "rollback": {"回滚", "回退一版", "回到上一版", "撤销本轮修改"},
    "end": {"结束对话", "停止对话", "退出对话", "停止聆听"},
    "status": {"现在什么进度", "进度如何", "现在进度如何", "现在到哪了"},
}


def review_only(text):
    """An acknowledgement of reading the card is never approval or a new edit."""
    compact = re.sub(r"[\s，。！？,.!?]", "", text)
    # SenseVoice can drop the first syllable of 核对了 or substitute a
    # homophone. Only ignore complete utterances, never rewrite commands.
    if compact in {"对了", "喝对了", "核对核对", "确认确认"}:
        return True
    return bool(re.fullmatch(
        r"我?(?:已|已经)?核对(?:一下|完|好)?了?(?:这份方案|方案|spec)?",
        compact, re.IGNORECASE,
    ))


def note_command(text):
    if voice_approval.reserved(text):
        return "ignored"
    phrase = re.sub(r"[\s，。！？,.!?]", "", text)
    # SenseVoice can render the identical spoken syllables 一下 as 以下.
    if phrase in {"整理一下方案", "整理以下方案"}:
        return "organize"
    if phrase.removeprefix("请") in {
        "批准", "批准执行", "批准修改", "确认", "开干", "确认执行", "提交", "提交代码", "确认提交", "运行候选",
    }:
        return "ignored"
    return command(text)


def command(text):
    phrase = re.sub(r"[\s，。！？,.!?]", "", text).removeprefix("请")
    return next((key for key, words in CONTROLS.items() if phrase in words), "")


class Turn:
    def __init__(self, number):
        self.number = number
        self.lock = threading.Lock()
        self.cancelled = threading.Event()
        self.callback = self.usage = None

    def interrupt(self, callback):
        with self.lock:
            if not self.cancelled.is_set():
                self.callback = callback
                return
        callback()

    def cancel(self):
        with self.lock:
            self.cancelled.set()
            callback, self.callback = self.callback, None
        if callback:
            callback()


class Room:
    """Own one browser grant. No decoding, model or socket I/O under the project lock."""

    def __init__(self, lab, decode, model, *, captions=None, relisten=None):
        self.relisten = acoustic.Listener(relisten) if relisten is not None else None
        self.lab, self.decode, self.model = lab, decode, model
        self.lock = threading.RLock()
        self.timer = self.turn = self.sid = self.task = self.scope = None
        self.recall = False
        self.hands_free = False
        self.approval = None
        self.pending = None
        self.history = []
        self.shutdown = False
        self.captions = captions
        self.clear_reply = getattr(lab, "clear_clarification", None)
        self.caption_lock = threading.Lock()
        self.caption_number = 0
        self.feed = None

    def snapshot(self, revision=None, *, audio_only=False, asr_check=False, recall=False):
        lab = self.lab
        with lab.lock:
            if (
                not lab.realtime
                or lab.keep
                or lab.lost
                or lab.closing.is_set()
                or lab.phase not in PHASES
                or (revision is not None and revision != lab.revision)
            ):
                raise LabError("当前预览或版本已失效。")
            if asr_check and (not audio_only or lab.phase != "IDLE" or lab.selected):
                raise LabError("试用复听需要空闲且未选文件。")
            if recall and (audio_only or lab.realtime != "local" or lab.phase != "PREVIEW_ALIGN"):
                raise LabError("只读回看需要稳定的本机预览。")
            if audio_only:
                if lab.realtime != "local" or not lab.voice_scope:
                    raise LabError("仅本机支持纯语音。")
                # Audio-only grants have no bound task. The selection survives
                # first worktree creation, but resets rotate its scope.
                return None, lab.voice_scope, lab.phase, lab.iteration
            url = lab.runtime.url if lab.runtime else ""
            if lab.phase == "IDLE" or not lab.iteration or not lab.task or not url:
                raise LabError("预览未就绪。")
            # HMR retains the URL and undo reuses an iteration. Only a recall
            # grant pins both counters, so ordinary speech can still span edits.
            scope = (url, lab.revision, lab.iteration) if recall else url
            return lab.task, scope, lab.phase, lab.iteration

    def invalidate(self):
        # Do not nest the project and room locks or revoke a newer grant.
        with self.lock:
            if not self.sid:
                return
            sid, task, scope, deadline, recall = self.sid, self.task, self.scope, self.deadline, self.recall
        try:
            current, key, _, _ = self.snapshot(audio_only=task is None, recall=recall)
            if task is current and scope == key and time.monotonic() < deadline:
                return
        except LabError:
            pass
        self.close(sid)

    def open(self, revision, provider, audio_only=False, hands_free=False, recall=False):
        if hands_free and not (audio_only and self.captions and getattr(self.lab, "hands_free", False)):
            raise LabError("未启用纯语音审批。")
        if provider != self.lab.realtime:
            raise LabError("服务不匹配。")
        self.invalidate()
        task, scope, _, _ = self.snapshot(revision, audio_only=audio_only, recall=recall)
        with self.lock:
            if self.shutdown or self.sid:
                raise LabError("已有实时对话，请先结束。")
            if self.clear_reply and not recall:
                self.clear_reply()
            self.recall = recall
            self.hands_free = hands_free
            self.approval = None
            self.task, self.scope = task, scope
            self.sid = sid = secrets.token_hex(24)
            self.deadline = time.monotonic() + 300
            self.caption_number = self.last = 0
            self.feed = None
            self.timer = threading.Timer(300, self.close, (self.sid,))
            self.timer.daemon = True
            self.timer.start()
        # A reset could have completed between snapshot and installation.
        self.invalidate()
        with self.lock:
            if self.sid != sid:
                raise LabError("会话已失效。")
            return sid

    def close(self, sid=None):
        with self.lock:
            if sid is None:
                self.shutdown = True
            elif sid != self.sid:
                return
            if self.clear_reply and not self.recall:
                self.clear_reply()
            if self.timer:
                self.timer.cancel()
            active = self.turn
            self.timer = self.sid = self.task = self.scope = self.turn = None
            self.feed = None
            self.recall = False
            self.hands_free = False
            self.approval = None
            self.pending = None
            self.history.clear()
        if active:
            active.cancel()

    def cancel(self, sid, number):
        with self.lock:
            if self.sid != sid:
                return
            # Cancellation may beat the corresponding request to the server.
            self.last = max(self.last, number)
            if self.approval and self.approval.turn <= number:
                self.approval = None
            if self.pending and self.pending[0] <= number:
                self.pending = None
            if number >= self.caption_number:
                self.feed = None
            if not self.turn or self.turn.number > number:
                return
            active, self.turn = self.turn, None
        active.cancel()

    def caption(self, sid, number, index, pcm):
        """A best-effort side channel. Final ASR and close never wait for it."""
        if not self.captions or self.lab.realtime != "local" or not self.caption_lock.acquire(False):
            raise LabError("字幕暂不可用。")
        try:
            self.invalidate()
            with self.lock:
                if self.recall or sid != self.sid or number <= self.last or number < self.caption_number:
                    raise LabError("字幕已失效。")
                if number > self.caption_number:
                    if index != 1:
                        raise LabError("首包缺失。")
                    self.caption_number = number
                    if self.approval and self.approval.proof:
                        self.approval = None
                    self.feed = None
                    self.chunk = self.received = 0
                if index != self.chunk + 1 or self.received + len(pcm) > MAX_PCM:
                    raise LabError("字幕顺序或长度无效。")
                self.chunk = index
                self.received += len(pcm)
                feed, self.feed = self.feed, None
            if index == 1:
                feed = self.captions()
            if feed is None:
                raise LabError("字幕已中断。")
            text = feed(pcm)
            self.invalidate()
            with self.lock:
                if sid != self.sid or number <= self.last:
                    raise LabError("字幕已取消。")
                self.feed = feed
                return text[:1500]
        except Exception as exc:  # Keep recognition errors private.
            raise LabError("临时字幕不可用。") from exc
        finally:
            self.caption_lock.release()

    def begin(self, sid, number, revision, *, has_frame=False, voice=False, asr_check=False,
              chat=False, answer=None, prefer=False, partial=False, recall=None):
        with self.lock:
            if not self.sid or self.sid != sid or self.recall != (recall is not None):
                raise LabError("会话已失效。")
            audio_only = self.task is None
        if audio_only and has_frame:
            raise LabError("纯语音会话不能附带画面。")
        task, scope, phase, version = self.snapshot(
            revision, audio_only=audio_only, asr_check=asr_check or chat, recall=recall is not None,
        )
        binding = None
        if asr_check or chat or prefer:
            with self.lab.lock:
                binding = (revision, phase, tuple(self.lab.selected), chat)
        with self.lock:
            if (
                not self.sid
                or self.sid != sid
                or self.task is not task
                or self.scope != scope
                or (voice and not self.hands_free)
                or ((asr_check or chat) and self.hands_free)
                or time.monotonic() >= self.deadline
                or number <= self.last
                or number < self.caption_number
            ):
                raise LabError("本轮对话已失效。")
            if answer is not None and (not self.pending or self.pending[:2] != (answer, binding)):
                raise LabError("补答已失效，未采用这次口述。")
            if self.pending and answer is None and not partial:
                _, (old_revision, old_phase, files, _), _ = self.pending
                same = (old_revision, old_phase) == (revision, phase)
                if voice or (same and (not binding or files == binding[2])):
                    raise LabError("请先补答或丢弃待补条件。")
            self.feed = None
            previous = self.turn
            self.turn = turn = Turn(number)
            # Each accepted turn spends the previous opportunity even if
            # ASR fails, is interrupted, or yields a non-command.
            turn.voice = voice
            turn.recall = recall
            turn.asr_check, turn.chat, turn.binding = asr_check, chat, binding
            turn.gap = self.pending[2] if answer is not None else None
            self.pending = None
            turn.revision = revision
            turn.challenge = self.approval
            self.approval = None
            self.last = number
            history = list(self.history)
        if previous:
            previous.cancel()
        return turn, phase, version, history

    def check(self, turn):
        with self.lock:
            if self.turn is not turn:
                raise Cancelled()
            audio_only = self.task is None
        task, scope, _, _ = self.snapshot(audio_only=audio_only, recall=turn.recall is not None)
        if turn.binding:
            with self.lab.lock:
                lab = self.lab
                if turn.binding != (lab.revision, lab.phase, tuple(lab.selected), turn.chat):
                    raise Cancelled()
        with self.lock:
            if (
                self.turn is not turn
                or self.task is not task
                or self.scope != scope
                or turn.cancelled.is_set()
                or time.monotonic() >= self.deadline
            ):
                raise Cancelled()

    def _approval_event(self, turn, text):
        parsed = voice_approval.parse(text)
        ignored = {"control": "ignored"}
        if not turn.voice or not parsed:
            return ignored
        action, digits = parsed
        # Project before room, without I/O in the critical section. A
        # revision may advance while decoding the same open microphone.
        with self.lab.lock:
            if self.lab.revision != turn.revision or not voice_approval.available(self.lab, action):
                return ignored
            with self.lock:
                now = time.monotonic()
                if (not self.hands_free or self.turn is not turn or self.scope != self.lab.voice_scope
                        or turn.cancelled.is_set() or self.caption_number > turn.number or now >= self.deadline):
                    return ignored
                binding = self.sid, self.scope, turn.revision, action, turn.number, now
                if not digits:
                    self.approval = voice_approval.Approval.challenge(*binding)
                    return {"control": "challenge", "action": action, "code": self.approval.code}
                if turn.challenge:
                    self.approval = turn.challenge.confirm(*binding, digits)
                    if self.approval:
                        return {"control": "confirmed", "action": action, "proof": self.approval.proof}
        return ignored

    def confirm(self, session, revision, turn, action, proof):
        # Consume once, before dispatch, including on an uncertain result.
        # Never hold the room lock while executing a project action.
        with self.lab.lock:
            with self.lock:
                if not self.hands_free or session != self.sid:
                    raise LabError("会话已失效。")
                grant, self.approval = self.approval, None
                now = time.monotonic()
                if (not grant or not grant.proof or not secrets.compare_digest(grant.proof, proof)
                        or self.last != turn or self.caption_number > turn or now >= self.deadline
                        or not grant.matches(session, self.lab.voice_scope, revision, action, turn, now)):
                    raise LabError("语音确认已失效。")
            if revision != self.lab.revision or not voice_approval.available(self.lab, action):
                raise LabError("请核对当前版本。")
            return self.lab.action({"action": action, "revision": revision})

    def _ask(self, turn, gap, event):
        self.check(turn)
        with self.lock:
            if self.turn is not turn or turn.cancelled.is_set():
                raise Cancelled()
            self.pending = turn.number, turn.binding, gap
        event.update(asr_question=gap.question, asr_turn=turn.number)
        return event, None

    def _note_result(self, turn, pcm, text, prefer):
        """Keep heard separate from anything eligible for downstream understanding."""
        event = {"done": True, "tokens": None}
        if self.relisten is None or turn.challenge or self.lab.realtime != "local":
            return event, text
        self.check(turn)
        with self.lab.lock:
            if self.lab.revision != turn.revision:
                raise Cancelled()
            selected = tuple(self.lab.selected)
        if not selected and not (turn.asr_check or turn.chat):
            return event, text
        segmented = turn.asr_check or turn.chat or prefer
        second = self.relisten.read(pcm, text, turn.cancelled, long=segmented)
        self.check(turn)
        with self.lab.lock:
            if self.lab.revision != turn.revision or tuple(self.lab.selected) != selected:
                raise Cancelled()
        if second is None:
            if turn.gap:
                event["asr_notice"] = "unavailable"
                return event, None
            return event, text
        if len(pcm) > acoustic.MAX_AUDIO:
            event["asr_segments"] = sum(1 for _ in acoustic.segments(pcm))
        if turn.asr_check or turn.chat:
            event["asr_check"] = second
        if turn.asr_check:
            return event, None
        if prefer or turn.chat:
            event["asr_match"] = text == second
        if turn.gap:
            status, resolved = turn.gap.complete(text, second)
            if status == "retry":
                return self._ask(turn, turn.gap, event)
            if status != "resolved":
                event["asr_notice"] = status
                return event, None
            event["asr_resolved"] = resolved
            return event, resolved
        suggestion = acoustic.decide(text, second, prefer=prefer or turn.chat)
        if prefer or turn.chat:
            disputed = suggestion and suggestion["decision"] == "repeat"
            if disputed or spoken_quantity.changed_target(text, second):
                if gap := spoken_quantity.dispute(text, second):
                    return self._ask(turn, gap, event)
                if (
                    spoken_quantity.same_value(text, second)
                    or spoken_quantity.neutral_difference(text, second)
                ):
                    return event, text
                event["asr_notice"] = "conflict"
                if prefer:
                    event["relisten"] = {"decision": "repeat", "text": second}
                return event, None
        if suggestion:
            if turn.chat:
                return event, second
            event["relisten"] = suggestion
        return event, text

    def _recall(self, turn, text, frame, version, send):
        def emit(event):
            self.check(turn)
            send(event)

        # Reject controls before echoing any transcript. Neither the model
        # nor the selected pixels can produce an action or a project note.
        if command(text) == "end":
            emit({"control": "end"})
            return
        if acoustic.excluded(text):
            emit({"control": "ignored"})
            return
        emit({"heard": text, "phase": "PREVIEW_ALIGN", "iteration": version})
        reply = preview_recall.answer(
            self.model, turn, text, turn.recall, frame, version, lambda: self.check(turn),
        )
        emit({"delta": reply})
        emit({"done": True, "tokens": turn.usage})

    def stream(self, context, pcm, frame, send, *, partial=False, notes=False, prefer=False):
        turn, phase, version, history = context
        long = turn.binding and len(pcm) > acoustic.MAX_AUDIO
        limit = threading.Timer(75 if long else 25, turn.cancel)
        limit.daemon = True
        limit.start()
        try:
            self.check(turn)
            maximum = 1500 if self.captions and turn.recall is None else 500
            if self.captions:
                text = finalize(pcm, self.decode, lambda: self.check(turn))
            else:
                text = self.decode(pcm).strip()
            self.check(turn)
            if partial:
                # An incomplete utterance never reaches commands, history or the model.
                send({"partial": text if len(text) <= maximum and text.isprintable() else ""})
                return
            if not text or len(text) > maximum or not text.isprintable():
                send({"control": "unclear"})
                return
            if turn.recall is not None:
                self._recall(turn, text, frame, version, send)
                return
            # A new microphone grant may be plain chat even with a reviewed
            # Spec. Don't let the dialogue model answer or echo an approval.
            if not notes and getattr(self.lab, "hands_free", False) and voice_approval.reserved(text):
                send({"control": "ignored"})
                return
            control = note_command(text) if notes else command(text)
            if control and len(pcm) > SHORT_PCM:
                # ASR may collapse a long sentence to a single command.
                send({"control": "unclear"})
                return
            isolated = turn.asr_check or turn.chat or (turn.gap and control != "stop")
            if isolated and control != "end" and acoustic.excluded(text):
                send({"control": "ignored"})
                return
            if notes and voice_approval.reserved(text):
                send(self._approval_event(turn, text))
                return
            if turn.challenge and voice_approval.looks_like_code(text):
                send({"control": "ignored"})
                return
            if notes and self.hands_free and (control == "ignored" or review_only(text)):
                # begin() already spent any challenge. Do not feed a repeated
                # acknowledgement to the notes queue or the echo detector.
                send({"control": "ignored"})
                return
            send({"heard": text, "phase": phase, "iteration": version})
            if control:
                send({"control": control, "status": PHASES[phase]})
                return
            event = {}
            if notes or turn.chat:
                event, text = self._note_result(turn, pcm, text, prefer)
                self.check(turn)
                if notes or not text:
                    send(event)
                    return
            image = encode_png(frame) if frame else None
            self.check(turn)
            reply = ""
            for delta in self.model(
                turn,
                text=text,
                audio=pcm,
                image=image,
                history=history,
                phase=phase,
                iteration=version,
            ):
                self.check(turn)
                if not isinstance(delta, str) or len(reply) + len(delta) > 3000:
                    raise ValueError
                if delta:
                    reply += delta
                    send({"delta": delta})
            self.check(turn)
            if not reply.strip():
                raise ValueError
            with self.lock:
                if self.turn is not turn or turn.cancelled.is_set():
                    raise Cancelled()
                self.history = (history + [(text[:320], reply[:400])])[-3:]
            send({**event, "done": True, "tokens": turn.usage})
        finally:
            limit.cancel()
            with self.lock:
                if self.turn is turn:
                    self.turn = None
            turn.cancel()


def _number(n):
    return type(n) is int and 0 < n < 10**16


def _sid(s):
    return isinstance(s, str) and bool(re.fullmatch("[0-9a-f]{48}", s))


def _recall_header(headers, width, height):
    if "X-Lab-Recall" not in headers:
        return None
    (kind,) = headers.get_all("X-Lab-Recall")
    # Keep this opt-in path closed to notes, approvals, partial audio,
    # caption chunks, ASR flags and future extensions of normal turns.
    allowed = {"x-lab-" + name for name in ("token", "session", "revision", "turn", "width", "height", "recall")}
    if (
        any(name.lower().startswith("x-lab-") and name.lower() not in allowed for name in headers)
        or kind not in (*preview_recall.REGIONS, "none", "multiple")
        or (kind in preview_recall.REGIONS) != bool(width)
        or max(width, height) > preview_recall.MAX_EDGE
    ):
        raise ValueError
    return kind


def handle(handler):
    """Same origin loopback only. A turn is PCM followed by tightly packed RGB."""
    room = handler.server.room
    op = handler.path.removeprefix("/realtime/")
    mime = "application/octet-stream" if op in {"caption", "turn"} else "application/json"
    if not room or not handler.valid_write(mime):
        return handler.reply(403, {"error": "未授权。"})
    try:
        if "Content-Encoding" in handler.headers or (op != "turn" and "X-Lab-Recall" in handler.headers):
            raise ValueError
        if op == "caption":
            (sid,) = handler.headers.get_all("X-Lab-Session", [])
            number, index = handler._number("X-Lab-Turn"), handler._number("X-Lab-Chunk")
            if not _sid(sid) or not number or not index:
                raise ValueError
            pcm = handler.body(64000)
            if len(pcm) % 2:
                raise ValueError
            text = room.caption(sid, number, index, pcm)
            return handler.reply(200, {"caption": text})
        if op == "turn":
            (sid,) = handler.headers.get_all("X-Lab-Session", [])
            number, revision, width, height = (
                handler._number("X-Lab-" + key)
                for key in ("Turn", "Revision", "Width", "Height")
            )
            if (
                not _sid(sid)
                or not number
                or not revision
                or max(width, height) > 640
                or bool(width) != bool(height)
            ):
                raise ValueError
            size = width * height * 3
            recall = _recall_header(handler.headers, width, height)
            local = room.lab.realtime == "local"
            flags = handler.headers.get_all("X-Lab-Partial", [])
            if flags and (not local or size or flags != ["1"]):
                raise ValueError
            notes = handler.headers.get_all("X-Lab-Notes", [])
            if notes and (not room.captions or not local or size or flags or notes != ["1"]):
                raise ValueError
            prefer = handler.headers.get_all("X-Lab-Prefer-ASR", [])
            if prefer and (not notes or room.relisten is None or prefer != ["1"]):
                raise ValueError
            voice = handler.headers.get_all("X-Lab-Voice", [])
            if voice and (not notes or voice != ["1"]):
                raise ValueError
            check = handler.headers.get_all("X-Lab-ASR-Check", [])
            if check and (check != ["1"] or not notes or room.relisten is None or prefer or voice):
                raise ValueError
            chat = handler.headers.get_all("X-Lab-ASR-Chat", [])
            if chat and (chat != ["1"] or not local or not room.captions or room.relisten is None
                         or notes or flags or size):
                raise ValueError
            answer = None
            if values := handler.headers.get_all("X-Lab-ASR-Answer", []):
                answer = handler._number("X-Lab-ASR-Answer")
                if not _number(answer) or values != [str(answer)] or not (chat or prefer) or voice:
                    raise ValueError
            limit = (MAX_PCM if room.captions else LOCAL_PCM) if local else SHORT_PCM
            if recall is not None:
                limit = RECALL_PCM
            body = handler.body(limit + size)
            n = len(body) - size
            if n <= 0 or n % 2:
                raise ValueError
            frame = (width, height, body[n:]) if size else None
            context = room.begin(sid, number, revision, has_frame=frame is not None,
                                 voice=bool(voice), asr_check=bool(check), chat=bool(chat),
                                 answer=answer, prefer=bool(prefer), partial=bool(flags), recall=recall)
        else:
            data = json.loads(
                handler.body(512).decode(), object_pairs_hook=unique_fields
            )
            if not isinstance(data, dict):
                raise ValueError
            if (
                op == "open"
                and set(data) in ({"revision", "provider"}, {"revision", "provider", "recall"},
                                  {"revision", "provider", "audio_only"},
                                  {"revision", "provider", "audio_only", "hands_free"})
                and data.get("recall", True) is True
                and data.get("hands_free", True) is True
                and data.get("audio_only", True) is True
                and _number(data["revision"])
            ):
                return handler.reply(200, {"session": room.open(**data)})
            if not _sid(data.get("session")):
                raise ValueError
            if op == "confirm":
                if (set(data) != {"session", "revision", "turn", "action", "proof"}
                        or not _number(data["turn"]) or not _number(data["revision"])
                        or not isinstance(data["action"], str) or data["action"] not in voice_approval.PHASES
                        or not _sid(data["proof"])):
                    raise ValueError
                result = room.confirm(**data)
                room.invalidate()
                handler.server.touched = time.monotonic()
                return handler.reply(200, result)
            if (
                op == "cancel"
                and set(data) == {"session", "turn"}
                and _number(data["turn"])
            ):
                room.cancel(data["session"], data["turn"])
            elif op == "close" and set(data) == {"session"}:
                room.close(data["session"])
            else:
                raise ValueError
            return handler.reply(200, {})
    except (ValueError, TimeoutError, RecursionError):
        return handler.reply(400, {"error": "实时请求格式无效。"})
    except LabError:
        return handler.reply(409, {"error": "会话或版本不可用。"})
    handler.server.touched = time.monotonic()
    handler.close_connection = True

    def send(event):
        handler.wfile.write((json.dumps(event) + "\n").encode())
        handler.wfile.flush()

    try:
        handler.send_response(200)
        handler.send_header("Content-Type", "application/x-ndjson")
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("X-Content-Type-Options", "nosniff")
        handler.send_header("Connection", "close")
        handler.end_headers()
        room.stream(context, body[:n], frame, send, partial=bool(flags), notes=bool(notes), prefer=bool(prefer))
    except Exception:  # noqa: BLE001 - do not expose provider errors to the browser
        # Never pass through transport status bodies, local paths or model diagnostics.
        room.cancel(sid, number)
        try:
            send({"error": True})
        except OSError:
            pass
