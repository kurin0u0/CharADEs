"""Exercise both pipe directions, cancellation and ownership without requiring Node in CI."""

import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from project_git import Project, git
from project_vite import Vite, configure
from provider import Cancelled, ExitUnconfirmed, LabError

APP = "ui/src/App.tsx"
MAIN = "ui/src/main.js"
ORIGIN = "http://127.0.0.1:31337"
ADDRESS = "http://127.0.0.1:51234/" + "a" * 32 + "/"
RUNNER = r"""
import json, os, sys, time
from pathlib import Path

payload = json.loads(sys.stdin.readline())
assert set(payload) == {"files", "changes", "origin"}
assert payload["files"] == ["index.html", "src/App.tsx", "src/main.js"]
assert payload["origin"] == "http://127.0.0.1:31337"
assert Path("index.html").read_text() == "root"
assert not Path.home().is_relative_to(Path.cwd().parent)
assert "NODE_OPTIONS" not in os.environ
assert os.getpid() == os.getpgrp()
text = payload["changes"]["src/App.tsx"]
if sys.argv[1] == "check":
    print("ok")
    sys.exit(int(text == "syntax"))
assert sys.argv[1] == "serve"
if text == "stall":
    time.sleep(10)
print(("http://127.0.0.1:51234" if text != "same" else payload["origin"]) + "/" + "a"*32 + "/", flush=True)
for line in sys.stdin:
    msg = json.loads(line)
    assert set(msg) == {"changes"}
    text = msg["changes"]["src/App.tsx"]
    assert Path("src/App.tsx").read_text() == text
    if text == "timeout":
        time.sleep(10)
    print("bad" if text == "lost" else "ok", flush=True)
"""


class ViteProcessTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.repo = self.home / "repo"
        (self.repo / "ui/src").mkdir(parents=True)
        (self.repo / "ui/index.html").write_text("root")
        for name in (APP, "ui/src/main.js", "ui/src/other.py", "ui/src/bad path.ts", "top.jsx"):
            (self.repo / name).write_text("old")
        git(self.repo, "init", "--template=", "-b", "main")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "test: seed Vite-astra")

    def test_explicit_app_and_bounds(self):
        self.assertNotIn(APP, Project(self.repo, web=True).files)
        project = Project(self.repo, dynamic=True)
        for bad in ("", "..", ".", "/ui", "ui/", "ui//src", "./ui", "ui/../ui", ".git"):
            with self.subTest(bad=bad), self.assertRaises(LabError):
                configure(project, bad)
        with patch("project_vite.MAX_BYTES", 5), self.assertRaises(LabError):
            configure(project, "ui")
        configure(project, "ui")
        self.assertEqual(project.files, [APP, "ui/src/main.js"])
        self.assertEqual(project.vite_files, ("index.html", "src/App.tsx", "src/main.js"))
        (self.repo / "link").symlink_to(APP)
        git(self.repo, "add", "link")
        git(self.repo, "commit", "-m", "test: unrelated link-astra")
        with self.assertRaises(LabError):
            configure(Project(self.repo, dynamic=True), "ui")

    def launch(self, *, include_main=False):
        runner = self.home / "runner.py"
        runner.write_text(RUNNER)
        self.enterContext(patch("project_vite.RUNNER", runner))
        self.enterContext(patch("project_vite.check_runtime", return_value=sys.executable))
        self.enterContext(patch.dict(os.environ, NODE_OPTIONS="must-not-propagate"))
        self.cancel = threading.Event()
        project = Project(self.repo, self.home / "tasks", dynamic=True)
        configure(project, "ui")
        self.task = project.task([APP, MAIN] if include_main else [APP])
        self.task.start()
        self.vite = Vite(self.task, ORIGIN)
        self.addCleanup(self.vite.close)

    def change(self, value):
        delta = {APP: value}
        self.vite.prepare(delta, self.cancel)
        if self.task.preview is None:
            self.assertEqual(self.vite.url, "")
        self.task.apply(delta, publish=self.vite.publish)

    def test_compiler_rejection_preserves_published_process(self):
        self.launch()
        self.change("一" * 21000)
        proc, home = self.vite.proc, self.vite.home
        for invalid in ({APP: "syntax"}, {"ui/src/main.js": "other"}):
            with self.assertRaises(LabError):
                self.vite.prepare(invalid, self.cancel)
            self.assertEqual(self.vite.url, ADDRESS)
        self.change("updated")
        self.assertIs(self.vite.proc, proc)
        self.vite.close()
        self.vite.close()
        self.assertFalse(self.vite.running)
        self.assertFalse(home.exists())
        self.assertEqual(self.task.current(), {APP: "updated"})
        self.task.discard()

    def test_invalid_start_and_cancel_do_not_publish(self):
        self.launch()
        with self.assertRaises(LabError):
            self.change("same")
        timer = threading.Timer(0.2, self.cancel.set)
        timer.start()
        self.addCleanup(timer.join)
        with self.assertRaises(Cancelled):
            self.change("stall")
        self.assertFalse(self.vite.running)
        self.assertEqual(list(self.task.path.parent.iterdir()), [self.task.path])
        self.assertEqual(self.task.current(), {APP: "old"})

    def test_unacknowledged_publication_restores_bytes_and_freezes(self):
        for value in ("timeout", "lost"):
            with self.subTest(value=value):
                self.launch()
                self.change("first")
                self.vite.prepare({APP: value}, self.cancel)
                with patch("project_vite.PUBLISH_TIMEOUT", 0.2), self.assertRaises(LabError):
                    self.task.apply({APP: value}, publish=self.vite.publish)
                self.assertFalse(self.vite.running)
                self.assertFalse(self.task.can_discard)
                self.assertEqual((self.task.path / APP).read_text(), "first")

    def test_publication_requires_exact_preflight_before_sending(self):
        for actual in ({APP: "new", MAIN: "extra"}, {APP: "replaced"}, {MAIN: "other"}):
            with self.subTest(actual=actual):
                self.launch(include_main=True)
                candidate = {APP: "new"}
                self.vite.prepare(candidate, self.cancel)
                candidate.clear()
                candidate.update(actual)
                with patch("project_vite._exchange") as send, self.assertRaisesRegex(LabError, "不一致"):
                    self.task.apply(candidate, publish=self.vite.publish)
                send.assert_not_called()
                self.assertFalse(self.vite.running)
                self.assertFalse(self.task.can_discard)
                for name in (APP, MAIN):
                    self.assertEqual((self.task.path / name).read_text(), "old")

    def test_unknown_exit_after_lost_ack_keeps_new_bytes(self):
        self.launch()
        self.change("first")
        with (
            patch("project_vite.stop_process", side_effect=ExitUnconfirmed),
            self.assertRaises(ExitUnconfirmed),
        ):
            self.change("lost")
        self.assertFalse(self.task.can_discard)
        self.assertEqual((self.task.path / APP).read_text(), "lost")

    def test_exit_unconfirmed_preserves_cache_and_dead_server_is_not_restarted(self):
        self.launch()
        self.change("ok")
        home = self.vite.home
        with (
            patch("project_vite.stop_process", side_effect=ExitUnconfirmed),
            self.assertRaises(ExitUnconfirmed),
        ):
            self.vite.close()
        self.assertTrue(home.exists())
        self.vite.proc.kill()
        self.vite.proc.wait(3)
        self.assertEqual(self.vite.url, "")
        with self.assertRaises(LabError):
            self.change("next")
        self.vite.close()
        self.assertFalse(home.exists())
        with self.assertRaises(LabError):
            self.task.discard()

    def test_preflight_unknown_exit_blocks_further_git_and_preview_actions(self):
        self.launch()
        self.change("first")
        with (
            patch("project_vite.run_cli", side_effect=ExitUnconfirmed),
            self.assertRaises(ExitUnconfirmed),
        ):
            self.vite.prepare({APP: "next"}, self.cancel)
        self.assertFalse(self.task.can_discard)
        with patch("project_vite.run_cli") as retry, self.assertRaises(LabError):
            self.vite.prepare({APP: "next"}, self.cancel)
        retry.assert_not_called()
        self.vite.close()
        for action in (self.task.commit, self.task.discard):
            with self.assertRaises(LabError):
                action()
        self.assertEqual((self.task.path / APP).read_text(), "first")
