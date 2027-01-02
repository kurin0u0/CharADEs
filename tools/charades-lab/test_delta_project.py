"""Project-side red cases for #111. HTTP race coverage is separate."""

import unittest
from contextlib import nullcontext
from unittest.mock import patch

from delta_fixture import API, JSX, card, form, published
from delta_project import DeltaConflict, adopt, propose, snapshot
from project_git import git
from provider import LabError


class ProjectDeltaTests(unittest.TestCase):
    def test_propose_requires_the_whole_original_template(self):
        from dataclasses import replace

        with published() as lab, lab.lock:
            ctx = snapshot(lab)
            for change in (dict(question="要运行吗？"), dict(acceptance="额外动作。" + card()["acceptance"])):
                with self.subTest(key=tuple(change)), self.assertRaises(DeltaConflict):
                    other = replace(ctx, applied=tuple((card() | change).items()))
                    propose(other, "length", "deep_blue")

    def test_j1_two_edits_ignore_history_and_adoption_is_not_approval(self):
        with published() as lab, lab.lock:
            before = lab.state()
            lab.previous = dict(card(20), behavior="重名提示文字为深绿色。")
            context = snapshot(lab)
            expected = card()
            for field in ("behavior", "acceptance"):
                expected[field] = expected[field].replace("超长提示文字为红色。", "超长提示文字为深蓝色。")
            draft = propose(context, "length", "deep_blue")
            self.assertEqual(draft, expected)
            self.assertEqual(lab.applied, card())
            self.assertEqual(lab.revision, before["revision"])
            for target, color in (("both", "deep_blue"), ("length", "red"), ("duplicate", "green")):
                with self.assertRaises(DeltaConflict):
                    propose(context, target, color)
            for tamper in (dict(draft, scope=JSX), dict(draft, goal="确认运行"), card(),
                           dict(draft, behavior=card()["behavior"])):
                with self.assertRaises(DeltaConflict):
                    adopt(lab, context, tamper, "length", "deep_blue", nullcontext)
                self.assertEqual(lab.revision, before["revision"])
            snapshot(lab, context)
            adopt(lab, context, draft, "length", "deep_blue", nullcontext)
            draft.clear()
            state = lab.state()
            self.assertEqual(state["spec"], expected)
            self.assertEqual(state["previous"], card())
            self.assertIsNot(lab.previous, lab.applied)
            self.assertEqual(state["revision"], before["revision"] + 1)
            self.assertEqual(state["phase"], "AWAITING_APPROVAL")
            self.assertEqual(state["transcript"], "")
            self.assertNotIn("run", state["actions"])
            self.assertNotIn("commit", state["actions"])
            self.assertIn("resume", state["actions"])
            for key in ("iteration", "selected", "branch", "base", "diff", "dev_url"):
                self.assertEqual(state[key], before[key])
            self.assertEqual(lab.provider.calls, ["SPEC_DRAFTING", "EXECUTING"])
            self.assertEqual(git(lab.project.root, "status", "--porcelain"), b"")
            lab.action(dict(action="resume", revision=lab.revision))
            self.assertEqual(lab.spec, card())
            self.assertEqual(lab.phase, "PREVIEW_ALIGN")
            with self.assertRaises(DeltaConflict):
                snapshot(lab, context)
            self.assertFalse(lab.keep)

    def unsupported(self, **kwargs):
        with published(**kwargs) as lab, lab.lock:
            before = lab.state()
            with self.assertRaisesRegex(DeltaConflict, "当前项目不符合预览反馈范围"):
                snapshot(lab)
            self.assertFalse(lab.keep)
            self.assertTrue(lab.task.can_discard)
            self.assertEqual(lab.state(), before)

    def test_j2_literal_must_be_on_added_line(self):
        # Same final JSX, same number of changed files, only the provenance differs.
        for original in ("任务名称过长", "任务名称已存在", "const maxLength = 10;"):
            with self.subTest(original=original):
                baseline = form(20 if original != "const maxLength = 10;" else 10)
                if original != "任务名称过长":
                    baseline = baseline.replace("任务名称过长", "名称超限")
                if original != "任务名称已存在":
                    baseline = baseline.replace("任务名称已存在", "名称重复")
                self.unsupported(baseline=baseline)

    def test_j2_deleted_comment_or_duplicate_is_not_an_added_alert(self):
        text = "任务名称已存在"
        alternate = form().replace(text, "名称重复")
        self.unsupported(baseline=form(), source=alternate)
        for source in (
            alternate + "// " + text + "\n",
            alternate + f'const label = "{text}";\n',
            form() + f'const label = "{text}";\n',
            form().replace(text, '{"' + text + '"}'),
            form().replace('role="alert"', 'role="note"', 1),
            form().replace("<form ", "<aside ").replace("</form>", "</aside>"),
            form().replace("notice ===", "other ==="),
            form().replace("function Form()", "function Form(maxLength)"),
            form().replace("notice.length > maxLength", "notice.length > 20"),
            form().replace("const maxLength = 10;", "const maxLength = Number(10);"),
            form() + "const maxLength = 20;\n",
            form() + "const broken = ;\n",
        ):
            with self.subTest(source=source):
                self.unsupported(source=source)

    def test_j3_valid_but_unsupported_initial_context(self):
        self.unsupported(applied=card(20))
        self.unsupported(source=form(20))
        self.unsupported(applied=dict(card(), non_goals="只保留一条提示。"))
        self.unsupported(applied=dict(card(), behavior=card()["behavior"] + "超长提示文字为红色。"))
        self.unsupported(api_change=True)

    def test_j4_older_candidate_cannot_support_missing_cumulative_evidence(self):
        with published(baseline=form().replace("任务名称过长", "名称超限")) as lab, lab.lock:
            candidate = dict(diff="+" + form().replace("\n", "\n+"))
            with patch.object(lab, "proposal", ({}, {}, candidate)), self.assertRaises(DeltaConflict):
                snapshot(lab)
            self.assertFalse(lab.keep)

    def assert_frozen(self, lab, context=None):
        before = lab.revision
        with self.assertRaises(DeltaConflict):
            snapshot(lab, context)
        self.assertTrue(lab.keep)
        self.assertFalse(lab.task.can_discard)
        self.assertEqual(lab.phase, "FAILED")
        self.assertEqual(lab.revision, before + 1)
        self.assertFalse(lab.state()["dev_url"])
        self.assertTrue(lab.task.path.is_dir())
        self.assertEqual(lab.state()["actions"], [])
        for name in ("listen", "commit", "discard", "approve", "resume"):
            with self.assertRaises(LabError):
                lab.action(dict(action=name, revision=lab.revision))
        with self.assertRaises(DeltaConflict):
            snapshot(lab)
        self.assertEqual(lab.revision, before + 1)

    def test_j3_j4_same_version_drift_is_not_unsupported(self):
        for change in ("alias", "selection", "content", "record"):
            with self.subTest(change=change), published() as lab, lab.lock:
                context = snapshot(lab)
                if change == "alias":
                    # Published spec and applied can be the very same dictionary.
                    lab.applied.update(card(20))
                    self.assertEqual(dict(context.applied), card())
                if change == "selection":
                    lab.selected.reverse()
                if change == "content":
                    (lab.task.path / JSX).write_text(form(20), encoding="utf-8")
                if change == "record":
                    lab.task.preview = lab.diff + "\n"
                self.assert_frozen(lab, context)

    def test_g4_initial_git_failures_freeze_even_before_a_snapshot(self):
        for change in ("raise", "wrong-source", "source-root", "task", "index"):
            with self.subTest(change=change), published() as lab, lab.lock:
                if change == "raise":
                    def fail():
                        lab.task.can_discard = False
                        raise OSError("injected")
                    with patch.object(lab.task, "current", side_effect=fail):
                        self.assert_frozen(lab)
                elif change == "wrong-source":
                    wrong = lab.task.current() | {JSX: form(20)}
                    with patch.object(lab, "_current", return_value=wrong):
                        self.assert_frozen(lab)
                else:
                    target = {"source-root": lab.project.root / API, "task": lab.task.path / API,
                              "index": lab.task.index}[change]
                    original = target.read_bytes()
                    target.write_bytes(original + b"\n")
                    self.assert_frozen(lab)
                    target.write_bytes(original)
                    self.assertFalse(lab.state()["actions"])

    def test_g4_unknown_exit_preserves_task_and_cannot_retry_retirement(self):
        with published() as lab, lab.lock:
            runtime = lab.runtime
            runtime.exit_unconfirmed = True
            with patch.object(runtime, "close", wraps=runtime.close) as close:
                lab.task.preview = ""
                self.assert_frozen(lab)
                self.assertLessEqual(close.call_count, 1)
                self.assertIs(lab.runtime, runtime)

    def test_nonlocal_or_busy_project_never_enters_verification(self):
        with published() as lab, lab.lock, patch.object(lab, "_current") as current:
            for field, value in (("realtime", "openai"), ("decoding", True), ("_publishing", True)):
                with self.subTest(field=field), patch.object(lab, field, value), self.assertRaises(DeltaConflict):
                    snapshot(lab)
            current.assert_not_called()
            self.assertFalse(lab.keep)

    def test_old_publication_cannot_follow_same_url_or_new_task(self):
        with published() as lab, lab.lock:
            context = snapshot(lab)
            lab.runtime.generation += 1
            with self.assertRaises(DeltaConflict):
                snapshot(lab, context)
            self.assertFalse(lab.keep)
        with published() as replacement, replacement.lock:
            with self.assertRaises(DeltaConflict):
                snapshot(replacement, context)
            self.assertFalse(replacement.keep)
            self.assertTrue(replacement.task.can_discard)
