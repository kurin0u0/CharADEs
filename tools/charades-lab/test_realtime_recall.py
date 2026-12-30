"""Loopback recall protocol tests with synthetic media and no model installation."""

import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock

import preview_recall
from project_server import ProjectServer
from test_project_http import ProjectHTTPFixture
from visual import encode_png


class RecallHTTP(ProjectHTTPFixture):
    def setUp(self):
        self.lab = SimpleNamespace(
            realtime="local", visual=False, dialogue=False, vite=".", hands_free=True,
            lock=threading.RLock(), keep=False, lost=False, closing=threading.Event(),
            task=object(), runtime=SimpleNamespace(url="http://127.0.0.1:48100/"),
            revision=12, iteration=2, phase="PREVIEW_ALIGN", voice_scope="test",
            action=Mock(), clear_clarification=Mock(),
        )
        self.decode = Mock(return_value="刚才那个")
        self.model = Mock(return_value=["日期", "必填"])
        self.captions, self.relisten = Mock(), Mock()
        self.server = self.enterContext(ProjectServer(
            self.lab, self.decode, self.model, captions=self.captions, relisten=self.relisten,
        ))
        self.room = self.server.room
        thread = threading.Thread(target=self.server.serve_forever, args=(0.01,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def post(self, op, status=200, **data):
        return json.loads(self.request("/realtime/" + op, json.dumps(data), status=status)[1])

    def grant(self, status=200, **extra):
        data = {"revision": self.lab.revision, "provider": self.lab.realtime, "recall": True}
        return self.post("open", status, **(data | extra)).get("session")

    def speak(self, sid, number=1, kind="middle", *, frame=True, status=200, pcm=b"00", **extra):
        headers = {
            "X-Lab-Session": sid, "X-Lab-Turn": str(number), "Content-Type": "application/octet-stream",
            "X-Lab-Width": str(int(frame)), "X-Lab-Height": str(int(frame)),
        }
        if kind is not None:
            headers["X-Lab-Recall"] = kind
        body = pcm + (b"rgb" if frame else b"")
        result = self.request("/realtime/turn", body, status=status, **(headers | extra))[1]
        return [json.loads(line) for line in result.splitlines()]

    def test_local_preview_only_and_explicit_open(self):
        for value in (False, None, 1, "true", []):
            self.grant(400, recall=value)
        self.grant(400, audio_only=True)
        self.grant(400, audio_only=True, hands_free=True)
        self.grant(400, hands_free=True)
        self.grant(409, revision=11)
        self.lab.realtime = "openai"
        self.grant(409)
        self.lab.realtime = "local"
        for phase in ("EXECUTING", "AWAITING_RUN", "IDLE", "COMMITTED"):
            self.lab.phase = phase
            self.grant(409)
        self.lab.phase = "PREVIEW_ALIGN"
        self.lab.runtime.url = ""
        self.grant(409)
        self.assertIsNone(self.room.sid)

    def test_grants_do_not_mix_and_captions_are_blocked(self):
        for mode in ({}, {"audio_only": True}):
            sid = self.post("open", revision=12, provider="local", **mode)["session"]
            self.speak(sid, kind="none", frame=False, status=409)
            self.post("close", session=sid)
        sid = self.grant()
        self.speak(sid, kind=None, status=409)
        self.request("/realtime/caption", b"00", status=409, **{
            "X-Lab-Session": sid, "X-Lab-Turn": "1", "X-Lab-Chunk": "1",
            "Content-Type": "application/octet-stream",
        })
        self.post("confirm", 409, session=sid, revision=12, turn=1, action="commit", proof="a" * 48)
        self.captions.assert_not_called()
        self.decode.assert_not_called()
        self.lab.action.assert_not_called()

    def test_strict_headers_and_bounds_before_decode(self):
        sid = self.grant()
        for name in ("Partial", "Notes", "ASR-Check", "ASR-Chat", "Prefer-ASR", "Voice", "ASR-Answer", "Chunk"):
            with self.subTest(name=name):
                self.speak(sid, kind="none", frame=False, status=400, **{"X-Lab-" + name: "1"})
        self.speak(sid, status=400, **{"x-lab-recall": "middle"})
        self.speak(sid, status=400, **{"X-Lab-Width": "481"})
        self.speak(sid, status=400, **{"Content-Length": str(12 * 32000 + 2 + 3)})
        self.speak(sid, status=400, pcm=b"x")
        for kind in ("", "unknown", "top,bottom", "none", "multiple"):
            self.speak(sid, kind=kind, status=400)
        self.speak(sid, frame=False, status=400)
        self.decode.assert_not_called()
        self.speak(sid, pcm=bytes(12 * 32000))
        self.decode.assert_called_once_with(bytes(12 * 32000))
        self.speak(sid, status=409)

    def test_single_uses_only_fixed_question_and_never_populates_history(self):
        sid = self.grant()
        for number, region in enumerate(("top", "middle", "bottom"), 1):
            events = self.speak(sid, number, region)
            self.assertEqual(events, [
                {"heard": "刚才那个", "phase": "PREVIEW_ALIGN", "iteration": 2},
                {"delta": f"第 2 版，预览{preview_recall.REGIONS[region]}，可能是『日期必填』。"},
                {"done": True, "tokens": None},
            ])
            self.assertEqual(self.model.call_args.kwargs, {
                "history": [], "image": encode_png((1, 1, b"rgb")), "text": preview_recall.PROMPT,
                "audio": b"", "phase": "PREVIEW_ALIGN", "iteration": 2,
            })
            self.assertFalse(self.room.history)
        self.model.return_value = ["确认", "提交"]
        self.assertEqual(self.speak(sid, 4)[1], {"delta": preview_recall.UNCLEAR})
        self.post("close", session=sid)
        self.lab.clear_clarification.assert_not_called()
        self.lab.action.assert_not_called()
        self.relisten.assert_not_called()

    def test_no_guess_or_control_dispatch(self):
        sid = self.grant()
        for number, (kind, message) in enumerate((
            ("none", preview_recall.UNCLEAR), ("multiple", preview_recall.MULTIPLE),
        ), 1):
            self.assertEqual(self.speak(sid, number, kind, frame=False)[1], {"delta": message})
        self.decode.return_value = "前一个"
        self.assertEqual(self.speak(sid, 3)[1], {"delta": preview_recall.OTHER})
        for number, phrase in enumerate((
            "先停下", "回滚", "确认编码", "确认运行", "确认提交", "一二三四", "整理一下方案", "现在什么进度",
        ), 4):
            self.decode.return_value = phrase
            self.assertEqual(self.speak(sid, number), [{"control": "ignored"}])
        self.decode.return_value = "结束对话"
        self.assertEqual(self.speak(sid, 12), [{"control": "end"}])
        self.model.assert_not_called()
        self.lab.action.assert_not_called()
        self.assertFalse(self.room.history)
        self.assertIsNone(self.room.approval)

    def test_without_stream_notes_or_after_expiration(self):
        self.room.captions = self.room.relisten = None
        sid = self.grant()
        self.assertTrue(self.speak(sid)[-1]["done"])
        self.decode.return_value = ""
        self.assertEqual(self.speak(sid, 2), [{"control": "unclear"}])
        self.room.deadline = 0
        self.speak(sid, 3, status=409)
        self.room.invalidate()
        self.assertIsNone(self.room.sid)
        self.assertEqual(self.model.call_count, 1)

    def test_revision_and_iteration_pin_same_url_even_after_undo(self):
        sid = self.grant()
        self.lab.iteration += 1
        self.speak(sid, status=409)
        self.lab.iteration -= 1
        self.lab.revision += 2
        self.speak(sid, status=409)
        self.speak(sid, status=409, **{"X-Lab-Revision": "12"})
        new = self.grant()
        self.post("close", session=sid)
        self.assertEqual(self.room.sid, new)
        self.lab.task = object()
        self.speak(new, status=409)
        self.room.invalidate()
        self.assertIsNone(self.room.sid)
        self.decode.assert_not_called()

    def test_change_during_decode_or_model_drops_late_output(self):
        sid = self.grant()
        self.decode.side_effect = lambda _: setattr(self.lab, "revision", 13) or "刚才那个"
        self.assertEqual(self.speak(sid), [{"error": True}])
        self.model.assert_not_called()
        self.decode.side_effect = None
        sid = self.grant()

        def stale(*args, **kwargs):
            yield "秘密"
            self.lab.iteration += 1
            yield "迟到"

        self.model.side_effect = stale
        self.assertEqual(self.speak(sid)[1:], [{"error": True}])
        self.assertFalse(self.room.history)

    def test_cancel_interrupts_blocked_model_without_waiting_or_leaking_deltas(self):
        sid = self.grant()
        entered, release = threading.Event(), threading.Event()

        def blocked(turn, **kwargs):
            turn.interrupt(release.set)
            yield "秘密"
            entered.set()
            release.wait(3)
            yield "迟到"

        self.model.side_effect = blocked
        with ThreadPoolExecutor(1) as pool:
            result = pool.submit(self.speak, sid)
            self.assertTrue(entered.wait(2))
            for lock in (self.lab.lock, self.room.lock):
                self.assertTrue(lock.acquire(timeout=0.5))
                lock.release()
            self.post("cancel", session=sid, turn=1)
            self.assertTrue(release.wait(0.5))
            self.assertEqual(result.result(2)[1:], [{"error": True}])
        self.speak(sid, status=409)
        self.assertFalse(self.room.history)


if __name__ == "__main__":
    unittest.main()
