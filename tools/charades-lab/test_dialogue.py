"""Local HTTP and revision gates with a real Git worktree, Vite, and scripted speech."""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import test_joint_edit
from project_server import ProjectServer
from test_project_http import ProjectHTTPFixture

FOCUS = {"kind": "button", "label": "新增"}
CONTEXT = {"width": 640, "height": 360, "focus": FOCUS}
TURN = {"transcript": "把这个按钮改成蓝色文字换成保存", "context": CONTEXT}


class DisabledTests(ProjectHTTPFixture):
    def test_endpoints_are_separately_gated(self):
        self.assertNotIn("dialogue", self.lab.state())
        self.request("/utterance", b"00", status=403, **{"Content-Type": "application/octet-stream"})
        self.request("/dialogue", json.dumps(TURN), status=403)
        self.decode.assert_not_called()


class DialogueTests(ProjectHTTPFixture):
    def setUp(self):
        fixture = self.fixture = test_joint_edit.JointTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.lab = fixture.lab
        self.lab.dialogue = True
        self.decode = Mock(return_value=TURN["transcript"])
        self.server = self.enterContext(ProjectServer(self.lab, self.decode))
        thread = threading.Thread(target=self.server.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def speak(self, status=200, audio=b"00", **headers):
        return json.loads(
            self.request(
                "/utterance",
                audio,
                status=status,
                **{"Content-Type": "application/octet-stream", **headers},
            )[1]
        )

    def send(self, status=200, data=TURN, **extra):
        return json.loads(self.request("/dialogue", json.dumps(data), status=status, **extra)[1])

    def preview(self):
        self.fixture.propose()
        self.send(409)
        return self.fixture.publish()

    def test_media_and_context_limits(self):
        self.assertTrue(self.lab.state()["dialogue"])
        self.assertIn("display-capture=(self)", self.request("/")[0]["Permissions-Policy"])
        self.request("/visual-draft", b"RGB", status=403, **{"Content-Type": "application/octet-stream"})
        self.send(409)
        self.speak(409)
        self.speak(400, b"1")
        self.speak(400, **{"Content-Length": "256002"})
        self.speak(403, Origin="https://example.invalid")
        self.speak(400, **{"X-Lab-Revision": "-1"})
        self.send(403, **{"X-Lab-Token": "no"})
        self.send(400, **{"Content-Encoding": "gzip"})
        self.send(400, **{"Transfer-Encoding": "chunked"})
        self.request("/dialogue", b'{"context":1,"context":2}', status=400)
        self.request("/dialogue", b"{}", status=400, **{"Content-Length": "8193"})
        for invalid in [
            {"diff": "fake"},
            {"action": "commit"},
            {"transcript": "a" * 501},
            {"transcript": "\ud800"},
        ]:
            self.send(400, TURN | invalid)
        for invalid in [
            {"width": True},
            {"height": 641},
            {"rgb": [0]},
            {"focus": {"kind": "input", "value": "test"}},
            {"focus": FOCUS | {"label": "a" * 49}},
        ]:
            self.send(400, TURN | {"context": CONTEXT | invalid})
        self.decode.assert_not_called()

    def test_local_turns_and_concurrent_replay(self):
        old = self.preview()
        calls = self.fixture.query.call_count
        self.assertEqual(self.speak()["transcript"], TURN["transcript"])
        self.assertEqual(old["revision"], self.lab.revision)
        first = self.send()["state"]
        self.assertIn("新增", first["spec"]["goal"])
        self.assertIn("蓝色", first["spec"]["behavior"])
        turn = TURN | {"transcript": "不对改成深蓝色"}

        def compete(_):
            return self.request_status(turn, first["revision"])

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(compete, range(2)), [200, 409])
        self.action("approve", 409, revision=first["revision"])
        second = self.lab.state()
        self.assertIn("深蓝色", second["spec"]["behavior"])
        self.assertIn("保存", second["spec"]["behavior"])
        self.assertEqual(second["previous"], first["spec"])
        self.assertEqual(second["diff"], old["diff"])
        self.assertEqual(second["usage"], old["usage"])
        for text in ("确认提交", "刚才改了什么"):
            result = self.send(data=TURN | {"transcript": text})
            self.assertFalse(result["updated"])
            self.assertEqual(result["state"]["spec"], second["spec"])
            self.assertEqual(result["state"]["phase"], "AWAITING_APPROVAL")
        self.assertEqual(self.fixture.query.call_count, calls)
        self.action("resume")
        unclear = self.send(data=TURN | {"context": CONTEXT | {"focus": None}})["state"]
        self.assertTrue(unclear["spec"]["question"])
        self.action("approve", 409)
        self.assertEqual(self.fixture.query.call_count, calls)
        (self.lab.task.path / self.fixture.f.src).write_text("changed externally")
        self.send(409)
        self.assertEqual(self.fixture.query.call_count, calls)

    def request_status(self, data, revision):
        import http.client

        conn = http.client.HTTPConnection(self.server.host, timeout=5)
        try:
            conn.request(
                "POST",
                "/dialogue",
                json.dumps(data),
                {
                    "Origin": self.server.origin,
                    "X-Lab-Token": self.server.token,
                    "X-Lab-Revision": str(revision),
                    "Content-Type": "application/json",
                },
            )
            with conn.getresponse() as response:
                response.read()
                return response.status
        finally:
            conn.close()
