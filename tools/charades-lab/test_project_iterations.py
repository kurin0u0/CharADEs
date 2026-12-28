"""Feedback through a real ProjectLab and Git worktree. Only model replies are scripted."""

import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from project import ProjectLab
from project_git import Project, git
from provider import Cancelled, ExitUnconfirmed, LabError

CSS, HTML = "theme.css", "index.html"
FILES = [CSS, HTML]
CARD = {
    "goal": "更新标题",
    "behavior": "今日计划，蓝色",
    "non_goals": "不改布局",
    "acceptance": "蓝色标题显示今日计划",
    "question": "",
}


def change(file, old, new):
    return {"file": file, "edits": [{"old": old, "new": new}]}


class IterationTests(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.repo = home / "source"
        self.repo.mkdir()
        git(self.repo, "init", "--template=", "-b", "main")
        (self.repo / HTML).write_text('<link rel="stylesheet" href="theme.css"><h1>旧标题</h1>\n')
        (self.repo / CSS).write_text("h1 { color: red; }\n")
        for name in ("other.html", "a.js", "b.js", "c.js"):
            (self.repo / name).write_text("unselected\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "test: seed preview-astra")
        self.project = Project(self.repo, home / "tasks", web=True)
        self.query = self.enterContext(patch("project_model.query"))

    def new_session(self):
        self.lab = ProjectLab(self.project)
        self.addCleanup(self.lab.close)
        self.act("select", files=FILES)

    def act(self, action, **fields):
        return self.lab.action({"action": action, "revision": self.lab.revision, **fields})

    def reject(self, action, **fields):
        before = self.lab.state()
        with self.assertRaises(LabError):
            self.act(action, **fields)
        self.assertEqual(self.lab.state(), before)

    def wait(self, phase):
        self.lab.worker.join(10)
        state = self.lab.state()
        self.assertEqual(state["phase"], phase, state["error"])
        return state

    def draft(self, **fields):
        card = CARD | fields
        rev = self.act("listen")["revision"]
        self.lab.recognize(rev, b"00", lambda _: card["behavior"])
        self.query.return_value = card, None
        self.act("draft")
        return self.wait("AWAITING_APPROVAL")

    def approve(self, *changes, phase="PREVIEW_ALIGN"):
        self.query.return_value = {"changes": list(changes)}, None
        self.act("approve")
        return self.wait(phase)

    def payload(self):
        return json.loads(self.query.call_args.args[0].rsplit("\n", 1)[1])

    def first(self):
        card = self.draft()
        self.assertEqual(card["selected"], FILES)
        self.assertEqual(card["file"], CSS)
        self.assertEqual(card["spec"]["scope"], "\n".join(FILES))
        self.assertEqual(
            self.payload(), {"files": FILES, "transcript": CARD["behavior"], "previous": None}
        )
        self.assertEqual(card["worktree"], "")
        state = self.approve(change(HTML, "旧标题", "今日计划"), change(CSS, "red", "blue"))
        self.assertEqual(state["iteration"], 1)
        self.assertIn("今日计划", state["preview"])
        self.assertIn("color: blue", state["preview"])
        return state

    def test_scope_and_two_rounds_one_commit(self):
        self.new_session()
        for files in (
            [],
            CSS,
            [CSS, CSS],
            [HTML, "other.html"],
            [*FILES, "a.js", "b.js", "c.js"],
            ["../a.js"],
            [None],
        ):
            self.reject("select", files=files)
        self.reject("select", files=FILES, file=HTML)
        first = self.first()
        prompt = self.draft(behavior="颜色再深点", question="要什么颜色？")
        self.reject("approve")
        self.draft(behavior="只改成藏蓝色")
        feedback = {"iteration": 1, "entry": HTML, "spec": first["spec"], "diff": first["diff"]}
        self.assertEqual(self.payload()["feedback"], feedback)
        self.assertEqual(self.payload()["previous"], prompt["spec"])
        self.reject("approve", revision=prompt["revision"])
        self.reject("select", file="a.js")
        self.reject("reset")
        second = self.approve(change(CSS, "blue", "navy"))
        self.assertEqual(self.query.call_count, 5)
        sources = self.payload()["source"]
        self.assertEqual(set(sources), set(FILES))
        self.assertIn("今日计划", sources[HTML])
        self.assertIn("blue", sources[CSS])
        self.assertEqual(second["iteration"], 2)
        self.assertEqual(second["worktree"], first["worktree"])
        self.assertEqual(second["branch"], first["branch"])
        self.assertIn("今日计划", second["preview"])
        self.assertIn("color: navy", second["preview"])
        self.reject("commit", revision=first["revision"])
        result = self.act("commit")
        self.assertEqual(result["phase"], "COMMITTED", result["error"])
        sha, base = result["commit"], first["base"]
        self.assertEqual(git(self.repo, "rev-parse", result["branch"]).decode().strip(), sha)
        self.assertEqual(git(self.repo, "show", "-s", "--format=%P", sha).decode().strip(), base)
        self.assertEqual(git(self.repo, "diff", base, sha).decode(), second["diff"])
        self.assertEqual(git(self.repo, "rev-parse", "HEAD").decode().strip(), base)
        self.assertEqual(git(self.repo, "status", "--porcelain"), b"")
        self.reject("commit")
        reset = self.act("reset")
        self.assertEqual((reset["selected"], reset["iteration"], reset["preview"]), (FILES, 0, ""))

    def test_cancel_stop_bad_edits_resume_and_discard(self):
        self.new_session()
        first = self.first()
        self.act("listen")
        self.act("cancel")
        self.reject("commit")
        self.reject("select", file="a.js")
        self.act("resume")
        self.assertEqual(self.query.call_count, 2)
        self.draft(behavior="调整颜色")
        entered = threading.Event()

        def pause(_prompt, _schema, cancel):
            entered.set()
            cancel.wait(5)
            raise Cancelled()

        self.query.side_effect = pause
        self.act("approve")
        self.assertTrue(entered.wait(5))
        self.act("stop")
        self.wait("CANCELLED")
        self.query.side_effect = None
        self.act("resume")
        self.draft(behavior="只调颜色")
        self.approve(change(CSS, "blue", "navy"), change("a.js", "unselected", "bad"), phase="FAILED")
        restored = self.act("resume")
        for key in ("spec", "preview", "diff", "iteration", "worktree"):
            self.assertEqual(restored[key], first[key])
        self.assertEqual(self.query.call_count, 6)
        self.assertEqual(self.act("discard")["phase"], "ROLLED_BACK")
        self.assertFalse(Path(first["worktree"]).exists())
        self.assertEqual(git(self.repo, "branch", "--format=%(refname:short)"), b"main\n")

    def test_external_change_and_unknown_exit_permanently_freeze(self):
        for action in ("resume", "commit", "discard", "approve"):
            with self.subTest(action=action):
                self.new_session()
                first = self.first()
                extra = Path(first["worktree"]) / "manual.txt"
                if action == "resume":
                    self.act("listen")
                    self.act("cancel")
                if action == "approve":
                    self.draft(behavior="调整颜色")
                    self.query.side_effect = ExitUnconfirmed()
                else:
                    extra.touch()
                revision = self.lab.revision
                result = self.act(action)
                if action == "approve":
                    result = self.wait("FAILED")
                else:
                    extra.unlink()
                self.assertEqual(result["phase"], "FAILED")
                self.assertGreater(result["revision"], revision)
                self.assertEqual(result["actions"], [])
                self.assertFalse(result["can_discard"])
                self.assertEqual(result["worktree"], first["worktree"])
                for blocked in ("resume", "commit", "discard", "reset"):
                    self.reject(blocked)

    def test_single_html_feedback_never_expands_to_linked_sheets(self):
        self.new_session()
        self.act("select", file=HTML)
        self.draft(behavior="替换旧标题")
        for i, (old, new) in enumerate([("旧标题", "明天"), ("明天", "今天")], 1):
            if i == 2:
                self.draft(behavior="改为今天")
                self.assertEqual(self.payload()["feedback"]["iteration"], 1)
            self.query.return_value = {"edits": [{"old": old, "new": new}]}, None
            self.act("approve")
            state = self.wait("PREVIEW_ALIGN")
            self.assertEqual(state["iteration"], i)
            self.assertIn(f"<h1>{new}</h1>", state["preview"])
            self.assertNotIn("color: red", self.payload()["source"])
            self.assertNotIn("color: red", state["preview"])
        self.assertEqual(self.act("discard")["phase"], "ROLLED_BACK")

    def test_modified_worktree_blocks_feedback_before_dispatch(self):
        self.new_session()
        first = self.first()
        (Path(first["worktree"]) / CSS).write_text("/* manual change */")
        count = self.query.call_count
        rev = self.act("listen")["revision"]
        self.lab.recognize(rev, b"00", lambda _: "再改标题")
        self.act("draft")
        self.assertEqual(self.wait("FAILED")["actions"], [])
        self.assertEqual(self.query.call_count, count)
