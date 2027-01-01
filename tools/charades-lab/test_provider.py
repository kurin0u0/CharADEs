"""Run with python3 -B -m unittest -v test_provider. No real model or project."""

import json
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import provider


def stream(*events):
    return "".join(json.dumps(event) + "\n" for event in events)


START = {"type": "turn.started"}
END = {"type": "turn.completed"}


def command(exit_code=0, status="completed"):
    return {
        "type": "item.completed",
        "item": {
            "type": "command_execution",
            "exit_code": exit_code,
            "status": status,
        },
    }


class ReceiptTests(unittest.TestCase):
    def test_usage_must_be_safe_for_the_browser(self):
        limit = 2**53 - 1
        for value in (0, limit, limit + 1, -1, True, 1.5, None):
            with self.subTest(value=value):
                counts = {"input_tokens": value, "output_tokens": 0}
                expected = counts if type(value) is int and 0 <= value <= limit else None
                self.assertEqual(provider.verify_turn(
                    0, stream(START, command(), dict(END, usage=counts))
                ), expected)

    def test_duplicate_keys_are_not_receipts(self):
        raw = stream(START, command()) + (
            '{"type":"turn.completed","usage":{"input_tokens":2,'
            '"input_tokens":3,"output_tokens":1}}\n'
        )
        with self.assertRaises(provider.LabError):
            provider.verify_turn(0, raw)

    def test_valid_turn_with_warning(self):
        warning = {"type": "item.completed", "item": {"type": "error", "severity": "warning"}}
        provider.verify_turn(0, stream(START, warning, command(), END))

    def test_malformed_or_incomplete_jsonl(self):
        cases = {
            "empty": "",
            "truncated": stream(START, command()) + '{"type":',
            "non-object": stream(START, None, END),
            "missing item": stream(START, {"type": "item.completed"}, command(), END),
            "missing completion": stream(START, command()),
            "no command": stream(START, END),
            "duplicate turn": stream(START, command(), END, START, command(), END),
            "command outside turn": stream(command(), START, END),
            "trailing output": stream(START, command(), END, {"type": "item.started"}),
        }
        for name, raw in cases.items():
            with self.subTest(name=name), self.assertRaises(provider.LabError):
                provider.verify_turn(0, raw)

    def test_cli_failure_overrides_valid_jsonl(self):
        with self.assertRaises(provider.LabError):
            provider.verify_turn(1, stream(START, command(), END))

    def test_later_success_does_not_mask_failure(self):
        cases = [
            {"type": "turn.failed"},
            {"type": "error"},
            {"type": "item.completed", "item": {"type": "error"}},
            command(9),
            command(0, "failed"),
            command(False),
            command(0.0),
            command(None),
        ]
        for failure in cases:
            with self.subTest(failure=failure), self.assertRaises(provider.LabError):
                provider.verify_turn(0, stream(START, failure, command(), END))


class ProcessTests(unittest.TestCase):
    def test_stop_during_failed_spawn_is_not_a_cli_exit(self):
        e = provider.Execution(clock=iter((10, 20, 30, 40)).__next__)

        def fail(*args, **kwargs):
            e.set()
            raise FileNotFoundError

        with patch("provider.subprocess.Popen", side_effect=fail), self.assertRaises(FileNotFoundError):
            provider.run_cli(["fixture"], None, {}, "", e, threading.Event(), None)
        self.assertIsNone(e.seal())
        report = e.report()
        self.assertIsNone(report["cli_ms"])
        self.assertIsNone(report["total_ms"])
        self.assertIsNone(report["on_time"])
        self.assertFalse(report["uncertain"])
        cli = report["resources"]["cli"]
        self.assertIsNone(cli["started_ns"])
        self.assertEqual((cli["admitted_ns"], report["t0_ns"], cli["exited_ns"]), (10, 20, 30))
        self.assertTrue(cli["confirmed"])

    def test_cli_home_preserved_only_if_exit_unconfirmed(self):
        with tempfile.TemporaryDirectory() as root:
            saved = Path(root) / "active"
            saved.mkdir()
            with (
                patch("provider.tempfile.mkdtemp", return_value=str(saved)),
                self.assertRaises(provider.ExitUnconfirmed),
                provider.cli_home(),
            ):
                raise provider.ExitUnconfirmed()
            self.assertTrue(saved.is_dir())
        with provider.cli_home() as normal:
            self.assertTrue(normal.is_dir())
        self.assertFalse(normal.exists())

    def test_failed_signals_do_not_block_in_popen_exit(self):
        cancel = threading.Event()
        spawn = subprocess.Popen
        children = []

        def start(*args, **kwargs):
            children.append(spawn(*args, **kwargs))
            cancel.set()
            return children[-1]

        try:
            with (
                patch("provider.subprocess.Popen", side_effect=start),
                patch("provider.os.killpg"),
                self.assertRaises(provider.ExitUnconfirmed),
            ):
                before = time.monotonic()
                provider.run_cli(
                    [sys.executable, "-I", "-c", "import time; time.sleep(3)"],
                    None,
                    {},
                    "",
                    cancel,
                    threading.Event(),
                    None,
                )
            self.assertLess(time.monotonic() - before, 2)
            self.assertTrue(
                all(pipe.closed for pipe in (children[0].stdin, children[0].stdout, children[0].stderr))
            )
        finally:
            for child in children:
                child.kill()
                child.wait(timeout=2)

    def test_group_outlives_leader_and_needs_time_after_kill(self):
        proc = Mock(pid=1234, returncode=0)
        proc.poll.return_value = 0
        sent = []

        def killpg(pid, sig):
            self.assertEqual(pid, proc.pid)
            sent.append(sig)
            # The group remains observable for one poll after escalation.
            if signal.SIGKILL in sent and sent[-2:] == [0, 0]:
                raise ProcessLookupError

        with patch("provider.os.killpg", side_effect=killpg):
            provider.stop_process(proc)
        self.assertEqual([s for s in sent if s], [signal.SIGTERM, signal.SIGKILL])

    def test_permission_denied_means_exit_unconfirmed(self):
        with (
            patch("provider.os.killpg", side_effect=PermissionError),
            self.assertRaises(provider.ExitUnconfirmed),
        ):
            provider.stop_process(Mock(pid=1234))

    def test_exit_proof_failure_stops_later_signals_before_seal(self):
        from execution import Execution
        for polls, outcome in (
            ([None, None], [PermissionError]),  # TERM refused, leader still alive
            ([0], [PermissionError]),           # cannot check group
            ([None, 0], [None, PermissionError]),  # lost visibility after TERM
        ):
            with self.subTest(polls=polls):
                turn = Execution()
                turn.begin("cli")
                proc = Mock(pid=1234)
                proc.poll.side_effect = polls
                with patch("provider.os.killpg", side_effect=outcome), self.assertRaises(provider.ExitUnconfirmed):
                    provider.stop_process(proc, execution=turn)
                turn.finish("cli")
                self.assertTrue(turn.uncertain)
                self.assertIsNone(turn.resources["cli"]["exited_ns"])
                with patch("provider.os.killpg") as send, self.assertRaises(provider.ExitUnconfirmed):
                    provider.stop_process(proc, execution=turn)
                send.assert_not_called()

    def test_naturally_exited_leader_is_reaped_before_signalling(self):
        proc = Mock(pid=1234)
        proc.poll.return_value = 0
        with patch("provider.os.killpg", side_effect=ProcessLookupError) as send:
            provider.stop_process(proc)
        send.assert_called_once_with(proc.pid, 0)

    def test_permission_race_requires_reaped_leader_and_absent_group(self):
        for alive in (False, True):
            with self.subTest(alive=alive):
                proc = Mock(pid=1234)
                proc.poll.side_effect = [None, 0]
                results = [PermissionError, None if alive else ProcessLookupError]
                with patch("provider.os.killpg", side_effect=results) as send:
                    if alive:
                        with self.assertRaises(provider.ExitUnconfirmed):
                            provider.stop_process(proc)
                    else:
                        provider.stop_process(proc)
                    self.assertEqual([c.args[1] for c in send.call_args_list], [signal.SIGTERM, 0])


@unittest.skipUnless(provider.find_codex(), "Codex CLI unavailable")
class LoopbackTests(unittest.TestCase):
    """Exercise the installed CLI, observing the arguments to the real parser."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="m1-provider-", dir="/tmp")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.repo = self.root / "task"
        self.repo.mkdir()
        self.file = self.repo / "counter.py"
        self.git("init", "--template=", "-b", "main")
        self.file.write_bytes(b"STEP = 1\n")
        self.git("add", "--", "counter.py")
        self.git("commit", "-m", "test: seed synthetic counter-astra")
        self.base = self.git("rev-parse", "HEAD")

    def git(self, *args):
        cmd = [
            "git",
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "-c",
            "core.hooksPath=/dev/null",
            *args,
        ]
        return subprocess.run(
            cmd,
            cwd=self.repo,
            env=provider.environment(self.root),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout

    def test_normal(self):
        provider.codex_turn(self.repo, {"step": 5}, "normal")
        self.assertEqual(self.file.read_bytes(), b"STEP = 5\n")
        self.assertEqual(self.git("status", "--porcelain"), " M counter.py\n")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)

    def rejected(self, scenario):
        with (
            patch.object(provider, "verify_turn", wraps=provider.verify_turn) as verify,
            self.assertRaises(provider.LabError),
        ):
            provider.codex_turn(self.repo, {"step": 5}, scenario)
        verify.assert_called_once()
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        code, output = verify.call_args.args
        return code, [json.loads(line) for line in output.splitlines()]

    def test_no_diff(self):
        code, events = self.rejected("no_diff")
        self.assertEqual(code, 0)
        self.assertEqual(events[-1]["type"], "turn.completed")
        self.assertFalse(any(e.get("item", {}).get("type") == "command_execution" for e in events))

    def test_failed_command_even_when_cli_reports_success(self):
        code, events = self.rejected("failed_command")
        self.assertEqual(code, 0)
        self.assertEqual(events[-1]["type"], "turn.completed")
        exits = [
            e["item"]["exit_code"]
            for e in events
            if e["type"] == "item.completed" and e["item"]["type"] == "command_execution"
        ]
        self.assertEqual(exits, [9])

    def test_provider_error(self):
        code, events = self.rejected("error")
        self.assertNotEqual(code, 0)
        self.assertTrue(any(e["type"] in {"error", "turn.failed"} for e in events))


if __name__ == "__main__":
    unittest.main()
