"""The launcher uses only a fixed fixture. No real microphone, project, browser or models."""

import http.client
import io
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import recall_trial as trial
from provider import LabError


def request(server, path="/state", payload=None, **headers):
    fields = {"X-Lab-Token": server.token, "Origin": server.origin, **headers}
    body = None
    if payload is not None:
        fields["Content-Type"] = "application/json"
        body = json.dumps(payload)
    with closing(http.client.HTTPConnection(server.host, timeout=4)) as client:
        client.request("GET" if body is None else "POST", path, body, fields)
        with client.getresponse() as response:
            return response.status, json.loads(response.read())


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve() / "local trial"

    def test_command_and_chrome_only(self):
        entry = Path(__file__).with_name("Recall.command")
        self.assertTrue(os.access(entry, os.X_OK))
        self.assertNotIn("http:", entry.read_text())
        server = Mock(origin="http://127.0.0.1:65004")
        with patch("recall_trial.subprocess.run") as run:
            trial.chrome(server)
            self.assertEqual(run.call_args.args[0],
                             ["/usr/bin/open", "-b", "com.google.Chrome", server.origin + "/"])
            self.assertFalse(run.call_args.kwargs.get("shell"))
            self.assertTrue(run.call_args.kwargs["check"])
            for exc in (FileNotFoundError(), subprocess.CalledProcessError(1, "open"),
                        subprocess.TimeoutExpired("open", 1)):
                run.side_effect = exc
                with self.assertRaisesRegex(LabError, "Google Chrome"):
                    trial.chrome(server)

    def test_scripts_do_not_accept_a_repo_or_address(self):
        with redirect_stderr(io.StringIO()):
            self.assertEqual(trial.main(["--repo", "."]), 2)
            self.assertEqual(trial.main(["https://example.invalid"]), 2)

    @unittest.skipUnless(Path("/bin/zsh").exists(), "requires the macOS launcher shell")
    def test_desktop_shortcut_from_another_directory_without_dependencies(self):
        self.root.mkdir()
        shortcut = self.root / "试用 回看.command"
        shortcut.symlink_to(Path(__file__).with_name("Recall.command").resolve())
        for args, code, hint in (([], 1, "缺少本机语音环境"), (["extra"], 2, "无需参数")):
            result = subprocess.run([shortcut, *args], env={"HOME": str(self.root), "PATH": "/bin:/usr/bin"},
                                    cwd=self.root.parent, capture_output=True, text=True, timeout=4, check=False)
            self.assertEqual(result.returncode, code)
            self.assertIn(hint, result.stderr)

    def test_failed_dependencies_identify_stage_and_release_lock(self):
        for step, stage in (("check_runtime", "Node.js"), ("load_decoder", "SenseVoice"),
                            ("local_model", "Qwen3-VL")):
            errors = io.StringIO()
            with self.subTest(step=step), patch.object(Path, "home", return_value=self.root), \
                    patch.object(trial.signal, "signal"), patch.object(trial, "chrome") as launch, \
                    patch.object(trial, "check_runtime"), patch.object(trial, "load_decoder"), \
                    patch.object(trial, "local_model"), redirect_stderr(errors), redirect_stdout(io.StringIO()):
                getattr(trial, step).side_effect = ValueError("private path")
                self.assertEqual(trial.main([]), 1)
                self.assertIn(stage, errors.getvalue())
                self.assertNotIn("private path", errors.getvalue())
                launch.assert_not_called()
                with trial.instance(self.root / "Library/Application Support/CharADEs/Recall") as owner:
                    self.assertIsNotNone(owner)

    def test_single_owner_stale_socket_and_no_overwrite(self):
        with trial.instance(self.root) as path:
            self.assertIsNotNone(path)
            with trial.instance(self.root) as other:
                self.assertIsNone(other)
            self.assertEqual(self.root.stat().st_mode & 0o777, 0o700)
            with socket.socket(socket.AF_UNIX) as stale:
                stale.bind(str(path))
        with trial.instance(self.root) as owner:
            self.assertFalse(owner.exists())
        for symlink in (False, True):
            if symlink:
                path.symlink_to(self.root / "absent")
            else:
                path.write_text("preserve")
            with self.assertRaises(LabError), trial.instance(self.root):
                self.fail("unexpected owner")
            self.assertTrue(path.is_symlink() if symlink else path.read_text() == "preserve")
            path.unlink()

    def test_private_directory_only(self):
        self.root.mkdir(mode=0o700)
        link = self.root.with_name("shortcut")
        link.symlink_to(self.root)
        for path in (link, self.root):
            if path == self.root:
                path.chmod(0o755)
            with self.assertRaises((OSError, LabError)), trial.instance(path):
                self.fail("not a private directory")

    def test_expiry_boundary(self):
        server = Mock(touched=4.0)
        self.assertFalse(trial.expired(server, 3603.99))
        self.assertTrue(trial.expired(server, 3604))
        self.assertTrue(trial.expired(server, 4805))

    def test_failed_warm_check_can_be_retried_without_renewing_idle_time(self):
        server = Mock(touched=4.0)
        server.lab.activation = threading.Lock()
        server.room.lock, server.room.sid = threading.Lock(), None
        errors = (LabError("preview"), TimeoutError(), http.client.BadStatusLine("invalid"))
        with patch.object(trial, "ready", side_effect=[*errors, None]), patch.object(trial, "chrome") as launch:
            for _ in errors:
                self.assertEqual(trial.reopen(server), b"E")
                self.assertEqual(server.touched, 4.0)
            launch.assert_not_called()
            self.assertEqual(trial.reopen(server), b"O")
            launch.assert_called_once_with(server)

    def test_no_chrome_when_preview_fails(self):
        with patch.object(trial.Vite, "prepare", side_effect=LabError("prepare")), \
             patch.object(trial.Vite, "close") as close, patch.object(trial, "chrome") as launch:
            with self.assertRaisesRegex(LabError, "prepare"), trial.preview(Mock(), Mock()):
                self.fail("no server")
            close.assert_called_once()
            launch.assert_not_called()

    def test_cleanup_does_not_remove_a_replaced_notification_file(self):
        self.root.mkdir()
        path = self.root / "open"
        stop = threading.Event()

        def replace(_):
            path.unlink()
            path.write_text("preserve")
            stop.set()

        with patch.object(trial, "chrome", side_effect=replace), redirect_stdout(io.StringIO()):
            trial.serve(Mock(origin="http://127.0.0.1:65004"), path, stop)
        self.assertEqual(path.read_text(), "preserve")


class TrialTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(os, "defpath", os.path.dirname(shutil.which("node")) + ":" + os.defpath))

    def test_trial_remains_read_only_after_relaunch(self):
        old = "invalid"
        for _ in range(2):
            with trial.preview(Mock(), Mock()) as server:
                runtime = server.lab.runtime
                pid, directory = runtime.proc, runtime.root
                self.assertTrue(runtime.running)
                self.assertNotEqual(server.token, old)
                self.assertEqual(request(server, **{"X-Lab-Token": old})[0], 403)
                old = server.token
                before = server.touched = time.monotonic() - 3599
                with closing(http.client.HTTPConnection(server.host, timeout=4)) as client:
                    client.request("GET", "/")
                    with client.getresponse() as response:
                        self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
                        self.assertEqual(response.getheader("Cache-Control"), "no-store")
                        self.assertIn(f'name="lab-token" content="{server.token}"', response.read().decode())
                status, state = request(server)
                self.assertEqual((status, state["actions"], state["recall_trial"]), (200, [], True))
                self.assertNotIn(str(directory), str(state))
                self.assertEqual(server.touched, before)
                for path in ("/action", "/speech", "/visual-draft", "/utterance",
                             "/realtime/confirm", "/realtime/caption", "/realtime/other"):
                    self.assertEqual(request(server, path, {})[0], 403, path)
                path = "/realtime/open"
                base = {"revision": 1, "provider": "local"}
                for extra in ({}, {"audio_only": True}, {"audio_only": True, "hands_free": True},
                              {"recall": True, "provider": "openai"}, {"recall": True, "revision": 2}):
                    self.assertEqual(request(server, path, base | extra)[0], 409)
                body = base | {"recall": True}
                for wrong in ({"Origin": "null"}, {"Host": "bad.invalid"}, {"X-Lab-Token": "other"}):
                    self.assertEqual(request(server, path, body, **wrong)[0], 403)
                self.assertEqual(server.touched, before)
                code, grant = request(server, path, body)
                self.assertEqual(code, 200)
                self.assertGreater(server.touched, before)
                self.assertEqual(request(server, path, body)[0], 409)
                self.assertEqual(request(server, "/realtime/close", grant), (200, {}))
                self.assertEqual(request(server)[1], state)
            self.assertIsNotNone(pid.poll())
            self.assertFalse(directory.exists())
            with self.assertRaises(OSError):
                socket.create_connection(server.server_address, timeout=1).close()

    def test_reopen_idle_but_never_steal_an_active_grant(self):
        with tempfile.TemporaryDirectory() as tmp, trial.preview(Mock(), Mock()) as server:
            path = Path(tmp) / "open"
            stop = threading.Event()
            with patch.object(trial, "chrome") as launch:
                server.touched -= 2000
                thread = threading.Thread(target=trial.serve, args=(server, path, stop))
                thread.start()
                try:
                    for _ in range(100):
                        if trial.notify(path) == b"O":
                            break
                        time.sleep(0.02)
                    else:
                        self.fail("second launch did not reach the owner")
                    self.assertGreater(server.touched, time.monotonic() - 10)
                    self.assertEqual(launch.call_count, 2)
                    launch.side_effect = LabError("Chrome")
                    before = server.touched
                    self.assertEqual(trial.notify(path), b"E")
                    self.assertEqual(server.touched, before)
                    launch.reset_mock(side_effect=True)
                    self.assertEqual(request(server, "/realtime/open",
                                             {"revision": 1, "provider": "local", "recall": True})[0], 200)
                    self.assertEqual(trial.notify(path), b"A")
                    launch.assert_not_called()
                    self.assertIsNotNone(server.room.sid)
                    server.touched -= 3601
                    thread.join(3)
                    self.assertFalse(thread.is_alive())
                finally:
                    stop.set()
                    thread.join(3)
            self.assertFalse(path.exists())

    def test_browser_failure_unwinds_vite(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(trial, "chrome", side_effect=LabError("Chrome")):
            path = Path(tmp) / "open"
            with self.assertRaisesRegex(LabError, "Chrome"), trial.preview(Mock(), Mock()) as server:
                proc = server.lab.runtime.proc
                trial.serve(server, path, threading.Event())
            self.assertFalse(path.exists())
            self.assertIsNotNone(proc.poll())
