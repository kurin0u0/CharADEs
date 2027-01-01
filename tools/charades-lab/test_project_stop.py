"""E1/E2/E3/E5/E6/E8. Disposable projects, synthetic replies and isolated Python children."""

import json
import os
import select
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import provider
import test_project
import test_project_iterations
import test_project_stack
import test_vite_process
from execution import Execution
from project import ProjectLab
from project_git import Project, Task, git
from project_vite import Vite, configure
from provider import Cancelled, ExitUnconfirmed, LabError
from spoken import json_receipt

TOKENS = {"input_tokens": 19, "output_tokens": 7}


def stream(item):
    return "".join(json.dumps(e) + "\n" for e in (
        {"type": "turn.started"},
        {"type": "item.completed", "item": item},
        {"type": "turn.completed", "usage": TOKENS},
    ))


# A pipe independent of stdout confirms both signal readiness and the flush.
CHILD = """
import os, signal, sys
mode, fd, events = sys.argv[1:]
signal.alarm(8)
if mode == 'kill':
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
if mode != 'empty':
    print(events, end='', flush=True)
os.write(int(fd), b'R')
os.close(int(fd))
if mode != 'complete':
    signal.pause()
"""


class ProcessTests(unittest.TestCase):
    def test_e3_receipt_timing(self):
        for mode in ("empty", "flushed", "kill", "complete"):
            with self.subTest(mode=mode):
                self.exercise(mode)

    def exercise(self, mode):
        """Repeat the three historical StateTests probes plus normal completion."""
        f = test_project.StateTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        f.card()
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        rd, wr = os.pipe()
        self.addCleanup(os.close, rd)
        self.addCleanup(os.close, wr)
        command = {"type": "command_execution", "status": "completed", "exit_code": 0}
        args = [sys.executable, "-I", "-B", "-c", CHILD, mode, str(wr), stream(command)]
        children, signals = [], []
        spawn, killpg = subprocess.Popen, os.killpg

        def start(argv, *pos, **kw):
            if argv != args:
                return spawn(argv, *pos, **kw)
            child = spawn(argv, *pos, **kw, pass_fds=(wr,))
            children.append(child)
            return child

        def send(group, sig):
            if sig:
                signals.append(sig)
            return killpg(group, sig)

        def edit(spec, source, cancel):
            usage = provider.run_cli(args, root, {}, "", cancel, threading.Event(), None, timeout=6)
            return "t = 1", usage

        f.edit.side_effect = edit
        cancelled = mode != "complete"
        with patch("provider.subprocess.Popen", start), patch("provider.os.killpg", send):
            running = f.act("approve")
            try:
                self.assertTrue(select.select([rd], [], [], 4)[0])
                self.assertEqual(os.read(rd, 1), b"R")
                child, = children
                if cancelled:
                    self.assertEqual(os.getpgid(child.pid), child.pid)
                    before = time.monotonic_ns()
                    self.assertEqual(f.act("stop")["phase"], "STOPPING")
                state = f.wait("CANCELLED" if cancelled else "PREVIEW_ALIGN")
                observed = time.monotonic_ns()
            finally:
                for child in children:
                    if child.poll() is None:
                        child.kill()
                        child.wait(timeout=2)
        with self.assertRaises(ProcessLookupError):
            killpg(child.pid, 0)
        tokens = state["usage"][-1]["tokens"]
        if __name__ == "__main__":
            print(mode, "stop_to_state_ms", (observed-before)/1e6 if cancelled else None,
                  "signals", [int(s) for s in signals], "tokens", tokens, "actions", state["actions"])
        self.assertEqual(len(state["usage"]), 2)
        self.assertEqual(tokens, None if cancelled else TOKENS)
        with self.assertRaises(LabError):
            f.act("stop", revision=running["revision"])
        f.task.commit.assert_not_called()
        if cancelled:
            f.task.apply.assert_not_called()
            self.assertEqual(state["actions"], ["discard"])
            self.assertEqual(signals, [signal.SIGTERM, signal.SIGKILL] if mode == "kill" else [signal.SIGTERM])
        else:
            f.task.apply.assert_called_once()
            self.assertEqual(signals, [])
        self.assertTrue(hasattr(f.lab.cancel, "report"), "missing per-execution exit and usage evidence")
        report = f.lab.cancel.report()
        self.assertEqual(report["cli_tokens"], None if mode == "empty" else TOKENS)
        self.assertEqual(report["tokens"], tokens)
        cli = report["resources"]["cli"]
        self.assertTrue(cli["confirmed"])
        self.assertEqual(cli["forced"], mode == "kill")
        if cancelled:
            self.assertLessEqual(before, report["t0_ns"])
            self.assertLessEqual(report["t0_ns"], cli["exited_ns"])
            self.assertLessEqual(cli["exited_ns"], report["sealed_ns"])
            self.assertLessEqual(report["sealed_ns"], observed)
            if mode == "kill":
                self.assertFalse(report["on_time"])


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.f = f = test_project.StateTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.card = f.card()

    def test_e2_one_approval_one_stop_no_late_dispatch(self):
        f = self.f
        entered, release = threading.Event(), threading.Event()

        def before_binding(selection):
            entered.set()
            if not release.wait(5):
                raise TimeoutError
            return f.task

        def race(action, revision):
            gate = threading.Barrier(2, timeout=3)

            def send(_):
                gate.wait()
                try:
                    return f.act(action, revision=revision)
                except LabError:
                    return None

            with ThreadPoolExecutor(2) as pool:
                accepted, = filter(None, pool.map(send, range(2)))
            return accepted

        f.project.task.side_effect = before_binding
        try:
            running = race("approve", self.card["revision"])
            self.assertTrue(entered.wait(3))
            self.assertEqual(race("stop", running["revision"])["phase"], "STOPPING")
        finally:
            release.set()
        done = f.wait("CANCELLED")
        self.assertEqual(done["revision"], running["revision"] + 2)
        self.assertEqual(done["actions"], ["reset"])
        self.assertEqual(len(done["usage"]), 2)
        f.project.task.assert_called_once()
        f.task.start.assert_not_called()
        f.edit.assert_not_called()
        with self.assertRaises(LabError):
            f.act("approve", revision=self.card["revision"])

    def test_e2_ambiguous_thread_start_cannot_dispatch_or_reopen(self):
        f = self.f
        start = threading.Thread.start
        launched = []

        def fail_after_start(thread):
            launched.append(thread)
            start(thread)
            raise RuntimeError("start result lost")

        with patch.object(threading.Thread, "start", fail_after_start):
            f.act("approve")
        launched[0].join(5)
        self.assertFalse(launched[0].is_alive())
        f.edit.assert_not_called()
        f.project.task.assert_not_called()
        self.assertEqual(f.lab.state()["actions"], [])
        self.assertEqual(f.lab.revision, self.card["revision"] + 1)
        self.assertEqual(f.lab.phase, "FAILED")

    def test_e2_start_failure_has_no_inference(self):
        f = self.f
        with patch.object(threading.Thread, "start", side_effect=RuntimeError):
            failed = f.act("approve")
        self.assertEqual(failed["phase"], "FAILED")
        self.assertEqual(failed["revision"], self.card["revision"] + 1)
        self.assertEqual(failed["actions"], ["reset"])
        self.assertEqual(failed["usage"], self.card["usage"])
        f.edit.assert_not_called()
        f.project.task.assert_not_called()

    def test_e2_cancel_during_task_creation(self):
        f = self.f
        entered, release = threading.Event(), threading.Event()

        def create():
            entered.set()
            if not release.wait(5):
                raise TimeoutError
            return "t = 0"

        f.task.start.side_effect = create
        running = f.act("approve")
        try:
            self.assertTrue(entered.wait(3))
            f.act("stop", revision=running["revision"])
        finally:
            release.set()
        self.assertEqual(f.wait("CANCELLED")["actions"], ["discard"])
        f.task.current.assert_called()
        f.edit.assert_not_called()

    def test_e5_delivery_failure_gap_rejects_stop(self):
        f = self.f
        lock = f.lab.lock
        gap, release = threading.Event(), threading.Event()

        class FailureLock:
            def __enter__(self):
                return lock.__enter__()

            def __exit__(self, kind, error, tb):
                lock.__exit__(kind, error, tb)
                if kind and threading.current_thread() is f.lab.worker and f.task.apply.called:
                    gap.set()
                    release.wait(5)

        f.task.apply.side_effect = LabError("write failed")
        with patch.object(f.lab, "lock", FailureLock()):
            running = f.act("approve")
            try:
                self.assertTrue(gap.wait(4))
                with self.assertRaises(LabError):
                    f.act("stop", revision=running["revision"])
                self.assertEqual(f.lab.state()["actions"], [])
            finally:
                release.set()
                f.lab.worker.join(5)
        failed = f.wait("FAILED")
        self.assertEqual(failed["revision"], running["revision"] + 1)
        self.assertEqual(failed["usage"][-1]["tokens"], test_project.USAGE)
        f.task.commit.assert_not_called()

    def test_e5_stop_between_edit_and_apply_retains_usage(self):
        f = self.f
        entered, release = threading.Event(), threading.Event()

        def prepare(*args):
            entered.set()
            release.wait(5)
            return "preview"

        with patch.object(f.lab, "_prepare", prepare):
            running = f.act("approve")
            try:
                self.assertTrue(entered.wait(4))
                f.act("stop")
            finally:
                release.set()
            done = f.wait("CANCELLED")
        self.assertEqual(done["revision"], running["revision"] + 2)
        self.assertEqual(done["usage"][-1]["tokens"], test_project.USAGE)
        f.task.apply.assert_not_called()
        f.task.commit.assert_not_called()


class ServingTests(unittest.TestCase):
    """Only an unpublished first preview belongs to this execution."""

    def setUp(self):
        repo = test_vite_process.ViteProcessTests()
        self.addCleanup(repo.doCleanups)
        repo.setUp()
        runner = repo.home / "vite" / "runner.mjs"
        runner.parent.mkdir()
        runner.write_text(test_vite_process.RUNNER)
        self.enterContext(patch("project_vite.RUNNER", runner))
        self.enterContext(patch("project_vite.check_runtime", return_value=sys.executable))
        project = Project(repo.repo, repo.home / "tasks", dynamic=True)
        configure(project, "ui")
        self.f = f = test_project_iterations.IterationTests()
        f.lab = ProjectLab(project)
        self.addCleanup(f.lab.close)
        f.lab.origin = test_vite_process.ORIGIN
        f.act("select", file=test_vite_process.APP)
        f.query = self.enterContext(patch("project_model.query"))
        f.draft()
        f.query.return_value = {"edits": [{"old": "old", "new": "edited"}]}, TOKENS

    def stop(self, before):
        f = self.f
        entered, release = threading.Event(), threading.Event()
        launch, spawn = Vite._start, subprocess.Popen
        children = []

        def pause(*args):
            if not before:
                launch(*args)
            entered.set()
            if not release.wait(5):
                raise TimeoutError
            if before:
                launch(*args)

        def observe(argv, *args, **kwargs):
            child = spawn(argv, *args, **kwargs)
            if argv[-1] == "serve":
                children.append(child)
            return child

        with patch.object(Vite, "_start", pause), patch("project_vite.subprocess.Popen", observe):
            f.act("approve")
            try:
                self.assertTrue(entered.wait(8))
                f.act("stop")
            finally:
                release.set()
            state = f.wait("CANCELLED")
        self.assertEqual(state["actions"], ["discard"])
        self.assertEqual(state["usage"][-1]["tokens"], TOKENS)
        self.assertFalse(state["diff"] or state["dev_url"])
        self.assertEqual(len(children), 0 if before else 1)
        if not before:
            with self.assertRaises(ProcessLookupError):
                os.killpg(children[0].pid, 0)
            report = f.lab.cancel.report()
            self.assertIn("vite_serve", report["resources"])
            serve = report["resources"]["vite_serve"]
            self.assertTrue(serve["confirmed"])
            self.assertLessEqual(report["t0_ns"], serve["term_ns"])
            self.assertLessEqual(serve["term_ns"], serve["exited_ns"])
            self.assertLessEqual(serve["exited_ns"], report["sealed_ns"])
            self.assertGreaterEqual(report["total_ms"], (serve["exited_ns"]-report["t0_ns"])/1e6)

    def test_e2_stop_before_server_admission(self):
        self.stop(True)

    def test_e2_lost_server_handle_preserves_cache_and_task(self):
        f, spawn = self.f, subprocess.Popen
        launched = []

        def lose_handle(argv, *args, **kwargs):
            child = spawn(argv, *args, **kwargs)
            if argv[-1] != "serve":
                return child
            # The fixture alone still owns this child. Reap it after taking evidence.
            self.enterContext(child)
            self.addCleanup(child.kill)
            launched.append((child, Path(kwargs["env"]["HOME"])))
            raise RuntimeError("serve launch result lost")

        with (
            patch("project_vite.subprocess.Popen", lose_handle),
            patch.object(Execution, "finish", autospec=True, side_effect=Execution.finish) as finish,
        ):
            f.act("approve")
            failed = f.wait("FAILED")
        (child, home), = launched
        self.assertIsNone(child.poll())
        self.assertEqual(failed["actions"], [])
        self.assertFalse(failed["diff"] or failed["dev_url"])
        self.assertIsNone(failed["usage"][-1]["tokens"])
        report = f.lab.cancel.report()
        self.assertTrue(report["uncertain"])
        self.assertFalse(report["resources"]["vite_serve"]["confirmed"])
        self.assertIsNone(report["resources"]["vite_serve"]["exited_ns"])
        self.assertEqual(
            [kwargs for (_, name), kwargs in finish.call_args_list if name == "vite_serve"],
            [{"confirmed": False}],
        )
        f.reject("discard")
        f.lab.close()
        self.assertTrue(home.is_dir())
        self.assertTrue(f.lab.task.path.is_dir())

    def test_e2_server_not_started_permits_confirmed_discard(self):
        f, spawn = self.f, subprocess.Popen
        homes = []

        def refuse(argv, *args, **kwargs):
            if argv[-1] == "serve":
                homes.append(Path(kwargs["env"]["HOME"]))
                raise OSError("launch refused")
            return spawn(argv, *args, **kwargs)

        with patch("project_vite.subprocess.Popen", refuse):
            f.act("approve")
            failed = f.wait("FAILED")
        home, = homes
        self.assertFalse(home.exists())
        self.assertEqual(failed["actions"], ["discard"])
        self.assertEqual(failed["usage"][-1]["tokens"], TOKENS)
        serve = f.lab.cancel.report()["resources"]["vite_serve"]
        self.assertTrue(serve["confirmed"])
        self.assertIsNone(serve["started_ns"])
        self.assertEqual(f.act("discard")["phase"], "ROLLED_BACK")

    def test_e5_stop_with_unpublished_server(self):
        self.stop(False)

    def test_e1_published_server_is_transferred_not_exited(self):
        self.f.act("approve")
        self.assertEqual(self.f.wait("PREVIEW_ALIGN")["dev_url"], test_vite_process.ADDRESS)
        self.assertTrue(self.f.lab.runtime.running)
        report = self.f.lab.cancel.report()
        self.assertFalse(report["uncertain"])
        self.assertNotIn("vite_serve", report["resources"])


class FrozenServingTests(unittest.TestCase):
    """The project and lab teardown must not retry an uncertain first retirement."""

    def test_e6_permission_loss(self):
        self.retire(timed_out=False)

    def test_e6_timeout(self):
        self.retire(timed_out=True)

    def retire(self, *, timed_out):
        stack = test_project_stack.StackTests()
        self.addCleanup(stack.doCleanups)
        stack.setUp()
        runner = stack.repo.parent / "server.py"
        runner.write_text("import sys; sys.stdin.readline()")
        f = test_project_iterations.IterationTests()
        f.lab = ProjectLab(stack.project())
        self.addCleanup(f.lab.close)
        f.lab.origin = test_vite_process.ORIGIN
        f.act("select", file=stack.src)
        f.query = self.enterContext(patch("project_model.query"))
        f.draft()
        f.query.return_value = {"edits": [{"old": "1", "new": "2"}]}, TOKENS
        entered = threading.Event()
        attempts = []

        def pause(proc, payload, timeout, cancel):
            self.enterContext(proc)
            self.addCleanup(proc.kill)
            entered.set()
            if not cancel.wait(8):
                raise TimeoutError
            raise Cancelled()

        def refuse(proc, *, execution, name):
            attempts.append(proc)
            if timed_out:
                execution.finish(name, confirmed=False, timed_out=True)
                raise ExitUnconfirmed("timeout")
            raise ExitUnconfirmed("permission lost") from PermissionError()

        with (
            patch("project_vite.RUNNER", runner),
            patch("project_vite.check_runtime", return_value=sys.executable),
            patch("project_vite.run_cli", return_value={}),
            patch("project_vite._exchange", pause),
            patch("project_vite.stop_process", refuse),
        ):
            f.act("approve")
            self.assertTrue(entered.wait(8))
            runtime = f.lab.runtime
            child, home = runtime.proc, runtime.home
            link = f.lab.task.path.parent / "node_modules"
            self.assertTrue(link.is_symlink())
            f.act("stop")
            self.assertEqual(f.wait("FAILED")["actions"], [])
            self.assertEqual(attempts, [child])
            self.assertTrue(runtime.exit_unconfirmed)
            report = f.lab.cancel.report()
            serve = report["resources"]["vite_serve"]
            self.assertFalse(serve["confirmed"])
            self.assertIsNone(serve["exited_ns"])
            self.assertEqual(serve["timed_out"], timed_out)
            with self.assertRaises(ExitUnconfirmed):
                runtime.close()
            f.lab.close()
            self.assertEqual(attempts, [child])
            self.assertIs(f.lab.runtime, runtime)
            self.assertIs(runtime.proc, child)
            self.assertTrue(home.is_dir())
            self.assertEqual(link.readlink(), stack.deps)
            self.assertEqual(f.lab.cancel.report(), report)


class WorktreeTests(unittest.TestCase):
    def setUp(self):
        self.f = f = test_project_iterations.IterationTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        f.new_session()

    def _approved_receipt(self, raw):
        f = self.f

        def scripted(prompt, schema, cancel):
            return provider.run_cli(
                [sys.executable, "-I", "-B", "-c", "import sys; print(sys.argv[1], end='')", raw],
                f.repo.parent, {}, prompt, cancel, threading.Event(), None, validate=json_receipt,
            )

        f.draft()
        f.query.side_effect = scripted
        with patch.object(Task, "apply", autospec=True, side_effect=Task.apply) as apply:
            f.act("approve")
            f.lab.worker.join(10)
            self.assertFalse(f.lab.worker.is_alive())
        return f.lab.state(), apply.call_count

    def _edit_receipt(self):
        edit = test_project_iterations.change("theme.css", "red", "blue")
        return stream({"type": "agent_message", "text": json.dumps({"changes": [edit]})})

    def _reject_broken_turn(self, raw):
        state, calls = self._approved_receipt(raw)
        self.assertEqual((state["phase"], calls, state["usage"][-1]["tokens"],
                          self.f.lab.cancel.report()["reason"]), ("FAILED", 0, None, "invalid_turn"))
        self.assertFalse(state["diff"] or state["commit"])
        self.assertEqual((self.f.lab.task.path / "theme.css").read_bytes(),
                         (self.f.repo / "theme.css").read_bytes())

    def test_e7_non_json_cli_terminal_cannot_reach_apply(self):
        self._reject_broken_turn(self._edit_receipt().replace('"input_tokens": 19', '"input_tokens": NaN'))

    def test_e7_infinite_cached_tokens_cannot_reach_apply(self):
        self._reject_broken_turn(self._edit_receipt().replace(
            '"input_tokens": 19', '"input_tokens": 19, "cached_input_tokens": Infinity'))

    def test_e7_unfinished_command_cannot_complete_the_turn(self):
        pending = {"type": "item.started", "item": {
            "id": "tool", "type": "command_execution", "status": "in_progress"}}
        lines = self._edit_receipt().splitlines()
        lines.insert(-1, json.dumps(pending))
        self._reject_broken_turn("\n".join(lines) + "\n")

    def test_e7_valid_cli_terminal_reaches_apply_once(self):
        state, calls = self._approved_receipt(self._edit_receipt())
        self.assertEqual((state["phase"], calls, state["usage"][-1]["tokens"]),
                         ("PREVIEW_ALIGN", 1, TOKENS))

    def test_e1_complete_cli_usage_survives_rejected_edits(self):
        failed, calls = self._approved_receipt(stream({"type": "agent_message", "text": '{"changes":[]}'}))
        self.assertEqual((failed["phase"], calls), ("FAILED", 0))
        self.assertEqual(failed["actions"], ["discard"])
        self.assertFalse(failed["diff"] or failed["commit"])
        self.assertEqual(failed["usage"][-1]["tokens"], TOKENS)

    def test_e1_direct_delivery_once_rejects_old_stop(self):
        f = self.f
        f.draft()
        f.query.return_value = {"changes": [test_project_iterations.change("theme.css", "red", "blue")]}, TOKENS
        with patch.object(Task, "apply", autospec=True, side_effect=Task.apply) as apply:
            running = f.act("approve")
            done = f.wait("PREVIEW_ALIGN")
        apply.assert_called_once()
        self.assertEqual(done["revision"], running["revision"] + 1)
        self.assertEqual(done["usage"][-1]["tokens"], TOKENS)
        self.assertFalse(done["commit"])
        f.reject("stop", revision=running["revision"])

    def test_e8_cancel_first_worktree_then_explicit_discard(self):
        f = self.f
        before = git(f.repo, "show-ref")
        f.draft()
        self.cancel_edit()
        state = f.wait("CANCELLED")
        self.assertEqual(state["actions"], ["discard"])
        self.assertTrue(f.lab.task.path.is_dir())
        start = time.monotonic_ns()
        self.assertEqual(f.act("discard")["phase"], "ROLLED_BACK")
        self.assertLessEqual(time.monotonic_ns()-start, 3_000_000_000)
        self.assertEqual(git(f.repo, "show-ref"), before)
        self.assertFalse(f.lab.task.path.exists())
        f.project.check()

    def test_e6_real_exit_deadline_freezes_even_when_process_exits_later(self):
        f = self.f
        f.draft()
        started = threading.Event()
        children = []
        signals = []
        spawn, signal_group = subprocess.Popen, provider.signal_group
        args = [sys.executable, "-I", "-B", "-c", "import time; time.sleep(15)"]

        def start(argv, *pos, **kw):
            child = spawn(argv, *pos, **kw)
            if argv == args:
                children.append(child)
                started.set()
            return child

        def withhold(child, sig):
            if sig and child in children:
                signals.append(sig)
                return True  # Only suppress delivery. Keep real waits, poll and group queries.
            return signal_group(child, sig)

        def query(prompt, schema, cancel):
            return provider.run_cli(args, f.repo.parent, {}, prompt, cancel, threading.Event(), None)

        f.query.side_effect = query
        try:
            with patch("provider.subprocess.Popen", start), patch("provider.signal_group", withhold):
                f.act("approve")
                self.assertTrue(started.wait(6))
                self.assertEqual(f.act("stop")["phase"], "STOPPING")
                state = f.wait("FAILED")
            report = f.lab.cancel.report()
            self.assertIsNone(children[0].poll())
            self.assertTrue(report["resources"]["cli"]["timed_out"])
            self.assertIsNone(report["resources"]["cli"]["exited_ns"])
            self.assertIsNone(report["total_ms"])
            self.assertGreaterEqual(report["sealed_ns"] - report["t0_ns"], 1_050_000_000)
            self.assertEqual(signals, [signal.SIGTERM, signal.SIGKILL])
            self.assertEqual(state["actions"], [])
            self.assertTrue(f.lab.task.path.is_dir())
        finally:
            for child in children:
                child.kill()
                child.wait(timeout=3)
        f.lab.cancel.finish("cli")
        self.assertEqual(f.lab.cancel.report(), report)
        self.assertEqual(f.lab.state()["actions"], [])

    def cancel_edit(self, inject=None):
        f = self.f
        entered, release = threading.Event(), threading.Event()

        def paused(prompt, schema, cancel):
            entered.set()
            if not release.wait(8):
                raise TimeoutError
            raise Cancelled()

        f.query.side_effect = paused
        f.act("approve")
        try:
            self.assertTrue(entered.wait(6))
            f.act("stop")
            if inject:
                inject(f.lab)
        finally:
            release.set()
            f.lab.worker.join(8)
            f.query.side_effect = None

    def test_e8_first_worktree_changed_before_cancel_completes(self):
        f = self.f
        f.draft()
        self.cancel_edit(lambda lab: (lab.task.path / "manual").write_bytes(b"mine"))
        self.assertEqual(f.wait("FAILED")["actions"], [])
        self.assertEqual((f.lab.task.path / "manual").read_bytes(), b"mine")
        f.reject("discard")

    def test_e8_explicit_actions_recheck_last_published_version(self):
        f = self.f
        for action in ("resume", "discard"):
            for kind in ("spec", "diff"):
                with self.subTest(action=action, kind=kind):
                    f.new_session()
                    f.first()
                    f.draft(behavior="another edit")
                    self.cancel_edit()
                    self.assertEqual(f.wait("CANCELLED")["actions"], ["resume", "discard"])
                    if kind == "spec":
                        f.lab.applied["goal"] = "unverified"
                    else:
                        f.lab.diff = "unverified"
                    self.assertEqual(f.act(action)["phase"], "FAILED")
                    self.assertEqual(f.lab.state()["actions"], [])
                    self.assertTrue(f.lab.task.path.exists())

    def test_e8_drift_during_retirement(self):
        f = self.f
        for kind in ("ref", "index", "file", "diff", "spec", "base"):
            with self.subTest(kind=kind):
                f.new_session()
                f.first()
                f.draft(behavior="another edit")

                def change(lab):
                    if kind == "base":
                        git(f.repo, "commit", "--allow-empty", "-m", "test: new base-astra")
                    elif kind == "ref":
                        git(lab.task.path, "symbolic-ref", "HEAD", "refs/heads/unrelated")
                    elif kind == "index":
                        lab.task.index.write_bytes(b"manual")
                    elif kind == "file":
                        (lab.task.path / "theme.css").write_bytes(b"manual")
                    elif kind == "diff":
                        lab.diff = "manual"
                    else:
                        lab.applied["goal"] = "manual"

                self.cancel_edit(change)
                self.assertEqual(f.wait("FAILED")["actions"], [])
                self.assertTrue(f.lab.task.path.is_dir())
                f.reject("resume")
                f.reject("discard")


class JointTests(unittest.TestCase):
    """Real task, manifests and link. Keep the API marker in a network-free runtime."""

    def setUp(self):
        self.f = f = test_project_stack.StackTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.lab = ProjectLab(f.project(joint=True), realtime="local")
        self.addCleanup(self.lab.close)
        self.query = self.enterContext(patch("project_model.query"))
        self.runtime = self.enterContext(patch("project.Vite")).return_value
        self.runtime.running = True
        self.runtime.url = "http://127.0.0.1:12345/" + "0" * 32 + "/"
        self.runtime.prepare.side_effect = lambda *_: self.lab.task.link_stack()
        self.runtime.close.side_effect = lambda: self.lab.task.unlink_stack()
        self.act("select", files=[f.src, f.api])

    def act(self, name, **kw):
        return self.lab.action({"action": name, "revision": self.lab.revision, **kw})

    def wait(self, phase):
        self.lab.worker.join(8)
        self.assertFalse(self.lab.worker.is_alive())
        state = self.lab.state()
        self.assertEqual(state["phase"], phase, state["error"])
        return state

    def card(self, version):
        rev = self.act("listen")["revision"]
        self.lab.recognize(rev, b"00", lambda _: version)
        self.query.return_value = test_project_iterations.CARD | {"behavior": version}, None
        self.act("draft")
        self.wait("AWAITING_APPROVAL")

    def publish(self, old, new):
        self.card(new)
        self.query.return_value = {"changes": [test_project_iterations.change(self.f.api, old, new)]}, TOKENS
        running = self.act("approve")
        count = self.runtime.publish.call_count
        candidate = self.wait("AWAITING_RUN")
        self.assertEqual(candidate["usage"][-1]["tokens"], TOKENS)
        self.assertEqual(self.runtime.publish.call_count, count)
        self.assertIn(old, (self.lab.task.path / self.f.api).read_text())
        with self.assertRaises(LabError):
            self.act("stop", revision=running["revision"])
        self.act("run")
        done = self.wait("PREVIEW_ALIGN")
        self.assertEqual(self.runtime.publish.call_count, count + 1)
        self.assertIn(new, self.runtime.publish.call_args.args[0][self.f.api])
        return done

    def cancel(self, inject=lambda: None):
        entered, release = threading.Event(), threading.Event()

        def paused(*args):
            entered.set()
            release.wait(8)
            return {"changes": [test_project_iterations.change(self.f.api, "v2", "v3")]}, TOKENS

        self.card("new")
        self.query.side_effect = paused
        try:
            running = self.act("approve")
            self.assertTrue(entered.wait(6))
            self.act("stop", revision=running["revision"])
            inject()
        finally:
            release.set()
            self.lab.worker.join(8)
            self.query.side_effect = None
        self.assertIsNone(self.lab.proposal)

    def test_e1_e5_e8_candidate_stop_resume_snapshot_then_discard(self):
        refs = git(self.f.repo, "show-ref")
        self.publish("not during setup", "v1")
        second = self.publish("v1", "v2")
        snapshot = self.lab.snapshot
        self.assertIsNotNone(snapshot)
        marker = self.runtime.publish.call_args
        self.cancel()
        self.assertEqual(self.wait("CANCELLED")["actions"], ["resume", "discard"])
        count = self.query.call_count
        restored = self.act("resume")
        self.assertEqual(restored["phase"], "PREVIEW_ALIGN")
        for key in ("diff", "spec", "iteration", "branch", "worktree", "dev_url"):
            self.assertEqual(restored[key], second[key])
        self.assertEqual(self.query.call_count, count)
        self.assertIs(self.lab.snapshot, snapshot)
        self.assertIn("undo", restored["actions"])
        self.assertEqual(self.runtime.publish.call_args, marker)
        self.assertEqual(self.runtime.publish.call_count, 2)
        self.assertIn("v2", (self.lab.task.path / self.f.api).read_text())
        self.cancel()
        self.wait("CANCELLED")
        before = time.monotonic_ns()
        self.assertEqual(self.act("discard")["phase"], "ROLLED_BACK")
        self.assertLessEqual(time.monotonic_ns()-before, 3_000_000_000)
        self.assertEqual(git(self.f.repo, "show-ref"), refs)
        self.assertFalse(self.lab.task.path.exists())

    def test_e8_dependency_link_substitution_blocks_recovery(self):
        self.publish("not during setup", "v2")
        link = self.lab.task.path.parent / "node_modules"

        def replace():
            link.unlink()
            link.symlink_to(self.f.repo)

        # Cleanup must not attempt to unlink a substituted dependency.
        self.addCleanup(setattr, self.runtime.close, "side_effect", None)
        self.cancel(replace)
        self.assertEqual(self.wait("FAILED")["actions"], [])
        self.assertEqual(link.readlink(), self.f.repo)

    def test_e8_loss_of_only_old_service(self):
        self.publish("not during setup", "v2")
        self.cancel(lambda: setattr(self.runtime, "running", False))
        lost = self.wait("FAILED")
        self.assertEqual(lost["actions"], ["discard"])
        self.assertFalse(lost["dev_url"])
        self.assertTrue(self.lab.task.path.exists())


if __name__ == "__main__":
    unittest.main()
