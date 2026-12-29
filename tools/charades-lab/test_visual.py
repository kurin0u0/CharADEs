"""Real local HTTP, fake ASR and model. No system capture or external requests."""

import http.client
import json
import threading
from concurrent.futures import ThreadPoolExecutor

from provider import Cancelled
from test_project_http import ProjectHTTPFixture

RGB = b"ORANGE"
HEADERS = {"X-Lab-Width": "2", "X-Lab-Height": "1"}
CARD = {
    "goal": "更新时间",
    "scope": "app.py",
    "behavior": "显示秒数",
    "non_goals": "保留计数",
    "acceptance": "显示一位小数",
    "question": "",
}


class VisualHTTPTests(ProjectHTTPFixture):
    visual = True

    def speak(self):
        self.action("listen")
        return json.loads(self.request("/speech", b"00")[1])["revision"]

    def send(self, status=200, **extra):
        result = self.request("/visual-draft", RGB, status=status, **(HEADERS | extra))
        return json.loads(result[1])

    def test_boundary(self):
        headers, _ = self.request("/")
        self.assertIn("display-capture=(self)", headers["Permissions-Policy"])
        self.assertIs(self.lab.state()["visual"], True)
        self.send(409)
        self.action("select", file="app.py")
        rev = self.speak()
        for name, value in [
            ("Origin", "https://example.invalid"),
            ("Host", "localhost"),
            ("X-Lab-Token", "bad"),
            ("Content-Type", "image/png"),
        ]:
            self.send(403, **{name: value})
        for name, value in [
            ("X-Lab-Width", "961"),
            ("X-Lab-Height", "0"),
            ("X-Lab-Height", "2"),
            ("X-Lab-Width", "²"),
            ("X-Lab-Revision", "+1"),
            ("X-Lab-Height", "1,1"),
            ("Content-Length", "5"),
            ("Content-Encoding", "gzip"),
            ("Transfer-Encoding", "chunked"),
        ]:
            self.send(400, **{name: value})
        self.send(409, **{"X-Lab-Revision": str(rev - 1)})
        self.action("draft", 409, image="ORANGE")
        self.action("approve", 409)
        self.assertEqual(self.lab.revision, rev)
        self.draft.assert_not_called()

    def test_duplicate_headers_and_short_read(self):
        self.action("select", file="app.py")
        fields = HEADERS | {
            "X-Lab-Revision": str(self.speak()),
            "Content-Length": "6",
            "X-Lab-Token": self.server.token,
            "Content-Type": "application/octet-stream",
            "Origin": self.server.origin,
        }
        for key in [*HEADERS, "Content-Length", "X-Lab-Revision", None]:
            conn = http.client.HTTPConnection(self.server.host, timeout=4)
            try:
                conn.putrequest("POST", "/visual-draft")
                for name, value in fields.items():
                    conn.putheader(name, value)
                if key:
                    conn.putheader(key, fields[key])
                # Duplicate headers fail before the server reads the body. Only a
                # short read requires the client to signal EOF on a live socket.
                conn.endheaders()
                if key is None:
                    conn.send(RGB[:-1])
                    conn.sock.shutdown(1)
                with conn.getresponse() as response:
                    self.assertEqual(response.status, 400)
            finally:
                conn.close()
        self.draft.assert_not_called()

    def test_one_use_and_text_only_follow_up(self):
        self.action("select", file="app.py")
        v = self.speak()
        self.draft.return_value = CARD, None
        self.assertEqual(self.send()["phase"], "SPEC_DRAFTING")
        self.lab.worker.join(5)
        self.draft.assert_called_once()
        self.assertEqual(self.draft.call_args.kwargs, {"image": (2, 1, RGB)})
        state = self.lab.state()
        self.assertEqual(state["phase"], "AWAITING_APPROVAL")
        self.assertNotIn("ORANGE", json.dumps(state))
        self.assertFalse(state["worktree"])
        self.send(409)
        self.action("draft", 409, revision=v)
        self.edit.assert_not_called()
        self.speak()
        self.action("draft")
        self.lab.worker.join(5)
        self.assertFalse(self.draft.call_args.kwargs)
        self.assertEqual(self.draft.call_count, 2)
        self.edit.return_value = "n = 1\n", None
        self.action("approve")
        self.lab.worker.join(5)
        self.edit.assert_called_once()
        self.assertEqual(len(self.edit.call_args.args), 3)
        self.assertFalse(self.edit.call_args.kwargs)
        preview = self.lab.state()
        self.assertEqual(preview["phase"], "PREVIEW_ALIGN", preview["error"])
        self.speak()
        self.send()
        self.lab.worker.join(5)
        options = self.draft.call_args.kwargs
        self.assertEqual(options["image"], (2, 1, RGB))
        self.assertEqual(options["feedback"]["spec"], CARD)
        self.assertEqual(options["feedback"]["diff"], preview["diff"])
        self.assertNotIn("ORANGE", json.dumps(self.lab.state()))

    def test_racing_drafts_and_stop(self):
        def wait(*args, **kwargs):
            args[3].wait(5)
            raise Cancelled()

        self.draft.side_effect = wait
        self.action("select", file="app.py")
        rev = self.speak()
        start = threading.Barrier(2)

        def post(visual):
            headers = {"Origin": self.server.origin, "X-Lab-Token": self.server.token}
            if visual:
                headers.update(
                    HEADERS, **{"Content-Type": "application/octet-stream", "X-Lab-Revision": str(rev)}
                )
                path, body = "/visual-draft", RGB
            else:
                headers["Content-Type"] = "application/json"
                path, body = "/action", json.dumps({"action": "draft", "revision": rev})
            conn = http.client.HTTPConnection(self.server.host, timeout=5)
            start.wait(4)
            try:
                conn.request("POST", path, body, headers)
                with conn.getresponse() as response:
                    response.read()
                    return response.status
            finally:
                conn.close()

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(post, (True, False)), [200, 409])
        self.action("stop")
        self.lab.worker.join(5)
        self.assertEqual(self.lab.state()["phase"], "CANCELLED")
        self.send(409)
        self.assertEqual(self.draft.call_count, 1)
        self.edit.assert_not_called()
