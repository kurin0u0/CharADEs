"""#111 A: exercise unchanged loopback routes with synthetic inputs, no browser or model."""

import json
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import preview_recall
import test_realtime_recall as recall_http
import test_voice_session as voice
from natural_speech_cases import CASES
from project import ProjectLab
from project_git import git
from project_server import ProjectServer
from test_project_http import ProjectHTTPFixture


class DefaultGate(ProjectHTTPFixture):
    def test_default_project_rejects_every_delta_request(self):
        def snapshot():
            state = json.loads(self.request("/state")[1])
            self.assertNotIn("preview_delta", state)
            self.assertNotIn("adopt_delta", state["actions"])
            return state, git(self.repo, "rev-parse", "HEAD"), git(self.repo, "status", "--porcelain")

        original = snapshot()
        session = "a" * 48
        base = {"revision": self.lab.revision}
        active = dict(base, session=session)
        for name, data in (
            ("prepare", base),
            ("mounted", dict(active, mount="b" * 32)),
            ("open", dict(active, mount="b" * 32)),
            ("live", active),
            ("target", dict(active, target_ref="c" * 48)),
            ("close", {"session": session}),
        ):
            with self.subTest(route=name):
                self.request("/preview-delta/" + name, json.dumps(data), status=403)
        self.request("/preview-delta/turn", bytes(2), status=403, **{
            "Content-Type": "application/octet-stream", "X-Lab-Session": session,
            "X-Lab-Delta-Region": "none", "X-Lab-Width": "0", "X-Lab-Height": "0",
        })
        self.action("adopt_delta", status=409, session=session, draft_ref="d" * 48)
        self.assertEqual(snapshot(), original)
        self.assertIsNone(self.lab.task)
        for hook in (self.decode, self.draft, self.edit):
            hook.assert_not_called()


class ReadOnly(unittest.TestCase):
    # Borrow the synthetic PREVIEW_ALIGN fixture without inheriting its other tests.
    setUp = recall_http.RecallHTTP.setUp
    request = ProjectHTTPFixture.request
    post = recall_http.RecallHTTP.post
    grant = recall_http.RecallHTTP.grant
    speak = recall_http.RecallHTTP.speak

    def test_recall_matrix_function_and_http(self):
        edits = (
            "把刚才那条提示改成深蓝色，别动其他提示",
            "把刚才那个提示改成红色，别动其他提示",
            "刚才那个提示改成红色",
        )
        approvals = ("确认编码", "确认提交")
        rows = [
            (text, region, preview_recall.OTHER)
            for text in edits + approvals
            for region in ("top", "middle", "bottom", "none", "multiple")
        ] + [
            ("刚才那个提示", "none", preview_recall.UNCLEAR),
            ("刚才那个提示", "multiple", preview_recall.MULTIPLE),
        ]
        sid = self.grant()
        for number, (text, region, expected) in enumerate(rows, 1):
            with self.subTest(text=text, region=region):
                frame = (1, 1, b"rgb") if region in preview_recall.REGIONS else None
                self.assertEqual(preview_recall.answer(
                    self.model, object(), text, region, frame, 2, lambda: None,
                ), expected)
                self.decode.return_value = text
                events = self.speak(sid, number, region, frame=frame is not None)
                if text in approvals:
                    self.assertEqual(events, [{"control": "ignored"}])
                else:
                    self.assertEqual(events, [
                        {"heard": text, "phase": "PREVIEW_ALIGN", "iteration": 2},
                        {"delta": expected}, {"done": True, "tokens": None},
                    ])
                self.assertFalse(self.room.history)
                self.assertIsNone(self.room.pending)
                self.assertIsNone(self.room.approval)
        self.post("close", session=sid)
        self.assertEqual(self.decode.call_count, 27)
        self.assertEqual((self.lab.phase, self.lab.revision), ("PREVIEW_ALIGN", 12))
        for hook in (self.model, self.lab.action, self.captions, self.relisten):
            hook.assert_not_called()


def final_pcm(seconds):
    """Post-VAD PCM16LE. Each 20 ms window is distinct except 60 ms valleys at 9/18 s."""
    return b"".join(
        (0 if abs(i - 450) <= 1 or abs(i - 900) <= 1 else i + 1).to_bytes(2, "little") * 320
        for i in range(50 * seconds)
    )


def fragments(text, count):
    if count == 1:
        return [text]
    # Both D6 objects 搜索框 / 输入框 straddle a real decode boundary.
    split = text.index("框" if "框" in text else "红")
    prefix = [text[:split]] if count == 2 else [text[:3], text[3:split]]
    return prefix + [text[split:]]


class LongUtterance(unittest.TestCase):
    grant = voice.VoiceSessions.grant
    turn = voice.VoiceSessions.turn
    action = ProjectHTTPFixture.action

    def request(self, path, *args, **kwargs):
        self.paths.append(path)
        return ProjectHTTPFixture.request(self, path, *args, **kwargs)

    def test_z6_original_long_utterances(self):
        pairs = {key: (first, second) for key, first, second, _ in CASES}
        for seconds in (13, 25):
            for key in ("S1", "D6"):
                for notes in (False, True):
                    with self.subTest(seconds=seconds, case=key, notes=notes):
                        self.exercise(seconds, key == "D6", notes, *pairs[key])

    def exercise(self, seconds, conflict, notes, first, second):
        pcm = final_pcm(seconds)
        self.assertEqual(len(pcm) // 2, {13: 208000, 25: 400000}[seconds])
        lengths = ([13], [9, 4]) if seconds == 13 else ([18, 7], [9, 9, 7])
        primary = Mock(side_effect=fragments(first, len(lengths[0])))
        secondary = Mock(side_effect=fragments(second, len(lengths[1])))
        model = Mock(return_value=["好"])
        model.clarify.return_value = None, "收到", None
        project = SimpleNamespace(root="fixture", base="main", files=["form.tsx"], vite=".")
        self.lab = lab = ProjectLab(project, realtime="local")
        self.paths = []
        with ProjectServer(
            lab, primary, model, captions=lambda: lambda audio: "字幕", relisten=secondary,
        ) as server:
            self.server = server
            thread = threading.Thread(target=server.serve_forever, args=(0.01,))
            thread.start()
            try:
                if notes:
                    self.action("select", file="form.tsx")
                revision = lab.revision
                self.paths.clear()
                with patch.object(lab, "action", wraps=lab.action) as dispatched:
                    self.check_turn(pcm, first, second, len(lengths[1]), notes, conflict)
                if notes and not conflict:
                    dispatched.assert_called_once_with({
                        "action": "clarify", "revision": revision, "notes": [second],
                    })
                    model.clarify.assert_called_once()
                    self.assertEqual(model.clarify.call_args.args[:3], ([second], None, "form.tsx"))
                    self.assertEqual(lab.revision, revision + 2)
                else:
                    dispatched.assert_not_called()
                    model.clarify.assert_not_called()
                    self.assertEqual(lab.revision, revision)
                model.draft.assert_not_called()
                if notes or conflict:
                    model.assert_not_called()
                else:
                    model.assert_called_once()
                    self.assertEqual(model.call_args.kwargs["text"], second)
                self.assertEqual(lab.selected, ["form.tsx"] if notes else [])
                self.assertEqual((lab.phase, lab.spec, lab.task, lab._approval), ("IDLE", None, None, None))
                self.assertIsNone(server.room.sid)
                self.assertTrue(server.room.relisten.slot.acquire(timeout=2))
                server.room.relisten.slot.release()
            finally:
                server.shutdown()
                thread.join()
                lab.close()
        for decoder, expected in zip((primary, secondary), lengths):
            parts = [call.args[0] for call in decoder.call_args_list]
            self.assertEqual(list(map(len, parts)), [size * 32000 for size in expected])
            self.assertTrue(b"".join(parts) == pcm, "segment overlap, byte change or truncation")

    def check_turn(self, pcm, first, second, segments, notes, conflict):
        room = self.server.room
        sid = self.grant()
        headers = {"X-Lab-Notes": "1", "X-Lab-Prefer-ASR": "1"} if notes else {"X-Lab-ASR-Chat": "1"}
        heard, *reply, done = self.turn(sid, audio=pcm, **headers)
        self.assertEqual(heard, {"heard": first, "phase": "IDLE", "iteration": 0})
        expected = {"done": True, "tokens": None, "asr_segments": segments, "asr_match": False}
        if notes:
            expected["relisten"] = {"decision": "repeat" if conflict else "use", "text": second}
        else:
            expected["asr_check"] = second
        if conflict:
            expected["asr_notice"] = "conflict"
        self.assertEqual(done, expected)
        self.assertEqual(reply, [] if notes or conflict else [{"delta": "好"}])
        self.assertEqual(room.history, [] if notes or conflict else [(second, "好")])
        self.assertIsNone(room.pending)
        self.assertIsNone(room.approval)
        paths = ["/realtime/open", "/realtime/turn"]
        # Stand in for the single-note client only. The returned text goes through
        # the real /action, ProjectLab worker and clarifier, never a direct call.
        if notes and done["relisten"]["decision"] == "use":
            self.action("clarify", notes=[done["relisten"]["text"]])
            self.lab.worker.join(5)
            self.assertFalse(self.lab.worker.is_alive())
            paths.append("/action")
        self.request("/realtime/close", json.dumps({"session": sid}))
        self.assertEqual(self.paths, paths + ["/realtime/close"])


if __name__ == "__main__":
    unittest.main()
