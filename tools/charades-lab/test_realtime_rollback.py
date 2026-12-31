"""Realtime handoff and one-step restore using disposable Git tasks. No external models."""

import json
import threading
import unittest
from unittest.mock import patch

import project_vite
import test_joint_edit
import test_vite_flow
from project import ProjectLab
from project_git import git
from provider import LabError


class RealtimeTests(unittest.TestCase):
    def vite_fixture(self, provider="local"):
        f = test_vite_flow.ViteFlowTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        origin = f.lab.origin
        f.lab = ProjectLab(f.project, realtime=provider)
        f.lab.origin = origin
        self.addCleanup(f.lab.close)
        f.act("select", file=test_vite_flow.APP)
        return f

    def joint_fixture(self, provider="openai"):
        f = test_joint_edit.JointTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        origin = f.lab.origin
        f.lab = ProjectLab(f.project, realtime=provider)
        f.lab.origin = origin
        self.addCleanup(f.lab.close)
        f.action("select", files=[f.f.src, f.f.api])
        return f

    def test_disabled_and_first_preview_gates(self):
        f = self.vite_fixture("")
        state = f.first()
        self.assertNotIn("realtime", state)
        self.assertNotIn("voice_scope", state)
        self.assertNotIn("milestone", state)
        for kind, args in (("note", {"text": "修改按钮"}), ("undo", {})):
            self.assertNotIn(kind, state["actions"])
            with self.assertRaises(LabError):
                f.act(kind, **args)
        f.act("discard")

    def test_initial_note_scope_and_approval(self):
        f = self.joint_fixture("local")
        before = f.lab.state()
        self.assertRegex(before["voice_scope"], r"^[0-9a-f]{24}$")
        self.assertEqual(before["milestone"], "idle")
        for names in ([f.f.api], [f.f.src]):
            state = f.action("select", files=names)
            self.assertNotIn("note", state["actions"])
            with self.assertRaises(LabError):
                f.action("note", text="直接提交")
        state = f.action("select", files=before["selected"])
        self.assertNotEqual(state["voice_scope"], before["voice_scope"])
        with self.assertRaises(LabError):
            f.lab.action({"action": "note", "revision": before["revision"], "text": "旧话"})
        note = f.action("note", text="批准执行")
        self.assertEqual(note["phase"], "TRANSCRIBED")
        self.assertNotIn("note", note["actions"])
        for kind in ("approve", "run", "commit"):
            with self.assertRaises(LabError):
                f.action(kind)
        f.query.assert_not_called()
        self.assertFalse(f.f.tasks.exists())
        after = f.action("reset")
        self.assertNotEqual(after["voice_scope"], note["voice_scope"])
        self.assertEqual(after["transcript"], "")

    def test_progress_is_separate_from_approval_and_stop_revision(self):
        f = self.vite_fixture()
        scope = f.lab.voice_scope
        f.act("note", text="按钮改为完成")
        f.query.return_value = test_vite_flow.CARD, None
        self.assertEqual(f.act("draft")["milestone"], "drafting")
        self.assertEqual(f.wait("AWAITING_APPROVAL")["milestone"], "spec")
        started = threading.Event()

        def wait_for_stop(prompt, schema, cancel):
            started.set()
            self.assertTrue(cancel.wait(5))
            raise LabError("private error text")

        f.query.side_effect = wait_for_stop
        signal = f.act("approve")
        self.assertEqual(signal["milestone"], "preparing")
        self.assertTrue(started.wait(4))
        coding = f.lab.state()
        self.assertEqual(coding["milestone"], "coding")
        self.assertEqual(coding["revision"], signal["revision"])
        self.assertEqual(coding["voice_scope"], scope)
        self.assertEqual(f.act("stop", revision=signal["revision"])["milestone"], "stopping")
        cancelled = f.wait("CANCELLED")
        self.assertEqual(cancelled["milestone"], "cancelled")
        self.assertIsNone(cancelled["usage"][-1]["tokens"])
        self.assertEqual(f.act("discard")["milestone"], "idle")

    def test_all_published_milestones_and_cloud_exclusion(self):
        cloud = self.vite_fixture("openai").lab.state()
        for key in ("voice_scope", "milestone"):
            self.assertNotIn(key, cloud)
        self.assertNotIn("note", cloud["actions"])
        f = self.joint_fixture("local")
        f.propose()
        self.assertEqual(f.lab.state()["milestone"], "candidate")
        self.assertEqual(f.action("run")["milestone"], "preview")
        self.assertEqual(f.wait("PREVIEW_ALIGN")["milestone"], "ready")
        f.propose("number:2", "number:3")
        f.publish()
        self.assertEqual(f.action("undo")["milestone"], "restoring")
        self.assertEqual(f.wait("PREVIEW_ALIGN")["milestone"], "restored")
        self.assertEqual(f.action("commit")["milestone"], "committed")

    def test_note_is_explicit_and_does_not_approve_or_dispatch(self):
        f = self.vite_fixture()
        self.assertEqual(f.lab.state()["realtime"], "local")
        # Local audio can now hand off the first note, but still cannot approve it.
        self.assertEqual(f.act("note", text="开始")["phase"], "TRANSCRIBED")
        with self.assertRaises(LabError):
            f.act("approve")
        f.query.assert_not_called()
        f.act("reset")
        first = f.first()
        self.assertNotIn("undo", first["actions"])
        self.assertNotIn("dialogue", first)
        count = f.query.call_count
        for args in (
            {},
            {"text": ""},
            {"text": "   "},
            {"text": "换行\n"},
            {"text": "甲" * 501},
            {"text": None},
            {"text": "提交", "approve": True},
            {"text": "过期", "revision": first["revision"] - 1},
        ):
            with self.subTest(args=args), self.assertRaises(LabError):
                f.act("note", **args)
        note = f.act("note", text="按钮改为办妥")
        self.assertEqual(note["phase"], "TRANSCRIBED")
        self.assertEqual(note["transcript"], "按钮改为办妥")
        self.assertEqual(note["previous"], first["spec"])
        self.assertIsNone(note["spec"])
        self.assertEqual(f.query.call_count, count)
        for action in ("approve", "undo", "commit"):
            with self.assertRaises(LabError):
                f.act(action)
        f.query.return_value = test_vite_flow.CARD | {"behavior": note["transcript"]}, None
        f.act("draft")
        f.wait("AWAITING_APPROVAL")
        payload = json.loads(f.query.call_args.args[0].splitlines()[-1])
        self.assertEqual(payload["transcript"], note["transcript"])
        self.assertEqual(payload["feedback"]["diff"], first["diff"])
        second = f.edit("完成", "办妥")
        self.assertIn("undo", second["actions"])
        f.draft("改成已处理")
        third = f.edit("办妥", "已处理")
        self.assertNotEqual(third["spec"], second["spec"])
        count = f.query.call_count
        with self.assertRaises(LabError):
            f.act("undo", revision=second["revision"])
        with self.assertRaises(LabError):
            f.act("undo", text="更改内容")
        self.assertEqual(f.act("undo")["phase"], "RUNNING_PREVIEW")
        restored = f.wait("PREVIEW_ALIGN")
        self.assertGreater(restored["revision"], third["revision"])
        self.assertNotIn("undo", restored["actions"])
        for key in ("spec", "iteration", "diff", "branch", "worktree", "dev_url"):
            self.assertEqual(restored[key], second[key])
        self.assertEqual(f.query.call_count, count)
        self.assertIn("办妥", f.lab.task.current())
        with self.assertRaises(LabError):
            f.act("undo")
        result = f.act("commit")
        self.assertEqual(result["phase"], "COMMITTED")
        self.assertEqual(
            git(f.repo, "diff", first["base"], result["commit"]).decode(), second["diff"]
        )
        f.project.check()

    def two_versions(self):
        f = self.joint_fixture()
        f.propose()
        first = f.publish()
        f.propose("number:2", "number:3", ui="export default 3")
        second = f.publish()
        self.assertEqual(second["realtime"], "openai")
        self.assertIn("undo", second["actions"])
        return f, first, second

    def test_stop_in_publish_exception_gap_cannot_claim_the_round(self):
        for action in ("run", "undo"):
            for fault in ("partial", "after_publish"):
                with self.subTest(action=action, fault=fault):
                    self.check_publish_failure(action, fault)

    def check_publish_failure(self, action, fault):
        f, _, second = self.two_versions()
        if action == "run":
            f.propose("number:3", "number:4")
        lab = f.lab
        task, runtime, lock = lab.task, lab.runtime, lab.lock
        replace, publish = task._replace, runtime.publish
        gap, release = threading.Event(), threading.Event()
        writes = []

        class FailureLock:
            def __enter__(self):
                return lock.__enter__()

            def __exit__(self, kind, error, tb):
                lock.__exit__(kind, error, tb)
                if kind and threading.current_thread() is lab.worker and writes:
                    # The worker has released the publish lock, but cannot yet
                    # take the exception handler's lock. Let the real action race.
                    gap.set()
                    release.wait(10)

        def write(name, data):
            replace(name, data)
            writes.append(name)
            if fault == "partial" and len(writes) == 1:
                raise LabError("injected write failure")

        def switch(changes):
            publish(changes)
            raise LabError("injected failure after switch")

        with (
            patch.object(lab, "lock", FailureLock()),
            patch.object(task, "_replace", write),
            patch.object(runtime, "publish", side_effect=switch) as switched,
        ):
            version = f.action(action)["revision"]
            try:
                self.assertTrue(gap.wait(12))
                with self.assertRaises(LabError):
                    lab.action({"action": "stop", "revision": version})
                during = lab.state()
                self.assertFalse(during["actions"] or during["dev_url"] or during["dev_pending"])
            finally:
                release.set()
                lab.worker.join(15)
            failed = f.wait("FAILED")
        self.assertEqual(failed["revision"], version + 1)
        if fault == "partial":
            switched.assert_not_called()
            self.assertEqual(len(writes), 2)  # first write, then verified restoration
            self.assertEqual(failed["actions"], ["resume", "discard"])
            self.assertFalse(runtime.staged)
            self.assertEqual(f.action("resume")["diff"], second["diff"])
            f.check_value(second, 3)
        else:
            switched.assert_called_once()
            self.assertFalse(failed["actions"] or failed["dev_url"])
        self.assertTrue(task.path.is_dir())
        f.project.check()
        lab.close()

    def test_stop_rechecks_ownership_before_offering_resume_or_discard(self):
        for action in ("run", "undo"):
            for manifest in (False, True):
                with self.subTest(action=action, manifest=manifest):
                    self.check_stop_drift(action, manifest)

    def check_stop_drift(self, action, manifest):
        f, _, second = self.two_versions()
        if action == "run":
            f.propose("number:3", "number:4")
        task, runtime = f.lab.task, f.lab.runtime
        target = task.path / ("apps/shop/package-lock.json" if manifest else f.f.src)
        abort = runtime.abort_pending

        def drift_during_abort():
            self.assertTrue(runtime.staged)
            replacement = target.with_suffix(".tmp")
            replacement.write_text("external edit")
            replacement.replace(target)
            abort()

        prepare = runtime.prepare

        def stop_after_stage(*args):
            prepare(*args)
            f.action("stop")

        with (
            patch.object(runtime, "prepare", stop_after_stage),
            patch.object(runtime, "abort_pending", drift_during_abort),
            patch.object(task, "apply", wraps=task.apply) as apply,
        ):
            f.action(action)
            failed = f.wait("FAILED")
        apply.assert_not_called()
        self.assertFalse(runtime.staged)
        self.assertFalse(failed["actions"] or failed["dev_url"])
        self.assertEqual(failed["diff"], second["diff"])
        self.assertEqual(target.read_text(), "external edit")
        self.assertIn("number:3", (task.path / f.f.api).read_text())
        f.project.check()

    def test_joint_stop_after_staging_then_restore_both_sides(self):
        f, first, second = self.two_versions()
        runtime = f.lab.runtime
        prepare = runtime.prepare
        count = f.query.call_count
        staged, release = threading.Event(), threading.Event()

        def pause(changes, cancel):
            prepare(changes, cancel)
            staged.set()
            release.wait(10)

        with patch.object(runtime, "prepare", pause):
            pending = f.action("undo")
            try:
                self.assertEqual(pending["actions"], ["stop"])
                self.assertTrue(staged.wait(12))
                self.assertTrue(runtime.staged)
                for action in ("undo", "note", "commit", "discard"):
                    with self.assertRaises(LabError):
                        f.action(action)
                f.action("stop")
            finally:
                release.set()
            f.wait("CANCELLED")
        self.assertFalse(runtime.staged)
        resumed = f.action("resume")
        self.assertEqual(resumed["diff"], second["diff"])
        f.check_value(resumed, 3)
        with self.assertRaises(LabError):
            f.lab.action({"action": "undo", "revision": second["revision"]})
        f.action("undo")
        restored = f.wait("PREVIEW_ALIGN")
        self.assertIs(f.lab.runtime, runtime)
        for key in ("spec", "iteration", "diff", "branch", "worktree", "dev_url"):
            self.assertEqual(restored[key], first[key])
        self.assertEqual(f.query.call_count, count)
        self.assertEqual((f.lab.task.path / f.f.src).read_text(), "export default 1\n")
        self.assertIn("number:2", (f.lab.task.path / f.f.api).read_text())
        self.assertNotIn("undo", restored["actions"])
        f.check_value(restored, 2)
        f.project.check()
        f.action("discard")

    def test_unconfirmed_api_switch_freezes_instead_of_retrying(self):
        f, _, second = self.two_versions()
        original = project_vite._exchange

        def lose(proc, message, *args):
            reply = original(proc, message, *args)
            return b"unknown\n" if "publishApi" in message else reply

        with patch("project_vite._exchange", lose):
            f.action("undo")
            failed = f.wait("FAILED")
        self.assertEqual(failed["actions"], [])
        self.assertEqual(failed["dev_url"], "")
        self.assertEqual(failed["iteration"], second["iteration"])
        self.assertTrue(f.lab.task.path.is_dir())
        with self.assertRaises(LabError):
            f.action("undo")

    def test_drift_after_build_blocks_publication_and_preserves_manual_edits(self):
        f, _, second = self.two_versions()
        runtime = f.lab.runtime
        prepare = runtime.prepare
        target = f.lab.task.path / f.f.src

        def modify(changes, cancel):
            prepare(changes, cancel)
            target.write_text("manual edit")

        with patch.object(runtime, "prepare", modify):
            f.action("undo")
            failed = f.wait("FAILED")
        self.assertEqual(failed["actions"], [])
        self.assertEqual(failed["diff"], second["diff"])
        self.assertEqual(target.read_text(), "manual edit")
        self.assertIn("number:3", (f.lab.task.path / f.f.api).read_text())
        f.project.check()

    def test_changed_lock_freezes_and_close_cannot_retry_dependency_unlink(self):
        f, _, _ = self.two_versions()
        task = f.lab.task
        lock = task.path / "apps/shop/package-lock.json"
        lock.write_text("{}")
        f.action("undo")
        failed = f.wait("FAILED")
        self.assertEqual(failed["actions"], [])
        self.assertEqual(failed["dev_url"], "")
        with patch.object(task, "unlink_stack") as unlink:
            f.lab.close()
            unlink.assert_not_called()
        self.assertEqual(lock.read_text(), "{}")
        self.assertTrue((task.path.parent / "node_modules").is_symlink())
        self.assertIn("number:3", (task.path / f.f.api).read_text())

    def test_inventory_and_dependency_changes_refuse_undo_before_build(self):
        # Keep real git, stack verification and task writes. Skip Vite startup for each
        # invalid tree so a call to prepare is observable and a test failure.
        for mutation in ("added", "deleted", "renamed", "manifest", "deps", "index"):
            with self.subTest(mutation=mutation), patch("project.Vite", autospec=True) as vite:
                runtime = vite.return_value
                runtime.running = True
                runtime.url = "http://127.0.0.1:4242/"
                f, _, second = self.two_versions()
                runtime.prepare.reset_mock()
                task = f.lab.task
                view = task.path / f.f.src
                if mutation == "added":
                    (task.path / "new.txt").write_text("do not remove")
                elif mutation == "deleted":
                    view.unlink()
                elif mutation == "renamed":
                    view.rename(view.with_name("other.jsx"))
                elif mutation == "manifest":
                    (f.f.module / "package.json").write_text("{}")
                elif mutation == "deps":
                    f.f.deps.rename(f.f.deps.with_name("previous"))
                    f.f.deps.mkdir()
                else:
                    git(task.path, "add", "--", f.f.src)
                before = {p: p.read_bytes() for p in task.path.rglob("*") if p.is_file()}
                f.action("undo")
                failed = f.wait("FAILED")
                runtime.prepare.assert_not_called()
                self.assertEqual(failed["actions"], [])
                self.assertEqual(failed["diff"], second["diff"])
                self.assertEqual(
                    before, {p: p.read_bytes() for p in task.path.rglob("*") if p.is_file()}
                )
