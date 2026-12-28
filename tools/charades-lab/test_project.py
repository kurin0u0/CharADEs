"""Approval transitions. All speech and model calls are local substitutes."""

import shutil
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

from project import ProjectLab, syntax
from provider import ExitUnconfirmed, LabError

SPEC = {
    "goal": "解释等待时间",
    "scope": "ui.py",
    "behavior": "显示已用秒数",
    "non_goals": "保留顺序",
    "acceptance": "一秒后显示 1",
    "question": "",
}
USAGE = {"input_tokens": 21, "output_tokens": 8}


class StateTests(unittest.TestCase):
    def setUp(self):
        self.project = Mock(root=Path("/example"), base="a" * 40, files=["ui.py", "b.js"])
        self.task = self.project.task.return_value
        self.task.configure_mock(
            path=Path("/external/voice"), branch="feat/voice-test-astra", can_discard=True
        )
        self.task.start.return_value = "t = 0"
        self.task.apply.return_value = "+ t = 1"
        self.task.commit.return_value = "b" * 40
        self.lab = ProjectLab(self.project)
        self.draft = self.enterContext(patch("project.draft", return_value=(SPEC.copy(), USAGE)))
        self.edit = self.enterContext(patch("project.edit", return_value=("t = 1", USAGE)))
        self.addCleanup(self.lab.close)
        self.act("select", file="ui.py")

    def act(self, action, **kw):
        return self.lab.action({"action": action, "revision": self.lab.revision, **kw})

    def wait(self, phase):
        self.lab.worker.join(3)
        state = self.lab.state()
        self.assertEqual(state["phase"], phase, state["error"])
        return state

    def hear(self, text="任务每一行都加上秒数"):
        rev = self.act("listen")["revision"]
        return self.lab.recognize(rev, b"00", lambda _: text)

    def card(self):
        self.hear()
        self.act("draft")
        return self.wait("AWAITING_APPROVAL")

    def test_consent_is_bound_to_step_and_revision(self):
        for args in ({"file": "../ui.py"}, {"file": "ui.py", "command": "run"}, {"file": 1}):
            with self.assertRaises(LabError):
                self.act("select", **args)
        with self.assertRaises(LabError):
            self.act("listen", revision=True)
        self.hear("确认并提交")
        self.draft.assert_not_called()
        with self.assertRaises(LabError):
            self.act("approve")
        self.draft.return_value = ({**SPEC, "question": "请描述需求。"}, None)
        self.act("draft")
        self.wait("AWAITING_APPROVAL")
        with self.assertRaises(LabError):
            self.act("approve")
        self.edit.assert_not_called()
        self.project.task.assert_not_called()

    def test_revision_and_cancel_do_not_restore_consent(self):
        old = self.card()
        self.act("listen")
        self.act("cancel")
        with self.assertRaises(LabError):
            self.act("approve")
        self.draft.return_value = ({**SPEC, "behavior": "保留一位小数"}, USAGE)
        new = self.card()
        self.assertEqual(self.draft.call_args.args[2], SPEC)
        self.assertEqual(new["previous"], SPEC)
        self.assertNotEqual(new["spec"], new["previous"])
        with self.assertRaises(LabError):
            self.act("approve", revision=old["revision"])
        clean = self.act("select", file="b.js")
        self.assertIsNone(clean["previous"])
        self.assertIsNone(clean["spec"])
        self.assertFalse(clean["transcript"])
        self.project.task.assert_not_called()

    def test_cancel_during_decode_and_long_transcript(self):
        def late(_):
            self.act("cancel")
            return "旧要求"

        rev = self.act("listen")["revision"]
        with self.assertRaises(LabError):
            self.lab.recognize(rev, b"00", late)
        for text in ("  ", "a" * 501):
            self.assertEqual(self.hear(text)["phase"], "IDLE")
            with self.assertRaises(LabError):
                self.act("draft")

    def test_decoder_interrupt_releases_take(self):
        rev = self.act("listen")["revision"]
        with self.assertRaises(KeyboardInterrupt):
            self.lab.recognize(rev, b"00", Mock(side_effect=KeyboardInterrupt))
        self.assertFalse(self.lab.state()["decoding"])
        self.assertEqual(self.hear()["phase"], "TRANSCRIBED")

    def test_stop_both_stages_and_discard(self):
        def stopped(*args):
            entered.set()
            args[-1].wait(2)
            return output

        for fn, output, kind in [
            (self.draft, (SPEC.copy(), USAGE), "draft"),
            (self.edit, ("t=1", None), "approve"),
        ]:
            entered = threading.Event()
            if kind == "draft":
                self.hear()
            else:
                self.card()
            fn.side_effect = stopped
            self.act(kind)
            self.assertTrue(entered.wait(2))
            self.act("stop")
            self.wait("CANCELLED")
            fn.side_effect = None
            if kind == "approve":
                self.task.apply.assert_not_called()
                self.act("discard")
                self.task.discard.assert_called_once()
            self.act("reset")

    def test_stop_unknown_blocks_reset_and_discard(self):
        self.draft.side_effect = ExitUnconfirmed("进程待核对")
        self.hear()
        self.act("draft")
        self.wait("FAILED")
        for kind in ("discard", "reset", "approve"):
            with self.assertRaises(LabError):
                self.act(kind)

    def test_exactly_one_approval_and_commit(self):
        rev = self.card()["revision"]

        def approve(_):
            try:
                self.act("approve", revision=rev)
                return True
            except LabError:
                return False

        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(approve, range(4))), 1)
        state = self.wait("PREVIEW_ALIGN")
        self.assertEqual(state["diff"], "+ t = 1")
        self.assertEqual(len(state["usage"]), 2)
        self.edit.assert_called_once()
        self.task.commit.assert_not_called()
        self.assertEqual(self.act("commit")["commit"], "b" * 40)
        with self.assertRaises(LabError):
            self.act("commit")
        self.task.commit.assert_called_once()
        self.act("reset")
        self.task.discard.assert_not_called()

    def test_rejected_source_allows_reselection(self):
        self.card()
        self.task.started = False
        self.task.start.side_effect = LabError("源码格式无效")
        self.act("approve")
        self.assertEqual(self.wait("FAILED")["worktree"], "")
        self.act("reset")
        self.assertEqual(self.act("select", file="b.js")["file"], "b.js")
        self.edit.assert_not_called()

    def test_invalid_candidate_never_installed(self):
        self.card()
        self.edit.return_value = ("def broken(", USAGE)
        self.act("approve")
        self.wait("FAILED")
        self.task.apply.assert_not_called()
        self.act("discard")

    def test_unknown_commit_or_cleanup_never_retries(self):
        self.card()
        self.act("approve")
        self.wait("PREVIEW_ALIGN")
        self.task.commit.side_effect = OSError("sensitive")
        state = self.act("commit")
        self.assertEqual(state["phase"], "FAILED")
        self.assertNotIn("sensitive", state["error"])
        self.assertFalse(state["can_discard"])
        for kind in ("discard", "commit", "reset"):
            with self.assertRaises(LabError):
                self.act(kind)
        self.lab.close()
        self.task.discard.assert_not_called()


class SyntaxTests(unittest.TestCase):
    def test_no_execution(self):
        syntax("example.py", "raise RuntimeError()")
        with self.assertRaises(LabError):
            syntax("example.py", "return 1")
        with patch("project.shutil.which", return_value=None), self.assertRaises(LabError):
            syntax("example.js", "throw Error()")

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_js_modes(self):
        syntax("demo.mjs", "export const x = 1; throw Error();")
        syntax("demo.cjs", "module.exports = 3; throw Error();")
        with self.assertRaises(LabError):
            syntax("demo.cjs", "export const x = 1;")
