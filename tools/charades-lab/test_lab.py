"""M1 state machine, git and localhost checks. All repositories are disposable."""

import http.client
import json
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from lab import COUNTER, Lab, LabError
from provider import ExitUnconfirmed, find_codex, scripted_model
from serve import LocalServer


class GateTests(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        self.addCleanup(self.lab.close)

    def send(self, action, **kw):
        return self.lab.action({"action": action, "revision": self.lab.revision, **kw})

    def refs(self):
        return (
            self.lab.git(self.lab.source, "for-each-ref"),
            self.lab.git(self.lab.source, "worktree", "list", "--porcelain"),
        )

    def test_worker_start_failure_is_terminal_and_discardable(self):
        before = self.refs()
        with (
            patch("lab.threading.Thread.start", side_effect=RuntimeError("can't start new thread")),
            patch("lab.codex_turn") as turn,
        ):
            state = self.send("approve")
            self.assertEqual("FAILED", state["phase"])
            self.assertEqual("failed", state["events"][-1]["type"])
            self.assertTrue(state["error"])
            self.assertFalse(state["branch"])
            self.assertIsNone(self.lab.worker)
            with self.assertRaises(LabError):
                self.send("approve")
            self.assertEqual("ROLLED_BACK", self.send("discard")["phase"])
            self.assertEqual(before, self.refs())
            turn.assert_not_called()

    def test_stale_approval_and_bad_inputs_cannot_write(self):
        before = self.refs()
        with patch("lab.codex_turn") as turn:
            self.send("revise", step=2)
            self.send("revise", step=5)
            for action, data in [
                ("approve", {"revision": 1}),
                ("approve", {"revision": True}),
                ("approve", {"step": 10}),
                ("approve", {"cmd": "anything"}),
                ("approve", {"revision": 3.0}),
                ("commit", {}),
                ("reset", {}),
                ("discard", {}),
                ("revise", {"step": 2.0}),
                ("revise", {"step": "2"}),
                ("revise", {"step": None}),
                ("confirm", {}),
            ]:
                with self.subTest(action=action, data=data), self.assertRaises(LabError):
                    self.send(action, **data)
            turn.assert_not_called()
        self.assertEqual(before, self.refs())
        self.assertTrue(self.lab._source_unchanged())
        self.assertEqual(self.lab.phase, "AWAITING_APPROVAL")

    def test_head_drift_rejected_before_setup(self):
        self.lab.git(self.lab.source, "commit", "--allow-empty", "-m", "test: change fixture-astra")
        before = self.refs()
        with self.assertRaises(LabError):
            self.send("approve")
        self.assertIsNone(self.lab.worker)
        self.assertEqual(before, self.refs())

    def test_concurrent_double_click_dispatches_once(self):
        entered, release = threading.Event(), threading.Event()

        def blocked_cli(*args, **kwargs):
            entered.set()
            release.wait(5)
            raise LabError("模拟回执丢失。")

        def click(i):
            try:
                return self.send("approve")["phase"]
            except LabError:
                return "refused"

        with patch("lab.codex_turn", side_effect=blocked_cli) as turn:
            try:
                with ThreadPoolExecutor(max_workers=16) as pool:
                    results = list(pool.map(click, range(32)))
                self.assertEqual(results.count("EXECUTING"), 1)
                self.assertEqual(results.count("refused"), 31)
                self.assertTrue(entered.wait(3))
                self.assertEqual(self.lab.state()["phase"], "EXECUTING")
                for action in ("reset", "commit", "discard", "revise"):
                    with self.assertRaises(LabError):
                        self.send(action, **({"step": 2} if action == "revise" else {}))
            finally:
                release.set()
                self.lab.worker.join()
            self.assertEqual(self.lab.phase, "FAILED")
            with self.assertRaises(LabError):
                self.send("approve")
            turn.assert_called_once()
            self.assertTrue(self.lab.task.exists())
            self.assertEqual(self.send("discard")["phase"], "ROLLED_BACK")
            self.assertFalse(self.lab.task.exists())

    def test_unexpected_files_block_preview(self):
        def off_scope(task, spec, **kwargs):
            (task / "counter.py").write_text("STEP = 5\n")
            (task / "other.py").write_text("bad\n")

        with patch("lab.codex_turn", side_effect=off_scope):
            self.send("approve")
            self.lab.worker.join()
        self.assertEqual(self.lab.phase, "FAILED")
        self.assertEqual(self.lab.diff, "")
        with self.assertRaises(LabError):
            self.send("commit")
        self.assertTrue(self.lab._source_unchanged())

    @unittest.skipUnless(find_codex(), "Codex CLI unavailable")
    def test_recheck_before_commit(self):
        self.send("approve")
        self.lab.worker.join()
        self.assertEqual(self.lab.phase, "PREVIEW_ALIGN")
        (self.lab.task / "counter.py").write_text("STEP = 6\n")
        self.assertEqual(self.send("commit")["phase"], "FAILED")
        self.assertEqual(self.lab.git(self.lab.task, "rev-parse", "HEAD"), self.lab.base)
        self.assertTrue(self.lab._source_unchanged())

    @unittest.skipUnless(find_codex(), "Codex CLI unavailable")
    def test_approve_preview_then_discard_or_commit(self):
        for step in (2, 5, 10):
            before = self.refs()
            revision = self.send("revise", step=step)["revision"]
            self.assertEqual(self.send("approve")["phase"], "EXECUTING")
            self.lab.worker.join()
            self.assertEqual(self.lab.phase, "PREVIEW_ALIGN", self.lab.error)
            self.assertEqual(self.lab.state()["usage"], {"input_tokens": 20, "output_tokens": 10})
            self.assertIn(f"+STEP = {step}\n", self.lab.diff)
            self.assertEqual(self.lab.git(self.lab.task, "rev-parse", "HEAD"), self.lab.base)
            if step == 5:
                self.assertEqual(self.send("commit")["phase"], "COMMITTED")
                self.assertEqual(self.lab.git(self.lab.task, "rev-parse", "HEAD^"), self.lab.base)
                self.assertEqual(self.lab.git(self.lab.task, "status", "--porcelain"), "")
            else:
                self.assertEqual(self.send("discard")["phase"], "ROLLED_BACK")
                self.assertEqual(before, self.refs())
            self.assertTrue(self.lab._source_unchanged())
            self.send("reset")
            with self.assertRaises(LabError):
                self.send("approve", revision=revision)

    def test_stop_during_setup_prevents_dispatch(self):
        ready, release = threading.Event(), threading.Event()
        original = self.lab.git

        def prepare(cwd, *args):
            result = original(cwd, *args)
            if args[:2] == ("worktree", "add"):
                ready.set()
                release.wait(5)
            return result

        with patch.object(self.lab, "git", side_effect=prepare), patch("lab.codex_turn") as turn:
            self.send("approve")
            try:
                self.assertTrue(ready.wait(3))
                self.assertEqual(self.send("stop")["phase"], "STOPPING")
                for action in ("stop", "approve", "reset", "discard", "commit"):
                    with self.assertRaises(LabError):
                        self.send(action)
            finally:
                release.set()
                self.lab.worker.join()
            turn.assert_not_called()
        self.assertEqual(self.lab.phase, "CANCELLED")
        self.assertEqual(self.send("discard")["phase"], "ROLLED_BACK")

    def test_stop_wins_when_verification_is_running(self):
        ready, release = threading.Event(), threading.Event()

        def verify():
            ready.set()
            release.wait(5)
            return "result"

        with (
            patch("lab.codex_turn", return_value=None),
            patch.object(self.lab, "_verify", side_effect=verify),
        ):
            self.send("approve")
            try:
                self.assertTrue(ready.wait(3))
                self.send("stop")
            finally:
                release.set()
                self.lab.worker.join()
        self.assertEqual(self.lab.phase, "CANCELLED")
        self.assertFalse(self.lab.diff)
        with self.assertRaises(LabError):
            self.send("commit")

    def test_colliding_branch_never_removed(self):
        self.lab.git(self.lab.source, "branch", "feat/counter-duplicate-astra")
        before = self.refs()
        with patch("lab.secrets.token_hex", return_value="duplicate"):
            self.send("approve")
            self.lab.worker.join()
        self.assertEqual(self.lab.phase, "FAILED")
        self.send("discard")
        self.assertEqual(self.refs(), before)

    def test_no_preview_when_an_untracked_file_exists(self):
        def unexpected(task, spec, **kwargs):
            (task / "counter.py").write_text(COUNTER.replace("STEP = 1", "STEP = 5"))
            (task / "unexpected").touch()

        with patch("lab.codex_turn", side_effect=unexpected):
            self.send("approve")
            self.lab.worker.join()
        self.assertEqual(self.lab.phase, "FAILED")

    @unittest.skipUnless(find_codex(), "Codex CLI unavailable")
    def test_stop_real_cli_with_partial_diff(self):
        before = self.refs()
        with self.assertRaises(LabError):
            self.send("revise", step=2, slow="yes")
        self.send("revise", step=2, slow=True)
        self.send("approve")
        wait_until = time.monotonic() + 6
        while time.monotonic() < wait_until:
            state = self.lab.state()
            if any(e["type"] == "file_changed" for e in state["events"]):
                break
            time.sleep(0.02)
        else:
            self.fail("no tool completion")
        start = time.monotonic()
        self.assertEqual(self.send("stop")["phase"], "STOPPING")
        self.lab.worker.join(timeout=2)
        self.assertFalse(self.lab.worker.is_alive())
        self.assertLess(time.monotonic() - start, 2)
        view = self.lab.state()
        self.assertEqual(view["phase"], "CANCELLED")
        self.assertIn("+STEP = 2", view["diff"])
        self.assertIsNone(view["usage"])
        self.assertEqual(view["events"][-1]["type"], "cancelled")
        self.assertEqual([e["seq"] for e in view["events"]], list(range(1, len(view["events"]) + 1)))
        with self.assertRaises(LabError):
            self.send("commit")
        start = time.monotonic()
        self.send("discard")
        self.assertLess(time.monotonic() - start, 3)
        self.assertEqual(before, self.refs())

    def test_missing_cli_fails_closed(self):
        with patch("provider.find_codex", return_value=None):
            self.send("approve")
            self.lab.worker.join()
        self.assertEqual(self.lab.phase, "FAILED")
        self.assertIn("Codex CLI", self.lab.error)
        self.assertTrue(self.lab._source_unchanged())
        self.assertEqual(self.send("discard")["phase"], "ROLLED_BACK")

    def test_cannot_discard_if_cli_exit_is_uncertain(self):
        with patch("lab.codex_turn", side_effect=ExitUnconfirmed("模拟状态不明")):
            self.send("approve")
            self.lab.worker.join()
        try:
            self.assertEqual(self.lab.phase, "FAILED")
            with self.assertRaises(LabError):
                self.send("discard")
            self.assertTrue(self.lab.task.exists())
        finally:
            self.lab.exit_unconfirmed = False  # No process started in this test.

    def test_both_servers_start_without_reverse_dns(self):
        with patch("socket.getfqdn", side_effect=AssertionError("unexpected DNS lookup")):
            with LocalServer(self.lab) as server:
                self.assertEqual(("127.0.0.1", server.server_port), server.server_address)
                self.assertGreater(server.server_port, 0)
            with scripted_model({"step": 5}, "normal") as (url, *_):
                self.assertRegex(url, r"^http://127\.0\.0\.1:[1-9]\d*/")

    def test_loopback_boundaries(self):
        with LocalServer(self.lab) as server:
            thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
            thread.start()
            try:

                def request(url="/action", method="POST", body=None, **headers):
                    conn = http.client.HTTPConnection(server.host, timeout=3)
                    try:
                        conn.request(
                            method,
                            url,
                            body or json.dumps({"action": "revise", "revision": 1, "step": 2}),
                            {
                                "Origin": server.origin,
                                "X-Lab-Token": server.token,
                                "Content-Type": "application/json",
                                **headers,
                            },
                        )
                        return conn.getresponse().status
                    finally:
                        conn.close()

                self.assertEqual(request(Origin="https://example.invalid"), 403)
                self.assertEqual(request(**{"X-Lab-Token": ""}), 403)
                self.assertEqual(request("/state", "GET", Host="example.invalid"), 403)
                self.assertEqual(request("/lab.py", "GET"), 404)
                self.assertEqual(request(**{"Content-Type": "text/plain"}), 403)
                self.assertEqual(request(body='{"action":"stop","action":"approve","revision":1}'), 400)
                self.assertEqual(request(body=" " * 513), 400)
                self.assertEqual(self.lab.revision, 1)
                self.assertEqual(request(), 200)
                self.assertEqual(request(), 409)
                self.assertEqual(self.lab.step, 2)
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
