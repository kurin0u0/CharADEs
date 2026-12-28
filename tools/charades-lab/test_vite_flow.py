"""ProjectLab with disposable Git and real Vite. Speech and model replies are scripted."""

import http.client
import json
import shutil
import socket
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from project import ProjectLab
from project_git import Project, git
from project_server import ProjectServer
from project_vite import check_runtime, configure
from provider import Cancelled, ExitUnconfirmed, LabError

APP = "src/App.jsx"
CARD = {
    "goal": "按钮",
    "behavior": "改为完成",
    "non_goals": "保留布局",
    "acceptance": "显示完成",
    "question": "",
}


class ViteFlowTests(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.repo = home / "source"
        (self.repo / "src").mkdir(parents=True)
        git(self.repo, "init", "--template=", "-b", "main")
        (self.repo / "index.html").write_text(
            '<div id="root"></div><script type="module" src="/src/main.jsx"></script>'
        )
        (self.repo / "src/main.jsx").write_text(
            'import {createRoot} from "react-dom/client"\n'
            'import App from "./App.jsx"\n'
            'createRoot(document.getElementById("root")).render(<App/>)\n'
        )
        (self.repo / APP).write_text("export default function App(){ return <button>待办</button> }\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "test: seed React flow-astra")
        self.project = Project(self.repo, home / "tasks", dynamic=True)
        configure(self.project, ".")
        self.query = self.enterContext(patch("project_model.query"))
        # setup-node on CI may put the pinned runtime outside the product's fixed search path.
        self.enterContext(patch("project_vite.shutil.which", return_value=shutil.which("node")))
        self.lab = ProjectLab(self.project)
        self.lab.origin = "http://127.0.0.1:49111"
        self.addCleanup(self.lab.close)
        self.act("select", file=APP)

    def act(self, action, **extra):
        return self.lab.action({"action": action, "revision": self.lab.revision, **extra})

    def wait(self, phase):
        self.lab.worker.join(20)
        state = self.lab.state()
        self.assertEqual(state["phase"], phase, state["error"])
        return state

    def draft(self, words="改为完成"):
        revision = self.act("listen")["revision"]
        self.lab.recognize(revision, b"00", lambda _: words)
        self.query.return_value = CARD | {"behavior": words}, None
        self.act("draft")
        return self.wait("AWAITING_APPROVAL")

    def edit(self, old, new, phase="PREVIEW_ALIGN"):
        self.query.return_value = {"edits": [{"old": old, "new": new}]}, None
        self.act("approve")
        return self.wait(phase)

    def first(self):
        card = self.draft()
        self.assertEqual((card["vite"], card["dev_url"], card["branch"]), (".", "", ""))
        self.assertIsNone(self.lab.runtime)
        self.assertFalse(self.project.worktrees.exists())
        first = self.edit("待办", "完成")
        self.assertEqual(first["preview"], "")
        self.assertEqual(first["dev_url"], self.lab.runtime.url)
        self.assertTrue(first["dev_url"])
        return first

    def assert_stopped(self, url):
        with (
            self.assertRaises(ConnectionRefusedError),
            socket.create_connection(("127.0.0.1", urlsplit(url).port), timeout=1),
        ):
            self.fail("Vite still listening")

    def test_missing_toolchain_before_model_and_passive_health_checks(self):
        with (
            patch("project_vite.RUNNER", self.repo / "absent.mjs"),
            self.assertRaisesRegex(LabError, "npm ci"),
        ):
            check_runtime()
        self.query.assert_not_called()
        with ProjectServer(self.lab, None) as server:
            server.touched = 0
            thread = threading.Thread(target=server.handle_request)
            thread.start()
            conn = http.client.HTTPConnection(server.host, timeout=4)
            try:
                conn.request("GET", "/state", headers={"X-Lab-Token": server.token})
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(json.loads(response.read())["vite"], ".")
                self.assertEqual(server.touched, 0)
            finally:
                conn.close()
                thread.join()

    def test_bad_feedback_can_resume_then_commit_only_the_final_version(self):
        first = self.first()
        proc = self.lab.runtime.proc
        self.draft("改为已完成")
        prompt = self.query.call_args.args[0]
        feedback = json.loads(prompt.splitlines()[-1])["feedback"]
        self.assertEqual((feedback["entry"], feedback["diff"]), ("", first["diff"]))
        self.assertNotIn(first["dev_url"], prompt)
        self.assertNotIn("createRoot", prompt)
        failed = self.edit("</button>", "</aside>", "FAILED")
        self.assertNotIn("commit", failed["actions"])
        restored = self.act("resume")
        for key in ("worktree", "diff", "spec", "dev_url", "iteration"):
            self.assertEqual(restored[key], first[key])
        self.draft("改为已完成")
        second = self.edit("完成", "已完成")
        self.assertIs(proc, self.lab.runtime.proc)
        self.assertEqual(second["dev_url"], first["dev_url"])
        self.assertEqual(second["iteration"], 2)
        with self.assertRaises(LabError):
            self.act("commit", revision=first["revision"])
        result = self.act("commit")
        self.assertEqual((result["phase"], result["dev_url"]), ("COMMITTED", ""))
        self.assert_stopped(first["dev_url"])
        sha, base = result["commit"], first["base"]
        self.assertEqual(git(self.repo, "show", "-s", "--format=%P", sha).decode().strip(), base)
        self.assertEqual(git(self.repo, "diff", base, sha).decode(), second["diff"])
        self.project.check()

    def crash(self):
        proc = self.lab.runtime.proc
        proc.kill()
        proc.wait(3)

    def assert_lost(self, first):
        # No state read or button press should be needed to detect a dead service.
        deadline = time.monotonic() + 5
        while self.lab.phase != "FAILED" and time.monotonic() < deadline:
            time.sleep(0.02)
        failed = self.lab.state()
        self.assertEqual(
            (failed["phase"], failed["actions"], failed["dev_url"]), ("FAILED", ["discard"], "")
        )
        self.assertGreater(failed["revision"], first["revision"])
        self.assertEqual(failed["diff"], first["diff"])
        for action in ("commit", "resume", "approve", "listen", "reset"):
            with self.assertRaises(LabError):
                self.act(action)
        self.assertEqual(self.act("discard")["phase"], "ROLLED_BACK")
        self.assertFalse(Path(first["worktree"]).exists())
        self.project.check()

    def test_monitor_while_idle(self):
        first = self.first()
        # Block the monitor until the stale button has reached the write gate.
        with self.lab.lock:
            self.crash()
            with self.assertRaises(LabError):
                self.act("commit")
        self.assert_lost(first)

    def test_server_dies_while_feedback_waits_for_approval(self):
        first = self.first()
        self.draft("改为已完成")
        self.crash()
        self.assert_lost(first)
        self.assertEqual(self.query.call_count, 3)

    def test_server_loss_cancels_running_edit(self):
        first = self.first()
        self.draft("改为已完成")
        entered, cancelled = threading.Event(), threading.Event()

        def pause(_prompt, _schema, cancel):
            entered.set()
            if cancel.wait(6):
                cancelled.set()
            raise Cancelled()

        self.query.side_effect = pause
        self.act("approve")
        self.assertTrue(entered.wait(5))
        self.crash()
        self.assertTrue(cancelled.wait(5))
        self.assert_lost(first)
        self.assertEqual(self.query.call_count, 4)

    def test_stopping_feedback_preserves_the_running_preview_until_discard(self):
        first = self.first()
        self.draft("修改按钮")
        entered = threading.Event()

        def pause(_prompt, _schema, cancel):
            entered.set()
            cancel.wait(6)
            raise Cancelled()

        self.query.side_effect = pause
        self.act("approve")
        self.assertTrue(entered.wait(5))
        self.act("stop")
        self.wait("CANCELLED")
        resumed = self.act("resume")
        self.assertEqual(resumed["dev_url"], first["dev_url"])
        self.assertEqual(resumed["diff"], first["diff"])
        self.assertEqual(self.act("discard")["phase"], "ROLLED_BACK")
        self.assert_stopped(first["dev_url"])
        self.assertFalse(Path(first["worktree"]).exists())

    def test_service_loss_with_external_changes_disallows_discard(self):
        first = self.first()
        extra = Path(first["worktree"]) / "manual.txt"
        extra.write_text("keep")
        self.crash()
        self.lab.monitor.join(5)
        failed = self.lab.state()
        self.assertEqual((failed["phase"], failed["actions"], failed["dev_url"]), ("FAILED", [], ""))
        with self.assertRaises(LabError):
            self.act("discard")
        self.assertEqual(extra.read_text(), "keep")

    def test_stale_speech_is_not_published_after_server_loss(self):
        first = self.first()
        revision = self.act("listen")["revision"]
        entered, release = threading.Event(), threading.Event()

        def decode(_):
            entered.set()
            release.wait(5)
            return "迟到的转写"

        with ThreadPoolExecutor(1) as pool:
            pending = pool.submit(self.lab.recognize, revision, b"00", decode)
            self.assertTrue(entered.wait(3))
            self.crash()
            release.set()
            with self.assertRaises(LabError):
                pending.result(5)
        self.assertNotEqual(self.lab.state()["transcript"], "迟到的转写")
        self.assert_lost(first)

    def test_unknown_exit_freezes_before_commit(self):
        first = self.first()
        runtime = self.lab.runtime
        self.addCleanup(runtime.close)
        with patch.object(runtime, "close", side_effect=ExitUnconfirmed):
            failed = self.act("commit")
        self.assertEqual((failed["phase"], failed["actions"], failed["commit"]), ("FAILED", [], ""))
        self.assertTrue(Path(first["worktree"]).exists())
        self.assertEqual(git(self.repo, "rev-parse", first["branch"]).decode().strip(), first["base"])

    def test_close_reaps_server_and_preserves_uncommitted_task(self):
        first = self.first()
        self.lab.close()
        self.assert_stopped(first["dev_url"])
        self.assertIn("完成", (Path(first["worktree"]) / APP).read_text())
        self.assertEqual(git(self.repo, "rev-parse", first["branch"]).decode().strip(), first["base"])
        self.project.check()
