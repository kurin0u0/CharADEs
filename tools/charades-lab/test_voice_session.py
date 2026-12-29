"""Local microphone grants across worktree creation. No devices or external models."""

import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock, patch

from project_server import ProjectServer
from test_project_http import ProjectHTTPFixture


class VoiceSessions(ProjectHTTPFixture):
    def setUp(self):
        self.lab = SimpleNamespace(
            realtime="local",
            voice_scope="a" * 24,
            visual=False,
            dialogue=False,
            vite=".",
            lock=threading.RLock(),
            keep=False,
            lost=False,
            closing=threading.Event(),
            task=None,
            runtime=None,
            revision=1,
            iteration=0,
            phase="IDLE",
        )
        self.decode = Mock(return_value="你好")
        self.model = Mock(side_effect=lambda *a, **kw: iter(["好"]))
        self.server = self.enterContext(
            ProjectServer(self.lab, self.decode, self.model)
        )
        self.room = self.server.room
        thread = threading.Thread(target=self.server.serve_forever, args=(0.01,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def grant(self, status=200, *, visual=False, **extra):
        data = {"revision": self.lab.revision, "provider": self.lab.realtime}
        if not visual:
            data["audio_only"] = True
        _, body = self.request(
            "/realtime/open", json.dumps(data | extra), status=status
        )
        return json.loads(body).get("session")

    def turn(self, sid, number=1, *, frame=False, status=200, audio=b"00", **headers):
        fields = {
            "Content-Type": "application/octet-stream",
            "X-Lab-Session": sid,
            "X-Lab-Turn": str(number),
            "X-Lab-Width": str(int(frame)),
            "X-Lab-Height": str(int(frame)),
        }
        _, out = self.request(
            "/realtime/turn",
            audio + (b"rgb" if frame else b""),
            status=status,
            **(fields | headers),
        )
        return [json.loads(line) for line in out.splitlines()]

    def preview(self):
        self.lab.phase = "PREVIEW_ALIGN"
        self.lab.iteration = 1
        self.lab.task = object()
        self.lab.runtime = SimpleNamespace(url="http://127.0.0.1:48100/")
        self.lab.revision += 1

    def test_strict_local_only_grant(self):
        for value in (False, 0, 1, None, "true", [], {}):
            with self.subTest(value=value):
                self.grant(400, audio_only=value)
        self.grant(400, unknown=True)
        self.grant(409, visual=True)
        self.grant(409, revision=2)
        self.grant(409, provider="openai")
        self.lab.realtime = "openai"
        self.grant(409)
        self.assertIsNone(self.room.sid)
        self.lab.realtime = "local"
        sid = self.grant()
        self.turn(sid, frame=True, status=409)
        self.turn(sid, status=403, Origin="https://example.invalid")
        self.turn(sid, status=409, **{"X-Lab-Revision": "2"})
        self.model.assert_not_called()
        self.decode.assert_not_called()
        self.decode.return_value = "现在什么进度"
        self.assertEqual(
            self.turn(sid)[-1], {"control": "status", "status": "等待口述"}
        )
        self.model.assert_not_called()

    def test_long_turn_never_acts_on_a_fragment(self):
        sid = self.grant()
        pcm = bytes(1963520)
        self.turn(sid, status=400, **{"X-Lab-Partial": "0"})
        self.turn(sid, status=400, audio=b"", **{"Content-Length": "1963522"})
        self.decode.assert_not_called()
        self.decode.return_value = "先停下"
        result = self.turn(sid, audio=pcm, **{"X-Lab-Partial": "1"})
        self.assertEqual(result, [{"partial": "先停下"}])
        self.assertEqual(self.turn(sid, 2, audio=pcm), [{"control": "unclear"}])
        self.assertFalse(self.room.history)
        self.model.assert_not_called()
        self.decode.return_value = "请保留开头和结尾，不要停止任务"
        self.assertTrue(self.turn(sid, 3, audio=pcm)[-1]["done"])
        self.model.assert_called_once()
        self.assertEqual(self.model.call_args.kwargs["audio"], pcm)
        self.decode.return_value = "先停下"
        self.assertEqual(self.turn(sid, 4)[-1]["control"], "stop")
        self.assertEqual(self.decode.call_count, 4)

    def test_selection_survives_worktree_but_never_upgrades(self):
        sid = self.grant()
        for n, phase in enumerate(
            (
                "IDLE",
                "TRANSCRIBED",
                "SPEC_DRAFTING",
                "AWAITING_APPROVAL",
                "EXECUTING",
                "AWAITING_RUN",
                "RUNNING_PREVIEW",
                "STOPPING",
                "CANCELLED",
                "FAILED",
            ),
            1,
        ):
            self.lab.phase = phase
            self.lab.revision += 1
            if phase == "EXECUTING":
                self.lab.task = object()
            self.room.invalidate()
            self.assertEqual(self.turn(sid, n)[0]["phase"], phase)
            self.assertIsNone(self.model.call_args.kwargs["image"])
        self.preview()
        self.grant(409)
        self.grant(409, visual=True)
        self.turn(sid, 11, frame=True, status=409)
        self.assertTrue(self.turn(sid, 11)[-1]["done"])
        self.assertEqual(len(self.model.call_args.kwargs["history"]), 3)
        self.request("/realtime/close", json.dumps({"session": sid}))
        new = self.grant(visual=True)
        self.grant(409)
        self.grant(409, visual=True)
        self.turn(sid, 12, status=409)
        self.room.close(sid)
        self.assertTrue(self.turn(new, frame=True)[-1]["done"])
        self.assertFalse(self.model.call_args.kwargs["history"])
        self.assertIsNotNone(self.model.call_args.kwargs["image"])

    def test_invalidation_cancels_late_output_and_clears_history(self):
        sid = self.grant()
        self.turn(sid)
        started, cancelled = threading.Event(), threading.Event()

        def slow(turn, **kwargs):
            turn.interrupt(cancelled.set)
            started.set()
            cancelled.wait(3)
            yield "late"

        self.model.side_effect = slow
        with ThreadPoolExecutor(1) as pool:
            result = pool.submit(self.turn, sid, 2)
            self.assertTrue(started.wait(2))
            self.lab.voice_scope = "b" * 24
            self.room.invalidate()
            self.assertTrue(cancelled.wait(0.5))
            self.assertEqual(result.result(timeout=2)[1:], [{"error": True}])
        self.assertFalse(self.room.history)
        self.assertIsNone(self.room.sid)
        self.turn(sid, 3, status=409)

    def test_delayed_invalidation_does_not_close_new_session(self):
        old = self.grant()
        self.lab.voice_scope = "c" * 24
        close = self.room.close
        pending, resume = threading.Event(), threading.Event()

        def delayed(sid):
            pending.set()
            resume.wait(3)
            close(sid)

        with ThreadPoolExecutor(1) as pool, patch.object(self.room, "close", delayed):
            result = pool.submit(self.room.invalidate)
            self.assertTrue(pending.wait(2))
            close(old)
            new = self.grant()
            resume.set()
            result.result(timeout=2)
        self.assertTrue(self.turn(new)[-1]["done"])

    def test_expiration_terminal_state_and_scope_do_not_accept_a_new_turn(self):
        for cause in ("deadline", "COMMITTED", "ROLLED_BACK", "LISTENING", "reset"):
            with self.subTest(cause=cause):
                self.lab.phase = "IDLE"
                sid = self.grant()
                self.turn(sid)
                if cause == "deadline":
                    self.room.deadline = 0
                elif cause == "reset":
                    self.lab.voice_scope = "b" * 24
                else:
                    self.lab.phase = cause
                self.turn(sid, 2, status=409)
                self.room.invalidate()
                self.assertIsNone(self.room.sid)
                self.assertFalse(self.room.history)


if __name__ == "__main__":
    unittest.main()
