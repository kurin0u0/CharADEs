"""Exercise the real loopback boundary with a temporary repo and fake speech."""

import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from project import ProjectLab
from project_git import Project, git
from project_server import ProjectServer, main


class ProjectHTTPFixture(unittest.TestCase):
    visual = False

    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.repo = self.home / "source code"
        self.repo.mkdir()
        git(self.repo, "init", "--template=", "-b", "main")
        (self.repo / "app.py").write_text("n = 0\n")
        git(self.repo, "add", "app.py")
        git(self.repo, "commit", "-m", "test: local project-astra")
        self.lab = ProjectLab(Project(self.repo, self.home / "worktrees"), visual=self.visual)
        self.addCleanup(self.lab.close)
        self.draft = self.enterContext(patch("project.draft"))
        self.edit = self.enterContext(patch("project.edit"))
        self.decode = Mock(return_value="显示秒数，保留一位小数")
        self.server = self.enterContext(ProjectServer(self.lab, self.decode))
        thread = threading.Thread(target=self.server.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def request(self, path, body=None, *, status=200, **headers):
        defaults = {
            "Origin": self.server.origin,
            "X-Lab-Token": self.server.token,
            "X-Lab-Revision": str(self.lab.revision),
            "Content-Type": "application/octet-stream"
            if path in {"/speech", "/visual-draft"}
            else "application/json",
        }
        conn = http.client.HTTPConnection(self.server.host, timeout=5)
        try:
            conn.request("GET" if body is None else "POST", path, body, defaults | headers)
            result = conn.getresponse()
            payload = result.read()
            self.assertEqual(result.status, status)
            self.assertEqual(result.headers["Cache-Control"], "no-store")
            self.assertNotIn("Access-Control-Allow-Origin", result.headers)
            if status != 200:
                self.assertEqual(set(json.loads(payload)), {"error"})
            return result.headers, payload
        finally:
            conn.close()

    def action(self, action, status=200, **fields):
        data = {"action": action, "revision": self.lab.revision, **fields}
        return json.loads(self.request("/action", json.dumps(data), status=status)[1])


class ProjectHTTPTests(ProjectHTTPFixture):
    def test_visual_is_opt_in(self):
        headers, _ = self.request("/")
        self.assertIn("display-capture=()", headers["Permissions-Policy"])
        self.assertNotIn("visual", self.lab.state())
        self.request("/visual-draft", b"rgb", status=403)
        self.draft.assert_not_called()

    def test_static_allowlist_and_origin(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        self.enterContext(patch("serve.ROOT", self.home))
        for name in ("project.html", "project.js", "project.css", "style.css", "mic.js", "recorder.js"):
            (self.home / name).write_text(name + " __LAB_TOKEN__")
            path = "/" if name == "project.html" else "/" + name
            headers, content = self.request(path)
            self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
            self.assertIn("microphone=(self)", headers["Permissions-Policy"])
            self.assertIn("camera=()", headers["Permissions-Policy"])
            self.assertEqual(self.server.token.encode() in content, path == "/")
            self.assertTrue(content.startswith(name.encode()))
        for path in ("/project.html", "/spoken.js", "/app.js", "/../project.html", "/?repo=/tmp"):
            self.request(path, status=404)
        self.request("/", status=403, Host="localhost")
        self.request("/state", status=403, **{"X-Lab-Token": ""})
        self.request("/action", b"{}", status=403, Origin="https://example.invalid")
        self.request("/action", b"{}", status=403, **{"X-Lab-Token": ""})

    def test_project_only_frame_policy_and_scope_limits(self):
        headers, _ = self.request("/")
        policy = headers["Content-Security-Policy"]
        self.assertIn("frame-src 'self'", policy)
        self.assertIn(f"style-src 'self' 'nonce-{self.lab.style_nonce}'", policy)
        self.assertNotIn("unsafe-inline", policy)
        self.assertNotIn(self.server.token, policy)
        self.assertIn("script-src 'self'", policy)
        self.request("/action", b"", status=400, **{"Content-Length": "2049"})
        data = json.dumps({"action": "select", "files": ["app.py"], "revision": self.lab.revision})
        state = json.loads(self.request("/action", data.ljust(2048))[1])
        self.assertEqual(state["selected"], ["app.py"])
        self.assertEqual((state["file"], state["iteration"], state["preview"]), ("app.py", 0, ""))
        for invalid in (
            {"file": "app.py", "files": ["app.py"]},
            {"files": "app.py"},
            {"file": ["app.py"]},
        ):
            self.action("select", 409, **invalid)
        self.assertEqual(self.lab.revision, state["revision"])

    def test_server_owns_repo_and_commands(self):
        before = json.loads(self.request("/state")[1])
        self.assertEqual(before["repo"], str(self.repo))
        self.assertEqual(before["files"], ["app.py"])
        self.request("/action", b'{"action":"reset","action":"listen"}', status=400)
        self.request("/action", b"x" * 513, status=400)
        for extra in ({"repo": "/tmp"}, {"command": "pwd"}, {"file": "../app.py"}, {"revision": True}):
            self.action("select", 409, **({"file": "app.py"} | extra))
        self.assertEqual(json.loads(self.request("/state")[1]), before)

    def test_speech_is_one_take_and_never_approval(self):
        self.action("select", file="app.py")
        rev = self.action("listen")["revision"]
        self.request("/speech", b"00", status=403, **{"X-Lab-Token": ""})
        self.request("/speech", b"00", status=403, Origin="https://example.invalid")
        self.request("/speech", b"00", status=409, **{"X-Lab-Revision": str(rev - 1)})
        self.request("/speech", b"0", status=400)
        self.request("/speech", b"", status=400, **{"Content-Length": "256002"})
        self.decode.assert_not_called()
        state = json.loads(self.request("/speech", b"00")[1])
        self.assertEqual(state["phase"], "TRANSCRIBED")
        self.assertEqual(state["transcript"], self.decode.return_value)
        self.request("/speech", b"00", status=409, **{"X-Lab-Revision": str(rev)})
        self.action("approve", 409)
        self.decode.assert_called_once_with(b"00")
        self.draft.assert_not_called()
        self.edit.assert_not_called()
        self.assertFalse((self.home / "worktrees").exists())

    def test_no_open_and_explicit_repo(self):
        self.enterContext(patch("project_server.load_decoder", return_value=self.decode))
        browser = self.enterContext(patch("project_server.webbrowser.open"))
        self.enterContext(patch("builtins.print"))
        with patch.object(ProjectServer, "handle_request", side_effect=KeyboardInterrupt) as serve:
            main(["--repo", str(self.repo), "--no-open"])
        serve.assert_called_once()
        browser.assert_not_called()

    def test_preview_survives_shutdown_and_source_stays_untouched(self):
        card = {
            "goal": "显示秒数",
            "scope": "app.py",
            "behavior": "保留一位小数",
            "non_goals": "不改变计数",
            "acceptance": "初始显示 0.0",
            "question": "",
        }
        self.draft.return_value = card, None
        updated = "n = 0\nprint(f'{n:.1f}')\n"
        self.edit.return_value = updated, None
        self.action("select", file="app.py")
        self.action("listen")
        self.request("/speech", b"00")
        self.action("draft")
        self.lab.worker.join(5)
        state = json.loads(self.request("/state")[1])
        self.assertEqual(state["spec"], card)
        self.assertEqual(state["worktree"], "")
        self.edit.assert_not_called()
        self.action("approve")
        self.action("approve", 409, revision=state["revision"])
        self.lab.worker.join(5)
        preview = json.loads(self.request("/state")[1])
        self.assertEqual(preview["phase"], "PREVIEW_ALIGN", preview["error"])
        self.assertIn("+print(", preview["diff"])
        self.draft.assert_called_once()
        self.edit.assert_called_once()
        self.server.shutdown()
        self.lab.close()
        self.assertEqual((Path(preview["worktree"]) / "app.py").read_text(), updated)
        self.assertEqual((self.repo / "app.py").read_text(), "n = 0\n")
        self.assertEqual(
            git(self.repo, "rev-parse", preview["branch"]).decode().strip(), preview["base"]
        )


if __name__ == "__main__":
    unittest.main()
