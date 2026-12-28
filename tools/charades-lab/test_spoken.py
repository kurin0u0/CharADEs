"""No subscription or audio hardware needed."""

import json
import subprocess
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from provider import Cancelled, LabError
from spoken import (
    SpokenLab,
    candidate,
    generate,
    login,
    parse_request,
    receipt,
    subscription_env,
)

SAY = "计数器每次加三，最多加到十。"
LINE = "return min(value + 3, 10)"
USAGE = {"input_tokens": 88, "output_tokens": 12}
START = {"type": "turn.started"}
MESSAGE = {
    "type": "item.completed",
    "item": {"type": "agent_message", "text": json.dumps({"code": LINE})},
}
END = {"type": "turn.completed", "usage": USAGE}


def stream(*events):
    return "\n".join(json.dumps(event) for event in events)


class ContractTests(unittest.TestCase):
    def test_full_utterance_only(self):
        self.assertEqual(parse_request(SAY), (3, 10))
        self.assertEqual(parse_request("每次加5最多加到20"), (5, 20))
        for phrase in (
            "不要" + SAY,
            SAY + "不要提交",
            "确认并提交",
            "每次加三上线时",
            "每次加三",
            "每次加8最多加到10",
        ):
            self.assertIsNone(parse_request(phrase))

    def test_generate_rejects_invalid_inputs_before_login(self):
        with patch("spoken.find_codex") as find:
            for step, limit in (("3", 10), (True, 20), (3, 30), (4, 10), (3, 10.0)):
                with self.assertRaises(LabError):
                    generate(step, limit, threading.Event())
            find.assert_not_called()

    def test_only_chatgpt_login(self):
        with patch.dict("os.environ", {"OPENAI_API_KEY": "dummy", "CODEX_API_KEY": "dummy"}):
            self.assertEqual(set(subscription_env()), {"HOME", "PATH", "LC_ALL"})
        login(0, "", "Logged in using ChatGPT\n")
        for value in ("Logged in using an API key", "Not logged in", ""):
            with self.assertRaises(LabError):
                login(0, "", value)

    def test_receipt_requires_one_clean_turn(self):
        self.assertEqual(receipt(0, stream(START, MESSAGE, END), ""), (LINE, USAGE))
        for items in [
            (START, END),
            (START, MESSAGE, MESSAGE, END),
            (START, MESSAGE),
            (MESSAGE, START, END),
            (START, {"type": "item.started", "item": {"type": "command_execution"}}, MESSAGE, END),
            (START, {"type": "error"}, MESSAGE, END),
            (START, MESSAGE, END, END),
        ]:
            with self.assertRaises(LabError):
                receipt(0, stream(*items), "")
        for text in ("bad", '{"code":"a","code":"b"}', '{"code":false}', '{"code":"x","tool":"y"}'):
            with self.assertRaises(LabError):
                receipt(
                    0,
                    stream(START, dict(MESSAGE, item={"type": "agent_message", "text": text}), END),
                    "",
                )

    def test_exact_code_boundary(self):
        self.assertIn(LINE.encode(), candidate(LINE, 3, 10))
        for bad in (
            LINE + "\n    pass",
            LINE + " # comment",
            LINE.replace("10", "20"),
            "return value",
            "",
        ):
            with self.assertRaises(LabError):
                candidate(bad, 3, 10)


class SpokenTests(unittest.TestCase):
    def setUp(self):
        dest = tempfile.TemporaryDirectory()
        self.addCleanup(dest.cleanup)
        self.lab = SpokenLab()
        self.lab.exports = Path(dest.name)
        self.addCleanup(self.lab.close)
        turn = patch("spoken.generate", return_value=(LINE, USAGE))
        self.generate = turn.start()
        self.addCleanup(turn.stop)

    def send(self, action, revision=None):
        return self.lab.action(
            {"action": action, "revision": self.lab.revision if revision is None else revision}
        )

    def dictate(self, text=SAY):
        revision = self.send("listen")["revision"]
        return self.lab.recognize(revision, b"00", lambda _: text)

    def preview(self):
        self.dictate()
        self.send("approve")
        self.lab.worker.join(5)
        self.assertEqual(self.lab.phase, "PREVIEW_ALIGN", self.lab.error)

    def test_correction_and_invalid_draft_invalidate_approval(self):
        before = self.dictate()["revision"]
        self.dictate("不要" + SAY)
        for rev in (before, None):
            with self.assertRaises(LabError):
                self.send("approve", rev)
        with self.assertRaises(LabError):
            self.lab.action({"action": "revise", "step": 5, "revision": self.lab.revision})
        self.assertIsNone(self.lab.task)
        self.generate.assert_not_called()

    def test_late_recognition_cannot_revive_cancelled_revision(self):
        v = self.send("listen")["revision"]

        def late(_):
            self.send("cancel", v)
            return SAY

        with self.assertRaises(LabError):
            self.lab.recognize(v, b"00", late)
        self.assertIsNone(self.lab.state()["step"])
        self.assertGreater(self.lab.revision, v)
        with self.assertRaises(LabError):
            self.lab.recognize(v, b"00", lambda _: SAY)

    def test_single_dispatch_and_no_transcript(self):
        v = self.dictate()["revision"]

        def approve(_):
            try:
                self.send("approve", v)
                return 1
            except LabError:
                return 0

        with ThreadPoolExecutor(8) as pool:
            self.assertEqual(sum(pool.map(approve, range(32))), 1)
        self.lab.worker.join(5)
        self.generate.assert_called_once_with(3, 10, self.lab.cancel)
        self.assertEqual(self.lab.state()["usage"], USAGE)
        self.send("discard")
        self.assertFalse(self.lab.task.exists())

    def test_wrong_candidate_never_reaches_file(self):
        self.generate.return_value = ("return value", None)
        self.dictate()
        self.send("approve")
        self.lab.worker.join(5)
        self.assertEqual(self.lab.phase, "FAILED")
        self.assertEqual(self.lab.git(self.lab.task, "status", "--porcelain"), "")
        with self.assertRaises(LabError):
            self.send("commit")

    def test_stop_and_discard(self):
        started = threading.Event()

        def waiting(step, limit, cancel):
            started.set()
            cancel.wait(3)
            raise Cancelled()

        self.generate.side_effect = waiting
        self.dictate()
        self.send("approve")
        self.assertTrue(started.wait(3))
        self.send("stop")
        self.lab.worker.join(2)
        self.assertEqual(self.lab.phase, "CANCELLED")
        self.assertEqual(self.send("discard")["phase"], "ROLLED_BACK")

    def test_bundle_survives_close(self):
        self.preview()
        state = self.send("commit")
        with self.assertRaises(LabError):
            self.send("commit")
        self.assertEqual(state["phase"], "COMMITTED")
        self.lab.close()
        dst = self.lab.exports / "restored"
        subprocess.run(
            ["git", "-c", "core.hooksPath=/dev/null", "clone", "-q", state["bundle"], str(dst)],
            check=True,
        )
        self.assertEqual(self.lab.git(dst, "rev-parse", "--short=7", "HEAD"), state["commit"])
        self.assertIn(LINE, (dst / "counter.py").read_text())

    def test_preserve_committed_worktree_on_export_error(self):
        self.preview()
        with patch.object(self.lab, "_export", side_effect=OSError):
            state = self.send("commit")
        self.assertEqual(state["phase"], "FAILED")
        self.assertTrue(state["commit"])
        self.assertFalse(state["bundle"])
        for action in ("commit", "discard", "reset"):
            with self.assertRaises(LabError):
                self.send(action)
        self.lab.close()
        self.assertTrue(self.lab.task.exists())
        self.lab.keep = False

    def test_retain_result_on_post_commit_check_failure(self):
        self.preview()
        original = self.lab.git

        def fail_after_commit(*args):
            result = original(*args)
            if args[1] == "commit":
                raise OSError("lost commit response")
            return result

        with patch.object(self.lab, "git", side_effect=fail_after_commit):
            state = self.send("commit")
        self.assertEqual(state["phase"], "FAILED")
        self.assertTrue(state["commit"])
        self.assertTrue(self.lab.keep)
        self.lab.keep = False

    def test_tamper_blocks_commit(self):
        self.preview()
        (self.lab.task / "counter.py").write_text("changed")
        self.assertEqual(self.send("commit")["phase"], "FAILED")
        self.assertFalse(self.lab.state()["bundle"])
