"""Offline Realtime protocol checks. No credentials, dependencies or network access."""

import json
import socket
import struct
import sys
import threading
import unittest
from base64 import b64decode
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import realtime_openai as rt

START = {"type": "session.created"}
READY = {"type": "response.created", "response": {"id": "r"}}
TEXT = {"type": "response.output_text.delta", "response_id": "r", "delta": "蓝"}
DONE = {
    "type": "response.done",
    "response": {
        "id": "r",
        "status": "completed",
        "usage": {"input_tokens": 4, "output_tokens": 2, "extra": "ignore"},
    },
}


class OpenAITests(unittest.TestCase):
    def setUp(self):
        self.env = {}
        self.enterContext(patch.object(rt, "os", SimpleNamespace(environ=self.env)))
        self.dial = self.enterContext(patch.object(socket, "create_connection"))
        self.connect = MagicMock()
        self.ws = self.connect.return_value.__enter__.return_value
        client = SimpleNamespace(connect=self.connect)
        self.enterContext(patch.dict(sys.modules, {"websockets.sync.client": client}))
        self.params = {
            "phase": "EXECUTING",
            "iteration": 2,
            "text": "什么颜色",
            "audio": struct.pack("<hh", -6, 6),
            "history": [("oldest", "omit"), ("甲", "乙"), ("丙", "丁"), ("戊", "己")],
            "image": b"picture",
        }

    def stream(self, *events):
        self.env["OPENAI_API_KEY"] = "fake-key"
        self.sock, self.peer = socket.socketpair()
        self.addCleanup(self.sock.close)
        self.addCleanup(self.peer.close)
        self.dial.return_value = self.sock
        self.turn = MagicMock(cancelled=threading.Event(), usage=None)
        self.ws.send.reset_mock()
        self.ws.recv.side_effect = [json.dumps(e) for e in events] + [EOFError("fake-key")]
        model = self.enterContext(rt.openai_model())
        self.assertNotIn("OPENAI_API_KEY", self.env)
        return model(self.turn, **self.params)

    def test_one_turn_one_request(self):
        result = self.stream(START, READY, TEXT, TEXT | {"delta": "色"}, DONE)
        self.dial.assert_not_called()
        self.assertEqual(next(result), "蓝")
        self.assertIsNone(self.turn.usage)
        self.assertEqual(list(result), ["色"])
        self.assertEqual(self.turn.usage, {"input_tokens": 4, "output_tokens": 2})
        self.dial.assert_called_once_with(("api.openai.com", 443), timeout=4)
        args, kwargs = self.connect.call_args
        self.assertEqual(args, ("wss://api.openai.com/v1/realtime?model=gpt-realtime-2.1",))
        self.assertIs(kwargs["sock"], self.sock)
        self.assertIsNone(kwargs["proxy"])
        self.assertTrue(kwargs["logger"].disabled and kwargs["ssl"].check_hostname)
        self.assertEqual(kwargs["additional_headers"], {"Authorization": "Bearer fake-key"})
        self.ws.send.assert_called_once()
        data = self.ws.send.call_args.args[0]
        self.assertNotIn("fake-key", data)
        self.assertNotIn("oldest", data)
        event = json.loads(data)
        self.assertEqual(event["type"], "response.create")
        response = event["response"]
        self.assertEqual(response["tools"], [])
        self.assertEqual(response["output_modalities"], ["text"])
        items = [m["content"][0] for m in response["input"]]
        self.assertEqual("".join(m["text"] for m in items[:6]), "甲乙丙丁戊己")
        self.assertIn("什么颜色", items[-3]["text"])
        self.assertEqual(
            items[-2], {"type": "input_image", "image_url": "data:image/png;base64,cGljdHVyZQ=="}
        )
        self.assertEqual(struct.unpack("<hhh", b64decode(items[-1]["audio"])), (-6, 2, 6))

    def test_no_image_no_replay_and_sanitized_failures(self):
        self.params["image"] = None
        for tail in [
            [],
            [{"type": "error", "message": "fake-key"}],
            [TEXT | {"response_id": "old"}],
            [DONE | {"response": {"id": "r", "status": "incomplete"}}],
        ]:
            with self.subTest(tail=tail):
                result = self.stream(START, READY, TEXT, *tail)
                self.assertEqual(next(result), "蓝")
                with self.assertRaises(rt.LabError) as error:
                    list(result)
                self.assertNotIn("fake-key", str(error.exception))
                self.ws.send.assert_called_once()
                self.assertNotIn("input_image", self.ws.send.call_args.args[0])

    def test_cancel_before_connect_or_during_receive(self):
        result = self.stream()
        self.turn.cancelled.set()
        self.assertEqual(list(result), [])
        self.dial.assert_not_called()
        result = self.stream()
        waiting = threading.Event()

        def read(timeout):
            self.sock.settimeout(2)
            waiting.set()
            self.sock.recv(1)
            return json.dumps(START)

        self.ws.recv.side_effect = read
        thread = threading.Thread(target=list, args=(result,))
        thread.start()
        self.assertTrue(waiting.wait(1))
        self.turn.cancelled.set()
        self.turn.interrupt.call_args.args[0]()
        thread.join(1)
        self.assertFalse(thread.is_alive())
        self.ws.send.assert_not_called()

    def test_bad_start_never_dials(self):
        for value in ("", "bad\r\nheader", "bad key"):
            self.env["OPENAI_API_KEY"] = value
            with self.assertRaises(rt.LabError):
                self.enterContext(rt.openai_model())
        with patch.dict(sys.modules, {"websockets.sync.client": None}):
            self.env["OPENAI_API_KEY"] = "fake-key"
            with self.assertRaises(rt.LabError):
                self.enterContext(rt.openai_model())
        self.dial.assert_not_called()
