"""Exercise both approval gates using real Git, Vite, HTTP and fake subscription turns."""

import json
import os
import shutil
import threading
import unittest
from unittest.mock import patch
from urllib.request import urlopen

import project_vite
import test_project_stack
from project import ProjectLab
from project_git import Project, git
from project_vite import configure
from provider import LabError

HANDLER = "export default () => Response.json({number:1})"


class JointTests(unittest.TestCase):
    def setUp(self):
        f = self.f = test_project_stack.StackTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        (f.app / "vite.config.mjs").write_text("export default {}")
        (f.repo / f.api).write_text(HANDLER)
        f.seed()
        self.project = Project(f.repo, f.tasks, dynamic=True)
        configure(self.project, "apps/shop", stack=True, api_entry=f.api)
        self.lab = ProjectLab(self.project)
        self.lab.origin = "http://127.0.0.1:42639"
        self.addCleanup(self.lab.close)
        self.enterContext(patch("project_vite.shutil.which", return_value=shutil.which("node")))
        self.query = self.enterContext(patch("project_model.query"))
        self.assertNotIn("listen", self.action("select", file=f.src)["actions"])
        self.assertNotIn("listen", self.action("select", file=f.api)["actions"])
        self.action("select", files=[f.src, f.api])

    def action(self, kind, **kwargs):
        return self.lab.action(dict(action=kind, revision=self.lab.revision, **kwargs))

    def wait(self, phase):
        self.lab.worker.join(20)
        self.assertFalse(self.lab.worker.is_alive())
        state = self.lab.state()
        self.assertEqual(state["phase"], phase, state["error"])
        return state

    def propose(self, old="number:1", new="number:2", ui=None):
        self.lab.recognize(self.action("listen")["revision"], b"00", lambda _: "修改数值")
        spec = {
            "goal": "数值",
            "behavior": "修改",
            "non_goals": "无",
            "acceptance": "生效",
            "question": "",
        }
        self.query.return_value = (spec, None)
        self.action("draft")
        state = self.wait("AWAITING_APPROVAL")
        if not state["iteration"]:
            self.assertFalse(self.f.tasks.exists())
        changes = []
        if old:
            changes.append({"file": self.f.api, "edits": [{"old": old, "new": new}]})
        if ui:
            changes.append({"file": self.f.src, "edits": [{"old": "export default 1", "new": ui}]})
        self.query.return_value = ({"changes": changes}, None)
        self.action("approve")
        pending = self.wait("AWAITING_RUN")
        self.assertEqual(pending["actions"], ["run", "reject"])
        self.assertNotIn("commit", pending["actions"])
        return pending

    def publish(self):
        count = self.query.call_count
        self.action("run")
        state = self.wait("PREVIEW_ALIGN")
        self.assertEqual(self.query.call_count, count)
        self.assertNotIn("candidate", state)
        return state

    def check_value(self, state, expected):
        with urlopen(state["dev_url"] + "api/number", timeout=4) as response:
            self.assertEqual(json.load(response), {"number": expected})

    def test_candidate_is_read_only_reject_consumes_revision(self):
        state = self.propose(ui="document.title='updated'")
        self.assertFalse(state["iteration"] or state["dev_url"] or state["diff"])
        self.assertIsNone(self.lab.runtime)
        self.assertFalse(self.lab.task.link)
        self.assertEqual((self.lab.task.path / self.f.api).read_text(), HANDLER)
        self.assertEqual(git(self.lab.task.path, "diff"), b"")
        self.assertIn("number:2", state["candidate"]["source"])
        self.assertIn("updated", state["candidate"]["diff"])
        state["candidate"]["source"] = "tampered"
        self.assertNotIn("tampered", self.lab.state()["candidate"]["source"])
        for action, fields in (("commit", {}), ("run", {"source": HANDLER})):
            with self.assertRaises(LabError):
                self.action(action, **fields)
        rejected = self.action("reject")
        self.assertEqual(rejected["actions"], ["discard"])
        self.assertNotIn("candidate", rejected)
        with self.assertRaises(LabError):
            self.lab.action({"action": "run", "revision": state["revision"]})
        self.action("discard")
        self.assertFalse(list(self.f.tasks.iterdir()))

    def test_preview_chat_then_correction_needs_both_approvals(self):
        self.lab.realtime = "local"
        self.lab.stream_notes = True
        self.propose()
        first = self.publish()
        self.check_value(first, 2)
        count = self.query.call_count
        card = first["spec"]

        def clarify(notes, previous, scope, turn):
            self.assertEqual(scope, self.lab.scope)
            self.assertEqual(previous, card)
            if notes == ["你觉得呢"]:
                return None, "试试现在的效果", None
            return dict(card, behavior="显示三", acceptance="值是三"), "改成三", None

        self.lab.clarifier = clarify
        self.action("clarify", notes=["你觉得呢"])
        chat = self.wait("PREVIEW_ALIGN")
        self.assertEqual(chat["spec"], card)
        self.assertEqual(chat["dev_url"], first["dev_url"])
        self.action("clarify", notes=["改成三"])
        draft = self.wait("AWAITING_APPROVAL")
        self.assertNotIn("commit", draft["actions"])
        self.assertEqual(draft["spec"]["behavior"], "显示三")
        self.check_value(draft, 2)
        self.assertEqual(self.query.call_count, count)
        edits = [{"old": "number:2", "new": "number:3"}]
        self.query.return_value = ({"changes": [{"file": self.f.api, "edits": edits}]}, None)
        self.action("approve")
        candidate = self.wait("AWAITING_RUN")
        self.check_value(candidate, 2)
        final = self.publish()
        self.assertEqual(final["worktree"], first["worktree"])
        self.assertEqual(final["iteration"], 2)
        self.check_value(final, 3)
        self.assertFalse(final["commit"])
        self.assertEqual((self.f.repo / self.f.api).read_text(), HANDLER)
        self.action("discard")

    def test_external_change_before_run_freezes_without_execution(self):
        self.propose()
        (self.lab.task.path / self.f.api).write_text("throw Error()")
        self.action("run")
        state = self.wait("FAILED")
        self.assertFalse(state["actions"])
        self.assertNotIn("candidate", state)
        self.assertIsNone(self.lab.runtime)

    def test_later_reject_failed_worker_bad_compile_then_resume(self):
        self.propose()
        live = self.publish()
        self.check_value(live, 2)
        for old, new, ui in [
            (None, None, "export default 3"),
            ("number:2", "number:missing(", None),
            ("number:2", "number:4", "export default ("),
        ]:
            candidate = self.propose(old, new, ui)
            if old:
                self.action("run")
                failed = self.wait("FAILED")
            else:
                self.assertFalse(candidate["candidate"]["api_changed"])
                failed = self.action("reject")
            self.assertNotIn("candidate", failed)
            self.assertEqual(failed["actions"], ["resume", "discard"])
            self.assertEqual(live["diff"], self.action("resume")["diff"])
            self.check_value(live, 2)
        self.action("discard")

    def test_stop_after_preparation_retires_only_candidate(self):
        self.propose()
        live = self.publish()
        self.propose("number:2", "number:3")
        ready, finish = threading.Event(), threading.Event()
        prepare = self.lab.runtime.prepare

        def delay(changes, cancel):
            prepare(changes, cancel)
            ready.set()
            finish.wait(10)

        with patch.object(self.lab.runtime, "prepare", delay):
            self.action("run")
            try:
                self.assertTrue(ready.wait(12))
                self.assertTrue(self.lab.runtime.staged)
                self.action("stop")
            finally:
                finish.set()
            self.wait("CANCELLED")
        self.assertFalse(self.lab.runtime.staged)
        self.assertEqual(self.action("resume")["diff"], live["diff"])
        self.check_value(live, 2)
        self.action("discard")

    def test_lost_stage_receipt_freezes_both_versions(self):
        self.propose()
        self.publish()
        self.propose("number:2", "number:3")
        original = project_vite._exchange

        def lose(proc, message, *args):
            reply = original(proc, message, *args)
            return b"unknown\n" if "stageApi" in message else reply

        with patch("project_vite._exchange", lose):
            self.action("run")
            self.assertFalse(self.wait("FAILED")["actions"])
        self.assertIsNone(self.lab.runtime)
        self.assertIn("number:2", (self.lab.task.path / self.f.api).read_text())

    def test_stop_drains_rejected_stage_without_abort(self):
        self.check_inflight_stop(rejected=True)

    def test_stop_drains_staged_then_waits_for_one_abort(self):
        self.check_inflight_stop()

    def test_stop_freezes_on_bad_abort_receipt(self):
        self.check_inflight_stop(bad_abort=True)

    def check_inflight_stop(self, *, rejected=False, bad_abort=False):
        self.propose()
        live = self.publish()
        if rejected:
            self.propose("export default", "throw Error(); export default")
        else:
            self.propose("number:2", "number:3")
        runtime = self.lab.runtime
        fd = runtime.proc.stdout.fileno()
        read, exchange = os.read, project_vite._exchange
        waiting, release = threading.Event(), threading.Event()
        commands, before_abort_ack = [], []

        def record(proc, message, *args):
            commands.append(next(iter(message)))
            return exchange(proc, message, *args)

        def before_read(channel, size):
            if channel != fd or not commands or threading.current_thread() is not self.lab.worker:
                return read(channel, size)
            if commands == ["stageApi"]:
                # Node has replied. Python has not consumed a single byte yet.
                waiting.set()
                release.wait(10)
            if commands[-1] == "abortApi":
                snapshot = self.lab.state()
                before_abort_ack.append((snapshot["phase"], snapshot["actions"], runtime.staged))
                if bad_abort:
                    return b"staged\n"
            return read(channel, size)

        with (
            patch.object(project_vite, "_exchange", record),
            patch.object(os, "read", before_read),
            patch.object(self.lab.task, "apply", wraps=self.lab.task.apply) as apply,
        ):
            revision = self.action("run")["revision"]
            try:
                self.assertTrue(waiting.wait(12))
                stop = {"action": "stop", "revision": revision}
                self.assertEqual(self.lab.action(stop)["phase"], "STOPPING")
                with self.assertRaises(LabError):
                    self.lab.action(stop)
                self.assertEqual(self.lab.state()["actions"], [])
                self.assertEqual(commands, ["stageApi"])
            finally:
                release.set()
            result = self.wait("FAILED" if bad_abort else "CANCELLED")
        apply.assert_not_called()
        self.assertEqual(commands, ["stageApi"] if rejected else ["stageApi", "abortApi"])
        self.assertEqual(before_abort_ack, [] if rejected else [("STOPPING", [], True)])
        self.assertFalse(runtime.staged)
        self.assertEqual(result["diff"], live["diff"])
        if bad_abort:
            self.assertFalse(result["dev_url"] or result["actions"])
            self.assertTrue(self.lab.task.path.is_dir())
        else:
            self.assertEqual(result["actions"], ["resume", "discard"])
            self.check_value(self.action("resume"), 2)
