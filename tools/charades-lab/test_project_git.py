"""Project mode uses only synthetic, local Git repositories in these tests."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from project_git import Project, eligible
from provider import ExitUnconfirmed, LabError, environment

FILE = "src/hello.py"
BEFORE = "print('你好')\n"
AFTER = "print('你好，世界')\n"
JS = "other.js"
NEW_JS = "let i = 2;\n"


class ProjectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="project voice ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.repo = self.home / "source"
        self.tasks = self.home / "tasks"
        self.repo.mkdir()
        self.git("init", "--template=", "-b", "main")
        (self.repo / "src").mkdir()
        (self.repo / FILE).write_text(BEFORE)
        (self.repo / "other.js").write_text("let i = 1;\n")
        (self.repo / ".gitignore").write_text("*.log\n")
        self.seed()
        (self.repo / "cache.log").write_bytes(b"local cache")

    def git(self, *args, root=None):
        return (
            subprocess.run(
                ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
                cwd=root or self.repo,
                env=environment(self.home),
                check=True,
                capture_output=True,
            )
            .stdout.decode()
            .rstrip("\n")
        )

    def seed(self):
        self.git("add", ".")
        self.git("commit", "-m", "test: seed fixture-astra")

    def snapshot(self):
        return (
            self.git("rev-parse", "HEAD"),
            self.git("symbolic-ref", "HEAD"),
            (self.repo / ".git/index").read_bytes(),
            (self.repo / FILE).read_bytes(),
            (self.repo / "cache.log").read_bytes(),
        )

    def project(self):
        return Project(self.repo, self.tasks)

    def preview(self):
        task = self.project().task(FILE)
        self.assertEqual(task.start(), BEFORE)
        self.assertTrue(task.can_discard)
        diff = task.apply(AFTER)
        self.assertEqual(diff, self.git("diff", root=task.path) + "\n")
        return task

    def test_selection_and_allocation_are_read_only(self):
        for name in (
            ".bad.py",
            ".cache/a.js",
            "data/b.js",
            "dist/b.py",
            "Vendor/a.js",
            "credentials.py",
            "TOKEN.js",
            "private_key.py",
            "not.py.txt",
            "文.js",
            "run.py",
            "empty.py",
            "big.py",
            "safe.cjs",
            "safe.mjs",
        ):
            path = self.repo / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"x")
        (self.repo / "run.py").chmod(0o755)
        (self.repo / "empty.py").write_bytes(b"")
        (self.repo / "big.py").write_bytes(b"x" * 65537)
        (self.repo / "link.py").symlink_to(FILE)
        self.seed()
        before = self.snapshot()
        refs = self.git("for-each-ref")
        project = self.project()
        self.assertCountEqual(project.files, [FILE, "other.js", "safe.cjs", "safe.mjs"])
        self.assertEqual(project.base, before[0])
        for bad in ("link.py", "../src/hello.py", ".bad.py", "--help", "data/b.js", "run.py"):
            with self.assertRaises(LabError):
                project.task(bad)
        task = project.task(FILE)
        self.assertRegex(task.branch, r"^feat/voice-[a-z0-9]+-astra$")
        self.assertFalse(task.can_discard)
        self.assertFalse(self.tasks.exists())
        self.assertEqual(self.git("for-each-ref"), refs)
        self.assertEqual(self.snapshot(), before)

    def test_dirty_source_or_changed_branch_blocks_start(self):
        task = self.project().task(FILE)
        note = self.repo / "untracked"
        note.touch()
        with self.assertRaises(LabError):
            task.start()
        self.assertFalse(task.path.exists())
        note.unlink()
        self.git("branch", "same-tip")
        self.git("symbolic-ref", "HEAD", "refs/heads/same-tip")
        with self.assertRaises(LabError):
            task.start()
        self.assertFalse(task.path.exists())
        (self.repo / FILE).write_text(AFTER)
        with self.assertRaises(LabError):
            self.project()
        self.git("add", FILE)
        with self.assertRaises(LabError):
            self.project()

    def test_block_unsafe_setup(self):
        with self.assertRaises(LabError):
            Project(self.repo, self.repo / "nested").task(FILE).start()
        task = self.project().task(FILE)
        self.git("branch", task.branch)
        with self.assertRaises(LabError):
            task.start()
        self.assertFalse(task.can_discard)
        self.assertFalse(task.path.exists())
        self.assertEqual(self.git("rev-parse", task.branch), self.git("rev-parse", "HEAD"))
        self.git("update-index", "--add", "--cacheinfo", f"160000,{self.git('rev-parse', 'HEAD')},sub")
        with self.assertRaises(LabError):
            self.project()
        self.git("commit", "-m", "test: gitlink-astra")
        with self.assertRaises(LabError):
            self.project().task(FILE).start()

    def test_filter_never_launches(self):
        (self.repo / ".gitattributes").write_text("*.py filter=custom\n")
        self.seed()
        conditional = self.home / "branch-config"
        conditional.write_text('[filter "custom"]\n\tsmudge = "touch bad.log; cat"\n')
        self.git("config", "includeIf.onbranch:feat/**.path", str(conditional))
        with self.assertRaises(LabError):
            self.project().task(FILE).start()
        self.assertFalse(list(self.home.rglob("bad.log")))

    def test_commit_exact_tree_with_hooks_and_ambient_git_disabled(self):
        before = self.snapshot()
        self.git("config", "author.email", "author@example.invalid")
        self.git("config", "committer.email", "committer@example.invalid")
        hooks = self.repo / ".git/hooks"
        hooks.mkdir(exist_ok=True)
        for name in ("post-checkout", "reference-transaction", "pre-commit", "post-commit"):
            hook = hooks / name
            hook.write_text("#!/bin/sh\ntouch bad.log\nexit 1\n")
            hook.chmod(0o700)
        with patch.dict(
            os.environ, GIT_DIR="/missing", GIT_INDEX_FILE="/missing", GIT_EXTERNAL_DIFF="false"
        ):
            task = self.preview()
            self.assertEqual(self.git("rev-parse", task.branch), before[0])
            sha = task.commit()
        self.assertFalse(list(self.home.rglob("bad.log")))
        self.assertEqual(self.git("rev-parse", task.branch), sha)
        self.assertEqual(self.git("show", "-s", "--format=%P", sha), before[0])
        self.assertEqual(self.git("diff", "--name-only", before[0], sha), FILE)
        self.assertEqual(self.git("show", f"{sha}:{FILE}") + "\n", AFTER)
        self.assertRegex(self.git("show", "-s", "--format=%s", sha), "^feat: .+-astra$")
        self.assertEqual(
            self.git("show", "-s", "--format=%ae %ce", sha),
            "charades@example.invalid charades@example.invalid",
        )
        self.assertEqual(self.git("status", "--porcelain", root=task.path), "")
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(task.can_discard)
        with self.assertRaises(LabError):
            task.discard()
        with self.assertRaises(LabError):
            task.commit()
        self.assertTrue(task.path.exists())

    def test_discard_clean_failed_or_previewed_task(self):
        before = self.snapshot()
        refs = self.git("for-each-ref")
        for text in (None, BEFORE, "", AFTER + "  \n", AFTER):
            task = self.project().task(FILE)
            task.start()
            if text == AFTER:
                task.apply(text)
            elif text is not None:
                with self.assertRaises(LabError):
                    task.apply(text)
            task.discard()
            self.assertFalse(task.can_discard)
            self.assertFalse(task.path.exists())
            self.assertEqual(self.git("for-each-ref"), refs)
            self.assertEqual(self.snapshot(), before)

    def test_external_content_never_deleted(self):
        for name in ("manual.log", "src/other", "other.js", FILE):
            with self.subTest(name=name):
                task = self.preview()
                added = task.path / name
                added.write_text("preserve")
                with self.assertRaises(LabError):
                    task.discard()
                self.assertFalse(task.can_discard)
                self.assertEqual(added.read_text(), "preserve")
                self.assertEqual(self.git("rev-parse", task.branch), self.git("rev-parse", "HEAD"))

    def test_symlink_swap_blocks_write(self):
        task = self.project().task(FILE)
        task.start()
        (task.path / "src").rename(task.path / "old")
        (task.path / "src").symlink_to(self.repo / "src")
        with self.assertRaises(LabError):
            task.apply(AFTER)
        self.assertEqual((self.repo / FILE).read_text(), BEFORE)
        self.assertFalse(task.can_discard)

    def test_wrong_branch_target_prevents_discard(self):
        task = self.preview()
        self.git("symbolic-ref", "HEAD", "refs/heads/main", root=task.path)
        with self.assertRaises(LabError):
            task.discard()
        self.assertFalse(task.can_discard)
        self.assertEqual((task.path / FILE).read_text(), AFTER)

    def test_locked_worktree_keeps_preview(self):
        task = self.preview()
        self.git("worktree", "lock", str(task.path))
        with self.assertRaises(LabError):
            task.discard()
        self.assertFalse(task.can_discard)
        self.assertEqual((task.path / FILE).read_text(), AFTER)

    def test_invalid_blob_rejected_before_checkout(self):
        for raw in (b"\xff", b"x\x00y"):
            (self.repo / FILE).write_bytes(raw)
            self.seed()
            with self.assertRaises(LabError):
                self.project().task(FILE).start()
            self.assertFalse(self.tasks.exists())

    def test_commit_rechecks_source_task_and_index(self):
        for drift in ("bytes", "stage", "hidden", "branch", "source"):
            with self.subTest(drift=drift):
                task = self.preview()
                old = self.git("rev-parse", task.branch)
                if drift == "bytes":
                    (task.path / FILE).write_text("print('changed')\n")
                elif drift == "stage":
                    self.git("add", FILE, root=task.path)
                elif drift == "hidden":
                    self.git("update-index", "--assume-unchanged", "other.js", root=task.path)
                elif drift == "branch":
                    self.git("symbolic-ref", "HEAD", "refs/heads/main", root=task.path)
                else:
                    self.git("commit", "--allow-empty", "-m", "test: drift-astra")
                with self.assertRaises(LabError):
                    task.commit()
                self.assertTrue(task.path.exists())
                self.assertEqual(self.git("rev-parse", task.branch), old)
                self.assertFalse(task.can_discard)

    def test_vite_extensions_require_explicit_mode(self):
        for name in ("App.jsx", "Root.tsx", "state.ts"):
            (self.repo / name).write_text("export default 1;")
            self.assertTrue(eligible(name))
        self.seed()
        self.assertCountEqual(Project(self.repo, self.tasks, web=True).files, [FILE, JS])
        dynamic = Project(self.repo, self.tasks, dynamic=True)
        self.assertFalse(dynamic.symlinks)
        self.assertIn("Root.tsx", dynamic.files)

    def test_publication_failure_restores_contents_and_freezes(self):
        task = self.project().task([FILE, JS])
        task.start()
        original = task.apply({FILE: AFTER})

        def lost_ack(written):
            self.assertEqual(written, {JS: NEW_JS})
            self.assertEqual((task.path / JS).read_text(), NEW_JS)
            raise LabError("回执未知")

        with self.assertRaisesRegex(LabError, "回执未知"):
            task.apply({JS: NEW_JS}, publish=lost_ack)
        self.assertEqual((task.path / JS).read_text(), "let i = 1;\n")
        self.assertEqual((task.path / FILE).read_text(), AFTER)
        self.assertEqual(task.preview, original)
        self.assertFalse(task.can_discard)
        with self.assertRaises(LabError):
            task.commit()

    def test_unknown_exit_preserves_written_bytes_and_freezes(self):
        task = self.project().task(FILE)
        task.start()

        def unknown_exit(written):
            self.assertEqual(written, {FILE: AFTER})
            raise ExitUnconfirmed("进程组退出未知")

        with self.assertRaises(ExitUnconfirmed):
            task.apply(AFTER, publish=unknown_exit)
        self.assertEqual((task.path / FILE).read_text(), AFTER)
        self.assertIsNone(task.preview)
        self.assertFalse(task.can_discard)
        for op in (task.current, task.commit, task.discard):
            with self.assertRaises(LabError):
                op()

    def test_web_selection_is_opt_in_and_bounded_before_checkout(self):
        for name in ("a.html", "b.html", "a.css", "b.css"):
            (self.repo / name).write_text("body {}\n")
            self.assertTrue(eligible(name))
        self.seed()
        self.assertCountEqual(self.project().files, [FILE, JS])
        project = Project(self.repo, self.tasks, web=True)
        four = ["a.html", "a.css", FILE, JS]
        refs = self.git("for-each-ref")
        for bad in (
            [],
            [FILE, FILE],
            four + ["b.css"],
            ["a.html", "b.html"],
            [JS, "../a.css"],
            [None],
            [[FILE]],
            FILE + "\n" + JS,
            {JS: "x"},
        ):
            with self.subTest(bad=bad), self.assertRaises(LabError):
                project.task(bad)
        task = project.task(four)
        four.clear()
        self.assertFalse(self.tasks.exists())
        self.assertEqual(self.git("for-each-ref"), refs)
        self.assertEqual(list(task.start()), ["a.html", "a.css", FILE, JS])
        task.apply({"a.html": "<p>你好</p>\n", "a.css": "p { color: red }\n", FILE: AFTER, JS: NEW_JS})
        self.assertEqual(task.current()["a.html"], "<p>你好</p>\n")
        task.discard()
        self.assertEqual(self.git("for-each-ref"), refs)

    def test_single_file_protocol_and_single_item_list(self):
        task = self.preview()
        self.assertEqual(task.current(), AFTER)
        task.apply("print(2)\n")
        self.assertEqual(task.current(), "print(2)\n")
        task.discard()
        task = self.project().task([FILE])
        self.assertEqual(task.start(), {FILE: BEFORE})
        task.apply({FILE: AFTER})
        self.assertEqual(task.current(), {FILE: AFTER})
        task.discard()

    def test_incremental_subset_one_final_commit(self):
        before = self.snapshot()
        task = self.project().task([JS, FILE])
        initial = task.start()
        self.assertEqual(initial, {JS: "let i = 1;\n", FILE: BEFORE})
        initial[JS] = "user changes a returned copy"
        task.apply({FILE: AFTER, JS: NEW_JS})
        first = task.current()
        self.assertEqual(first, {JS: NEW_JS, FILE: AFTER})
        final = "let i = 3;\n"
        diff = task.apply({JS: final})
        self.assertEqual(task.current(), {JS: final, FILE: AFTER})
        self.assertEqual(diff, self.git("diff", root=task.path) + "\n")
        self.assertIn("+" + AFTER, diff)
        self.assertEqual(self.git("rev-parse", task.branch), before[0])
        sha = task.commit()
        self.assertEqual(self.git("show", "-s", "--format=%P", sha), before[0])
        self.assertEqual(self.git("diff", before[0], sha) + "\n", diff)
        self.assertEqual(self.snapshot(), before)

    def test_mixed_binary_attribute_shows_all_utf8_hunks(self):
        (self.repo / ".gitattributes").write_text("*.js -diff\n")
        self.seed()
        task = self.project().task([FILE, JS])
        task.start()
        preview = task.apply({FILE: AFTER, JS: NEW_JS})
        self.assertIn("Binary files", self.git("diff", root=task.path))
        self.assertNotIn("Binary files", preview)
        self.assertIn("+" + AFTER, preview)
        self.assertIn("+" + NEW_JS, preview)
        sha = task.commit()
        self.assertEqual(self.git("diff", "--text", sha + "^", sha) + "\n", preview)

    def test_candidate_is_validated_before_any_write_and_partial_revert_is_allowed(self):
        task = self.project().task([FILE, JS])
        original = task.start()
        task.apply({FILE: AFTER, JS: NEW_JS})
        with patch("project_git.os.replace") as replace:
            for changes in (
                {},
                "wrong",
                {JS: NEW_JS},
                {FILE: BEFORE, JS: ""},
                {JS: None},
                {JS: "x" * 65537},
                {FILE: BEFORE, "other.py": "x"},
                original,
            ):
                with self.subTest(changes=list(changes)), self.assertRaises(LabError):
                    task.apply(changes)
            replace.assert_not_called()
        diff = task.apply({JS: original[JS]})
        self.assertNotIn(JS, diff)
        self.assertEqual(task.current(), {FILE: AFTER, JS: original[JS]})
        task.discard()

    def test_failed_iteration_recovers_exact_previous_preview(self):
        task = self.project().task([FILE, JS])
        task.start()
        first = task.apply({FILE: AFTER})
        previous = task.current()
        replace = os.replace

        def fail_second(src, dst):
            if dst == task.path / JS:
                raise OSError("second write failed")
            replace(src, dst)

        with patch("project_git.os.replace", side_effect=fail_second), self.assertRaises(LabError):
            task.apply({FILE: "print(3)\n", JS: NEW_JS})
        self.assertEqual(task.current(), previous)
        with self.assertRaises(LabError):
            task.apply({FILE: BEFORE, JS: "let x = 3;  \n"})
        self.assertEqual(task.current(), previous)
        # Plain git diff can rewrite the index stat cache after restoring a file.
        self.assertEqual(
            self.git("-c", "diff.autoRefreshIndex=false", "diff", root=task.path) + "\n", first
        )
        task.discard()

    def test_external_write_during_failed_iteration_must_not_be_rolled_back(self):
        task = self.project().task([FILE, JS])
        task.start()
        replace = os.replace

        def interrupt(src, dst):
            if dst == task.path / JS:
                (task.path / FILE).write_text("external")
                raise OSError("interrupted")
            replace(src, dst)

        with patch("project_git.os.replace", side_effect=interrupt), self.assertRaises(LabError):
            task.apply({FILE: AFTER, JS: NEW_JS})
        self.assertFalse(task.can_discard)
        self.assertEqual((task.path / FILE).read_text(), "external")

    def test_failed_rollback_freezes_task(self):
        task = self.project().task([FILE, JS])
        task.start()
        task.apply({FILE: AFTER})
        replace = os.replace
        calls = 0

        def fail_after_first(src, dst):
            nonlocal calls
            calls += 1
            if calls > 1:
                raise OSError("cannot write")
            replace(src, dst)

        with patch("project_git.os.replace", side_effect=fail_after_first), self.assertRaises(LabError):
            task.apply({FILE: "print(3)\n", JS: NEW_JS})
        self.assertFalse(task.can_discard)
        self.assertTrue(task.path.exists())
        for action in (task.current, task.commit, task.discard):
            with self.assertRaises(LabError):
                action()

    def test_failed_current_stays_frozen_after_external_change_is_undone(self):
        for drift in ("task", "source", "diff"):
            with self.subTest(drift=drift):
                task = self.preview()
                if drift == "diff":
                    saved = task.preview
                    task.preview = "incorrect diff"
                else:
                    extra = (task.path if drift == "task" else self.repo) / "manual"
                    extra.touch()
                with self.assertRaises(LabError):
                    task.current()
                if drift == "diff":
                    task.preview = saved
                else:
                    extra.unlink()
                for action in (
                    task.current,
                    lambda task=task: task.apply("print(1)\n"),
                    task.commit,
                    task.discard,
                ):
                    with self.assertRaises(LabError):
                        action()
                self.assertFalse(task.can_discard)
                self.assertEqual((task.path / FILE).read_text(), AFTER)


if __name__ == "__main__":
    unittest.main()
