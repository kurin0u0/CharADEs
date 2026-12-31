"""E4 component checks, never start Codex or a server."""

import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import codex_tool_check as tool
from execution import Execution
from provider import LabError


class FixtureTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.job = tool.Probe("tool", self.home, Execution(local=True))

    def test_dedicated_custom_provider_only(self):
        with patch("codex_tool_check.command", return_value=["isolated"]) as spawn:
            self.assertEqual(self.job.args(43210), ["isolated"])
        role, home, port, _, cli, *args = spawn.call_args.args
        self.assertEqual((role, home, port, cli), ("cli", self.home, 43210, tool.CODEX))
        self.assertEqual(args[args.index("--sandbox") + 1], "read-only")
        for option in ("--json", "--ephemeral", "--no-read-memories", "--no-subagents"):
            self.assertIn(option, args)
        config = (self.home / "config.toml").read_text()
        self.assertIn("http://127.0.0.1:43210/", config)
        self.assertNotIn("--ignore-user-config", args)
        self.assertNotIn("api.openai.com", config)
        for field in ("request_max_retries = 0", "stream_max_retries = 0",
                      "requires_openai_auth = false", 'wire_api = "responses"'):
            self.assertIn(field, config)

    def test_stop_and_mismatched_request_reject_without_dispatch(self):
        job = self.job
        job.args(49152)
        fields = {"Content-Length": "99", "Host": "127.0.0.1:49152"}
        for changes in ({"Authorization": "denied"}, {"Host": "localhost"},
                        {"Cookie": "bad"}, {"Transfer-Encoding": "chunked"}):
            self.assertFalse(job.allowed(job.endpoint, fields | changes))
        self.assertFalse(job.allowed("/v1/responses", fields))
        self.assertTrue(job.allowed(job.endpoint, fields))
        job.execution.set()
        self.assertFalse(job.allowed(job.endpoint, fields))
        self.assertIsNone(job.execution.request())

    def test_first_and_second_barriers_distinct_from_tool(self):
        for mode in ("first", "second", "tool"):
            probe = tool.Probe(mode, self.home, Execution(local=True))
            self.assertEqual(probe.hold(1), mode == "first")
            self.assertEqual(probe.hold(2), mode == "second")
            self.assertFalse(probe.started())

    def test_second_request_does_not_imply_any_tool_started(self):
        probe = tool.Probe("second", self.home, Execution(local=True))
        self.assertNotIn(b"exec_command", probe.response())
        self.assertIn(b"unavailable_fixture", probe.response())
        self.assertFalse(probe.started())
        self.assertNotIn(b"unavailable_fixture", self.job.response())
        self.assertFalse(probe.followup([]))
        self.assertFalse(probe.followup([{"type": "function_call_output", "call_id": "other"}]))
        self.assertTrue(probe.followup([{"type": "function_call_output", "call_id": "call_trial"}]))

    def test_independent_read_locks_require_both_processes_and_release(self):
        job = self.job
        with subprocess.Popen(job.tool_args(), cwd=self.home, env={},
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as p:
            try:
                end = time.monotonic() + 4
                while not job.started() and p.poll() is None and time.monotonic() < end:
                    time.sleep(0.01)
                self.assertTrue(job.started())
                self.assertEqual(job.pids["tool"], p.pid)
                self.assertNotEqual(job.pids["descendant"], p.pid)
            finally:
                job.release()
                p.wait(timeout=5)
        self.assertTrue(job.reap_tools())
        for pid in job.pids.values():
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)

    def test_failed_isolation_does_not_start_cli_or_listener(self):
        with (patch.object(tool, "preflight", side_effect=LabError("private")),
              patch.object(tool, "LoopbackServer") as listener, patch.object(tool, "run_cli") as run,
              self.assertRaises(LabError)):
            tool.sample("first")
        listener.assert_not_called()
        run.assert_not_called()

    def test_timeout_seals_before_harness_release_and_keeps_directory(self):
        seals = []

        def observe(probe, future):
            probe.pids["tool"] = 99
            probe.execution.begin("tool")
            return True

        def release(probe):
            seals.append(probe.execution.sealed)

        with patch.object(tool, "preflight"), patch.object(tool, "LoopbackServer"), \
                patch.object(tool.tempfile, "mkdtemp", return_value=str(self.home)), \
                patch.object(tool, "run_cli", side_effect=tool.Cancelled()), \
                patch.object(tool.Probe, "observe", observe), patch.object(tool.Probe, "release", release), \
                patch.object(tool, "time") as clock, patch.object(tool.os, "kill", side_effect=ProcessLookupError):
            # First deadline expires before a proof. The harness then sees the exit.
            clock.monotonic.side_effect = [0, 3, 4, 4]
            result = tool.sample("tool")
        self.assertEqual(seals, [True])
        self.assertTrue(result["failed"])
        self.assertTrue(result["report"]["uncertain"])
        self.assertIsNone(result["report"]["resources"]["tool"]["exited_ns"])
        self.assertTrue((self.home / "tool").exists())

    def test_permission_loss_cannot_confirm_exit(self):
        job = self.job
        job.pids["tool"] = 99
        job.execution.begin("tool")
        with patch.object(tool.os, "kill", side_effect=PermissionError):
            self.assertFalse(job.reap_tools())
        self.assertTrue(job.execution.uncertain)
        self.assertFalse(job.execution.resources["tool"]["timed_out"])
        self.assertIsNone(job.execution.resources["tool"]["exited_ns"])
