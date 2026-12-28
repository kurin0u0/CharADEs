"""Synthetic requests only. No model weights or credentials required."""

import http.client
import json
import threading
import unittest

from lab import Lab
from serve import LocalServer
from speech_server import SpeechServer
from spoken import SpokenLab


class SpeechHTTPTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.lab = SpokenLab()
        self.addCleanup(self.lab.close)
        self.server = SpeechServer(self.lab, self.decode)
        self.start(self.server)

    def decode(self, pcm):
        self.calls.append(len(pcm))
        return "每次加三，最多加到十。"

    def start(self, server):
        t = threading.Thread(target=server.serve_forever, args=(0.02,))
        t.start()
        self.addCleanup(server.server_close)
        self.addCleanup(t.join)
        self.addCleanup(server.shutdown)

    def request(self, body=b"00", path="/speech", server=None, **kw):
        server = server or self.server
        headers = {
            "Origin": server.origin,
            "X-Lab-Token": server.token,
            "X-Lab-Revision": str(self.lab.revision),
            "Content-Type": "application/octet-stream",
            **kw,
        }
        conn = http.client.HTTPConnection(server.host, timeout=3)
        try:
            conn.request("GET" if body is None else "POST", path, body, headers)
            r = conn.getresponse()
            return r.status, r.read()
        finally:
            conn.close()

    def action(self, kind):
        code, body = self.request(
            json.dumps({"action": kind, "revision": self.lab.revision}),
            "/action",
            **{"Content-Type": "application/json"},
        )
        self.assertEqual(code, 200)
        return json.loads(body)

    def test_origin_token_body_and_size(self):
        self.assertEqual(self.request(None, "/state", **{"X-Lab-Token": ""})[0], 403)
        self.assertEqual(self.request()[0], 409)
        s = self.action("listen")
        self.assertNotIn("slow", s)
        for header in (
            {"Host": "localhost"},
            {"Origin": "https://example.invalid"},
            {"X-Lab-Token": ""},
            {"Content-Type": "application/json"},
        ):
            self.assertEqual(self.request(**header)[0], 403)
        for body in (b"", b"1", b"123"):
            self.assertEqual(self.request(body)[0], 400)
        # Reject over-limit headers before reading. Sending the whole invalid body
        # races the server closing its socket after writing the 400 response.
        self.assertEqual(self.request(b"", **{"Content-Length": "256002"})[0], 400)
        for header in (
            {"X-Lab-Revision": "-1"},
            {"X-Lab-Revision": "1" * 17},
            {"Transfer-Encoding": "identity"},
        ):
            self.assertEqual(self.request(**header)[0], 400)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.request(bytes(256000))[0], 200)
        self.assertEqual(self.request()[0], 409)
        self.assertEqual(self.calls, [256000])
        self.assertEqual(self.lab.step, 3)
        self.assertIsNone(self.lab.task)

    def test_busy_and_late_audio(self):
        entered, release = threading.Event(), threading.Event()

        def delayed(pcm):
            entered.set()
            release.wait(3)
            return self.decode(pcm)

        self.server.decode = delayed
        self.action("listen")
        results = []
        t = threading.Thread(target=lambda: results.append(self.request()[0]))
        t.start()
        try:
            self.assertTrue(entered.wait(2))
            self.assertEqual(self.request()[0], 409)
            self.action("cancel")
        finally:
            release.set()
            t.join(4)
        self.assertEqual(results, [409])
        self.assertIsNone(self.lab.step)

    def test_legacy_server_cannot_decode_audio(self):
        lab = Lab()
        self.addCleanup(lab.close)
        server = LocalServer(lab)
        self.start(server)
        self.assertEqual(self.request(server=server)[0], 403)
        self.assertEqual(self.request(None, "/spoken.js", server)[0], 404)
        self.assertEqual(self.request(None, "/media.js")[0], 404)
