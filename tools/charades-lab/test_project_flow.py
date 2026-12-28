"""End-to-end without credentials, device access or dependencies on a user's Git configuration."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from project import ProjectLab
from project_git import Project
from provider import LabError, environment


class FlowTests(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.repo = home / "demo"
        self.repo.mkdir()
        self.src = self.repo / "labels.py"
        self.src.write_text("def label(items):\n    return str(len(items))\n")
        self.git("init", "-b", "main", "--template=")
        self.git("add", "labels.py")
        self.git("commit", "-m", "test: seed labels-astra")
        self.index = (self.repo / ".git/index").read_bytes()
        self.lab = ProjectLab(Project(self.repo, home / "tasks"))
        self.addCleanup(self.lab.close)
        self.query = self.enterContext(patch("project_model.query"))
        self.query.side_effect = [
            (
                {
                    "goal": "显示数量",
                    "behavior": "显示条目数",
                    "non_goals": "不改格式",
                    "acceptance": "一项显示1",
                    "question": "",
                },
                None,
            ),
            (
                {
                    "goal": "显示数量",
                    "behavior": "加单位",
                    "non_goals": "不改其他函数",
                    "acceptance": "一项显示1条",
                    "question": "",
                },
                None,
            ),
            (
                {"edits": [{"old": "return str(len(items))", "new": 'return str(len(items)) + "条"'}]},
                None,
            ),
        ]
        self.act("select", file="labels.py")

    def git(self, *args):
        return subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
            cwd=self.repo,
            env=environment(self.repo.parent),
            capture_output=True,
            check=True,
            text=True,
        ).stdout.strip()

    def act(self, action, **kw):
        return self.lab.action({"action": action, "revision": self.lab.revision, **kw})

    def await_phase(self, phase):
        self.lab.worker.join(10)
        s = self.lab.state()
        self.assertEqual(s["phase"], phase, s["error"])
        return s

    def ready(self):
        for phrase in ("请显示条目数量", "每个数字后面加上条作为单位"):
            rev = self.act("listen")["revision"]
            self.lab.recognize(rev, b"00", lambda _, text=phrase: text)
            self.act("draft")
            state = self.await_phase("AWAITING_APPROVAL")
            self.assertNotIn("def label", self.query.call_args.args[0])
        self.assertEqual(state["previous"]["behavior"], "显示条目数")
        self.assertEqual(self.git("branch", "--format=%(refname:short)"), "main")
        self.assertEqual((self.repo / ".git/index").read_bytes(), self.index)
        self.assertEqual(self.query.call_count, 2)
        return state["base"]

    def test_full_history_and_source_isolation(self):
        base = self.ready()
        self.act("approve")
        preview = self.await_phase("PREVIEW_ALIGN")
        self.assertIn("def label", self.query.call_args.args[0])
        self.assertIn(' + "条"', preview["diff"])
        self.assertEqual(self.git("rev-parse", preview["branch"]), base)
        result = self.act("commit")
        self.assertEqual(result["phase"], "COMMITTED", result["error"])
        self.lab.close()
        self.assertEqual(self.git("rev-parse", result["branch"]), result["commit"])
        self.assertEqual(self.git("rev-parse", result["branch"] + "^"), base)
        self.assertIn(' + "条"', self.git("show", result["commit"] + ":labels.py"))
        self.assertEqual(self.git("rev-parse", "HEAD"), base)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual((self.repo / ".git/index").read_bytes(), self.index)

    def test_source_drift_before_approval_blocks_code_call(self):
        self.ready()
        self.src.write_text("# user edit\n")
        with self.assertRaises(LabError):
            self.act("approve")
        self.assertEqual(self.query.call_count, 2)
        self.assertEqual(self.git("branch", "--format=%(refname:short)"), "main")
