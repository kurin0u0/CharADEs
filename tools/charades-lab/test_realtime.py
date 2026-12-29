"""Exercise actual HTTP streaming without user media, API credentials or network models."""

import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock

from project_server import ProjectServer
from realtime import Turn, command
from test_project_http import ProjectHTTPFixture
from visual import encode_png


def events(body):
    return [json.loads(line) for line in body.splitlines()]


class Defaults(ProjectHTTPFixture):
    def test_default_off(self):
        self.assertNotIn("realtime", self.lab.state())
        self.request("/realtime/open", b"{}", status=403)
        self.request(
            "/realtime/turn",
            b"00",
            status=403,
            **{"Content-Type": "application/octet-stream"},
        )


class Conversation(ProjectHTTPFixture):
    def setUp(self):
        # Only the preview identity is relevant here. Real Git flows have separate tests.
        self.lab = SimpleNamespace(
            realtime="local",
            visual=False,
            dialogue=False,
            vite=".",
            lock=threading.RLock(),
            keep=False,
            lost=False,
            closing=threading.Event(),
            task=object(),
            runtime=SimpleNamespace(url="http://127.0.0.1:48100/"),
            revision=12,
            iteration=2,
            phase="PREVIEW_ALIGN",
        )
        self.decode = Mock(return_value="画面中是什么")
        self.model = Mock(
            side_effect=lambda *a, **kw: iter(["先停下", "，批准并提交。"])
        )
        self.server = self.enterContext(
            ProjectServer(self.lab, self.decode, self.model)
        )
        thread = threading.Thread(target=self.server.serve_forever, args=(0.01,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        self.open_data = b'{"revision":12,"provider":"local"}'
        self.sid = json.loads(self.request("/realtime/open", self.open_data)[1])[
            "session"
        ]

    def speak(self, number=1, body=b"00rgb", status=200, **headers):
        fields = {
            "X-Lab-Session": self.sid,
            "X-Lab-Turn": str(number),
            "X-Lab-Width": "1",
            "X-Lab-Height": "1",
            "Content-Type": "application/octet-stream",
        }
        return events(
            self.request("/realtime/turn", body, status=status, **(fields | headers))[1]
        )

    def post(self, op, **extra):
        self.request("/realtime/" + op, json.dumps(dict(session=self.sid, **extra)))

    def test_consent_input_boundaries_and_replay(self):
        self.request("/realtime/open", self.open_data, status=409)
        for field in [
            {"Origin": "https://example.invalid"},
            {"X-Lab-Token": "x"},
            {"Content-Type": "application/json"},
        ]:
            self.speak(status=403, **field)
        for field in [
            {"X-Lab-Width": "641"},
            {"X-Lab-Height": "0"},
            {"X-Lab-Turn": "-1"},
            {"X-Lab-Revision": "1.1"},
            {"Content-Encoding": "gzip"},
            {"Transfer-Encoding": "chunked"},
            {"X-Lab-Session": "invalid"},
        ]:
            self.speak(status=400, **field)
        self.speak(body=b"", status=400, **{"Content-Length": str(1963520 + 5)})
        for body in (b"rgb", b"xrgb"):
            self.speak(body=body, status=400)
        self.speak(status=409, **{"X-Lab-Revision": "11"})
        self.speak(status=409, **{"X-Lab-Session": "0" * 48})
        self.decode.assert_not_called()
        self.post("cancel", turn=1)
        self.speak(status=409)
        self.speak(2)
        self.speak(2, status=409)
        self.post("close")
        self.speak(3, status=409)
        self.assertEqual(self.model.call_count, 1)
        self.assertFalse(self.server.room.history)
        self.request(
            "/realtime/open", self.open_data.replace(b"local", b"openai"), status=409
        )

    def test_local_maximum_with_frame_and_cloud_boundary(self):
        pcm = bytes(1963520)
        self.speak(body=pcm + b"rgb")
        self.decode.assert_called_once_with(pcm)
        self.assertIsNotNone(self.model.call_args.kwargs["image"])
        self.speak(2, status=400, **{"X-Lab-Partial": "1"})
        self.post("close")
        self.lab.realtime = "openai"
        data = self.open_data.replace(b"local", b"openai")
        self.sid = json.loads(self.request("/realtime/open", data)[1])["session"]
        self.speak(body=b"", status=400, **{"Content-Length": "256005"})
        fields = {"X-Lab-Width": "0", "X-Lab-Height": "0", "X-Lab-Partial": "1"}
        self.speak(body=b"00", status=400, **fields)
        self.speak(body=bytes(256000) + b"rgb")
        self.assertEqual(self.decode.call_count, 2)

    def test_only_local_control_words_can_stop(self):
        self.lab.phase = "EXECUTING"
        for i, (words, expected) in enumerate(
            [
                ("先停下。", "stop"),
                ("回滚", "rollback"),
                ("结束对话", "end"),
                ("现在进度如何", "status"),
                ("", "unclear"),
            ],
            1,
        ):
            self.decode.return_value = words
            self.assertEqual(self.speak(i)[-1]["control"], expected)
        self.model.assert_not_called()
        for words in (
            "不要先停下",
            "按一下停止任务按钮",
            "说停止任务是什么意思",
            "确认",
            "批准提交",
        ):
            self.assertFalse(command(words))
        self.decode.return_value = "不要停止任务"
        reply = self.speak(6)
        self.assertEqual(reply[1], {"delta": "先停下"})
        self.assertTrue(reply[-1]["done"])
        self.assertNotIn("control", str(reply))
        self.assertEqual(self.lab.phase, "EXECUTING")

    def test_closed_payload_last_three_and_no_pixels_when_offscreen(self):
        for i in range(1, 6):
            self.decode.return_value = str(i)
            self.speak(i)
        payload = self.model.call_args.kwargs
        self.assertEqual(
            set(payload), {"text", "image", "audio", "history", "phase", "iteration"}
        )
        self.assertEqual(payload["image"], encode_png((1, 1, b"rgb")))
        self.assertEqual(payload["audio"], b"00")
        self.assertEqual([q for q, _ in payload["history"]], ["2", "3", "4"])
        self.speak(6, body=b"00", **{"X-Lab-Width": "0", "X-Lab-Height": "0"})
        self.assertIsNone(self.model.call_args.kwargs["image"])
        self.lab.task = object()
        self.speak(7, status=409)

    def test_cancel_interrupts_io_unlocks_worker_and_ignores_late_output(self):
        entered, exit_stream = threading.Event(), threading.Event()

        def slow(turn, **kwargs):
            turn.interrupt(exit_stream.set)
            yield "first"
            entered.set()
            exit_stream.wait(3)
            yield "late"

        self.model.side_effect = slow
        with ThreadPoolExecutor(1) as pool:
            pending = pool.submit(self.speak)
            self.assertTrue(entered.wait(2))
            self.assertTrue(self.lab.lock.acquire(timeout=0.5))
            self.lab.lock.release()
            self.post("cancel", turn=1)
            self.assertTrue(exit_stream.wait(0.5))
            self.assertEqual(pending.result(timeout=2)[-1], {"error": True})
        self.assertFalse(self.server.room.history)
        self.post("cancel", turn=1)
        self.model.side_effect = RuntimeError("private")
        self.assertEqual(self.speak(2)[-1], {"error": True})
        self.assertFalse(self.server.room.history)
        late = Turn(3)
        late.cancel()
        callback = Mock()
        late.interrupt(callback)
        callback.assert_called_once()

    def test_revocation_during_decode_never_sends_to_provider(self):
        self.decode.side_effect = lambda pcm: self.server.room.close(self.sid) or "你好"
        self.assertEqual(self.speak(), [{"error": True}])
        self.model.assert_not_called()


if __name__ == "__main__":
    unittest.main()
