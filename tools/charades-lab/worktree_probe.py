"""M1 feasibility probe. Uses only disposable synthetic repositories (tested with Git 2.39.5).
Run with python3 worktree_probe.py -v. No model, source checkout, or network needed.
"""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class Refused(Exception):
    """No task execution is allowed with missing or stale approval."""


class WorktreeProbe(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="charades m1 ", dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source = self.root / "source"
        self.task = self.root / "task space"
        self.hooks = self.root / "empty hooks"
        self.hooks.mkdir()
        self.source.mkdir()
        self.branch = "feat/probe-astra"
        self.git(self.source, "init", "--template=", "-b", "main")
        (self.source / "app.txt").write_bytes(b"initial\n")
        self.git(self.source, "add", "--", "app.txt")
        self.git(self.source, "commit", "-m", "test: seed fixture-astra")
        self.base = self.identity()
        self.launches = 0

    def git(self, cwd, *args, with_hooks=False):
        # No inherited GIT_DIR, GIT_INDEX_FILE, GIT_WORK_TREE or global settings.
        env = {
            "PATH": os.defpath,
            "HOME": str(self.root),
            "LC_ALL": "C",
            "GIT_CEILING_DIRECTORIES": str(self.root),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_ALLOW_PROTOCOL": "",
        }
        cmd = ["git", "-c", "user.name=Probe", "-c", "user.email=probe@example.invalid"]
        if not with_hooks:
            cmd.extend(["-c", f"core.hooksPath={self.hooks}"])
        return subprocess.run(
            cmd + list(args),
            cwd=cwd,
            env=env,
            timeout=10,
            stdin=subprocess.DEVNULL,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.rstrip("\n")

    def identity(self, cwd=None):
        cwd = cwd or self.source
        return (
            self.git(cwd, "symbolic-ref", "HEAD"),
            self.git(cwd, "rev-parse", "--verify", "HEAD^{commit}"),
        )

    def snapshot(self):
        src = self.source
        return (
            self.identity(),
            self.git(src, "status", "--porcelain=v1", "-z"),
            (src / ".git/index").read_bytes(),
            {f.name: f.read_bytes() for f in src.iterdir() if f.is_file()},
        )

    def refs(self):
        return (
            self.git(self.source, "for-each-ref"),
            self.git(self.source, "worktree", "list", "--porcelain"),
        )

    def dispatch(self, approval, after_add=None):
        # Simulate two checkpoints, NOT a lock or an atomic cross-process transaction.
        if approval is None or self.identity() != approval:
            raise Refused("missing approval or stale source")
        self.git(self.source, "worktree", "add", "-b", self.branch, str(self.task), approval[1])
        if after_add:
            after_add()
        if self.identity() != approval or self.identity(self.task) != (
            "refs/heads/" + self.branch,
            approval[1],
        ):
            raise Refused("drift during preparation; keep worktree for inspection")
        self.launches += 1
        self.assertEqual((self.task / "app.txt").read_bytes(), b"initial\n")
        self.assertFalse((self.task / "notes.txt").exists())
        (self.task / "app.txt").write_bytes(b"small feature\n")
        self.git(self.task, "add", "--", "app.txt")
        self.git(self.task, "commit", "-m", "feat: exercise isolated change-astra")

    def test_dirty_main_is_preserved(self):
        (self.source / "app.txt").write_bytes(b"staged\n")
        self.git(self.source, "add", "--", "app.txt")
        (self.source / "app.txt").write_bytes(b"unstaged\n")
        (self.source / "notes.txt").write_bytes(b"untracked\n")
        before = self.snapshot()
        self.assertEqual(before[1], "MM app.txt\0?? notes.txt\0")
        self.dispatch(self.base)
        self.assertEqual(self.launches, 1)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.git(self.task, "rev-parse", "HEAD^"), self.base[1])
        self.assertEqual(
            self.git(self.task, "diff", "--name-status", self.base[1], "HEAD"), "M\tapp.txt"
        )
        self.assertEqual(self.git(self.task, "status", "--porcelain"), "")

    def test_clean_main_and_shared_git_metadata(self):
        before = self.snapshot()
        self.dispatch(self.base)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.git(self.source, "status", "--porcelain"), "")

        def directory(cwd, arg):
            return self.git(cwd, "rev-parse", "--path-format=absolute", arg)

        self.assertNotEqual(directory(self.task, "--git-dir"), directory(self.source, "--git-dir"))
        self.assertEqual(
            directory(self.task, "--git-common-dir"), directory(self.source, "--git-common-dir")
        )
        self.assertEqual(self.git(self.source, "rev-parse", self.branch), self.identity(self.task)[1])

    def test_no_approval_no_branch_or_worktree(self):
        before = self.snapshot(), self.refs()
        with self.assertRaises(Refused):
            self.dispatch(None)
        self.assertEqual((self.snapshot(), self.refs()), before)
        self.assertFalse(self.task.exists())
        self.assertEqual(self.launches, 0)

    def test_same_commit_different_ref(self):
        self.git(self.source, "switch", "-c", "test/other-astra")
        self.assertEqual(self.identity()[1], self.base[1])
        before = self.refs()
        with self.assertRaises(Refused):
            self.dispatch(self.base)
        self.assertEqual(self.refs(), before)
        self.assertFalse(self.task.exists())
        self.assertEqual(self.launches, 0)

    def test_same_ref_different_commit(self):
        self.git(self.source, "switch", "-c", "test/other-astra")
        approved = self.identity()
        self.git(self.source, "commit", "--allow-empty", "-m", "test: simulate drift-astra")
        self.assertNotEqual(self.identity()[1], approved[1])
        before = self.refs()
        with self.assertRaises(Refused):
            self.dispatch(approved)
        self.assertEqual(self.refs(), before)
        self.assertFalse(self.task.exists())
        self.assertEqual(self.launches, 0)

    def test_drift_during_setup_retains_prepared_worktree(self):
        self.git(self.source, "switch", "-c", "test/other-astra")
        approved = self.identity()

        def advance():
            self.git(self.source, "commit", "--allow-empty", "-m", "test: simulate drift-astra")

        with self.assertRaises(Refused):
            self.dispatch(approved, after_add=advance)
        self.assertEqual(self.launches, 0)
        self.assertEqual(self.identity(self.task)[1], approved[1])
        self.assertEqual(self.git(self.task, "status", "--porcelain"), "")

    def test_branch_collision_is_not_overwritten(self):
        self.git(self.source, "branch", self.branch)
        before = self.refs()
        with self.assertRaises(subprocess.CalledProcessError):
            self.dispatch(self.base)
        self.assertEqual(self.refs(), before)
        self.assertFalse(self.task.exists())
        self.assertEqual(self.launches, 0)

    def test_ambient_git_settings_and_checkout_hook(self):
        hooks = self.source / ".git/hooks"
        hooks.mkdir(exist_ok=True)
        hook = hooks / "post-checkout"
        hook.write_bytes(b"#!/bin/sh\ntouch hook-ran\n")
        hook.chmod(0o700)
        control = self.root / "control"
        self.git(self.source, "worktree", "add", "--detach", str(control), self.base[1], with_hooks=True)
        self.assertTrue((control / "hook-ran").exists())
        with patch.dict(
            os.environ,
            GIT_DIR=str(self.root / "bad-dir"),
            GIT_INDEX_FILE=str(self.root / "bad-index"),
            GIT_WORK_TREE=str(self.root / "bad-tree"),
        ):
            self.dispatch(self.base)
        self.assertFalse((self.task / "hook-ran").exists())
        self.assertFalse((self.root / "bad-index").exists())


if __name__ == "__main__":
    unittest.main()
