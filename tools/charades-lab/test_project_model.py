"""Synthetic transcripts and source only. Never launch Codex."""

import json
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import project_model as model
import spoken
from provider import LabError
from spoken import json_receipt

FILE = "src/card.js"
FIELDS = {
    "goal": "显示耗时",
    "behavior": "用秒，保留一位小数",
    "non_goals": "不改颜色",
    "acceptance": "1200ms 显示 1.2 秒",
    "question": "",
}
SPEC = dict(FIELDS, scope=FILE)
USAGE = {"input_tokens": 120, "output_tokens": 64}


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.cancel = threading.Event()
        self.query = self.enterContext(patch("project_model.query", return_value=(FIELDS, USAGE)))

    def test_draft_revises_only_the_bound_card(self):
        old = dict(SPEC, behavior="", question="保留几位？")
        card, usage = model.draft(FILE, "  保留一位小数  ", old, self.cancel)
        self.assertEqual((card, usage), (SPEC, USAGE))
        self.assertEqual(old["question"], "保留几位？")
        self.query.assert_called_once()
        prompt, schema, cancel = self.query.call_args.args
        self.assertIs(cancel, self.cancel)
        self.assertIn("保留几位？", prompt)
        self.assertIn("保留一位小数", prompt)
        self.assertEqual(set(schema["required"]), set(FIELDS))
        self.assertNotIn("scope", schema["properties"])

    def test_invalid_inputs_do_not_dispatch(self):
        for text, previous in [
            ("  ", None),
            ("文" * 501, None),
            ("重说", dict(SPEC, scope="else.js")),
            ("重说", dict(SPEC, extra="raw")),
            ("重说", "bad"),
        ]:
            with self.subTest(text=text), self.assertRaises(LabError):
                model.draft(FILE, text, previous, self.cancel)
        for source in ["", "x\x00", "界" * 22000]:
            with self.assertRaises(LabError):
                model.edit(SPEC, source, self.cancel)
        for path in ["../card.js", "/card.js", "src/secret.py", "node_modules/card.js", "x" * 181]:
            with self.assertRaises(LabError):
                model.draft(path, "显示耗时", None, self.cancel)
        self.query.assert_not_called()

    def test_question_or_bare_confirmation_never_approves(self):
        for text in ("确认。", "确认并提交", "优化一下"):
            card, _ = model.draft(FILE, text, SPEC, self.cancel)
            self.assertTrue(card["question"])
            with self.assertRaises(LabError):
                model.validate_spec(card, FILE)
        self.query.return_value = dict(FIELDS, question="用哪个单位？", acceptance=""), None
        card, _ = model.draft(FILE, "把记录里的时间改一改", None, self.cancel)
        self.assertEqual(card["question"], "用哪个单位？")
        with self.assertRaises(LabError):
            model.edit(card, "const x = 1;", self.cancel)

    def test_card_shape_and_scope_are_local(self):
        self.assertIsNone(model.validate_spec(SPEC, FILE))
        for bad in [
            SPEC,
            {},
            dict(FIELDS, behavior=1),
            dict(FIELDS, extra="command"),
            dict(FIELDS, acceptance="  "),
            dict(FIELDS, goal="x" * 601),
            dict(FIELDS, goal="\ud800"),
        ]:
            self.query.return_value = bad, USAGE
            with self.assertRaises(LabError):
                model.draft(FILE, "显示耗时", None, self.cancel)
        with self.assertRaises(LabError):
            model.validate_spec(SPEC, "other.js")

    def test_edits_bind_to_original_text_in_any_order(self):
        edits = [{"old": "B", "new": "C"}, {"old": "A", "new": "B"}]
        self.query.return_value = {"edits": edits}, USAGE
        self.assertEqual(model.edit(SPEC, "AB\n", self.cancel), ("BC\n", USAGE))
        self.query.assert_called_once()

    def test_separate_payloads_preserve_utf8_and_crlf(self):
        card, _ = model.draft(FILE, "用秒显示", None, self.cancel)
        prompt = self.query.call_args.args[0]
        self.assertEqual(
            json.loads(prompt.split("\n")[-1]),
            {"file": FILE, "transcript": "用秒显示", "previous": None},
        )
        source = '// 计时\r\nconst label = "毫秒";\r\n'
        self.query.return_value = {"edits": [{"old": "毫秒", "new": "秒"}]}, None
        self.assertEqual(model.edit(card, source, self.cancel), (source.replace("毫秒", "秒"), None))
        prompt = self.query.call_args.args[0]
        self.assertEqual(json.loads(prompt.split("\n")[-1]), {"spec": card, "source": source})

    def test_unsafe_or_ambiguous_edits(self):
        first = {"old": "ab", "new": "X"}
        for edits in [
            [],
            [first] * 9,
            [first, first],
            [first, {"old": "bc", "new": "x"}],
            [{"old": "aa", "new": "x"}],
            [{"old": "", "new": "x"}],
            [{"old": "no", "new": "x"}],
            [{"old": "ab", "new": "ab"}],
            [{"old": "abc aaa", "new": ""}],
            [dict(first, new="\x00")],
            [dict(first, new="界" * 21845)],
            [dict(first, path="a")],
            [dict(first, new=None)],
            ["bad"],
        ]:
            self.query.return_value = {"edits": edits}, None
            with self.assertRaises(LabError):
                model.edit(SPEC, "abc aaa", self.cancel)

    def test_structured_receipt_rejects_duplicate_keys_and_tools(self):
        def reply(text, kind="agent_message"):
            return "\n".join(
                json.dumps(e)
                for e in (
                    {"type": "turn.started"},
                    {"type": "item.completed", "item": {"type": kind, "text": text}},
                    {"type": "turn.completed", "usage": USAGE},
                )
            )

        self.assertEqual(json_receipt(0, reply(json.dumps(FIELDS)), ""), (FIELDS, USAGE))
        for stream in [reply('{"edits":[{"old":"a","old":"b"}]}'), reply("{}", "command_execution")]:
            with self.assertRaises(LabError):
                json_receipt(0, stream, "")

    def test_query_checks_login_then_runs_one_restricted_turn(self):
        def cli(args, cwd, env, prompt, cancel, *rest, validate, timeout):
            self.assertIs(cancel, self.cancel)
            self.assertEqual(set(env), {"HOME", "PATH", "LC_ALL"})
            if args[1:] == ["login", "status"]:
                self.assertEqual((prompt, timeout), ("", 5))
                return validate(0, "", "Logged in using ChatGPT")
            self.assertEqual((prompt, timeout, args[-1]), ("draft data", 60, "-"))
            self.assertNotIn(prompt, args)
            self.assertEqual(args[args.index("--sandbox") + 1], "read-only")
            self.assertEqual(args[args.index("--web-search") + 1], "disabled")
            self.assertTrue(
                {"--no-read-memories", "--no-subagents", "--ignore-user-config"} <= set(args)
            )
            self.assertEqual(
                {args[i + 1] for i, arg in enumerate(args) if arg == "--disable"}, set(spoken.DISABLED)
            )
            schema = Path(args[args.index("--output-schema") + 1])
            self.assertEqual(schema.parent, cwd)
            self.assertEqual(json.loads(schema.read_text()), model.SPEC_SCHEMA)
            self.assertIs(validate, json_receipt)
            return FIELDS, USAGE

        with (
            patch("spoken.find_codex", return_value="fake"),
            patch("spoken.run_cli", side_effect=cli) as run,
        ):
            result = spoken.query("draft data", model.SPEC_SCHEMA, self.cancel)
            self.assertEqual(result, (FIELDS, USAGE))
            self.assertEqual(run.call_count, 2)


class MultiFileTests(unittest.TestCase):
    def setUp(self):
        self.cancel = threading.Event()
        self.query = self.enterContext(patch("project_model.query", return_value=(FIELDS, USAGE)))
        self.files = {"card.html": "<h1>Old</h1>\n", "ui.css": "h1 { color: red }\r\n"}
        self.scope = "\n".join(self.files)
        self.spec = dict(FIELDS, scope=self.scope)
        self.page = {"file": "card.html", "edits": [{"old": "Old", "new": "New"}]}
        self.style = {"file": "ui.css", "edits": [{"old": "red", "new": "blue"}]}

    def data(self):
        return json.loads(self.query.call_args.args[0].split("\n")[-1])

    def test_feedback_bound_to_preview_and_previous_card(self):
        spec, _ = model.draft(self.scope, "改成蓝色", None, self.cancel)
        self.assertEqual(spec, self.spec)
        self.assertEqual(
            self.data(), {"files": list(self.files), "transcript": "改成蓝色", "previous": None}
        )
        feedback = {"iteration": 1, "entry": "card.html", "spec": spec, "diff": "-red\n+blue"}
        revised = dict(spec, question="多深的蓝色？")
        model.draft(self.scope, "再深一点", revised, self.cancel, feedback=feedback)
        self.assertEqual(self.data()["feedback"], feedback)
        self.assertEqual(self.data()["previous"], revised)
        self.assertNotIn("<h1>", self.query.call_args.args[0])
        self.query.reset_mock()
        for bad in [
            dict(feedback, iteration=True),
            dict(feedback, diff=""),
            dict(feedback, frame="bytes"),
            dict(feedback, entry="other.html"),
            dict(feedback, spec=SPEC),
        ]:
            with self.assertRaises(LabError):
                model.draft(self.scope, "再改", spec, self.cancel, feedback=bad)
        self.query.assert_not_called()

    def test_scope_and_source_must_match_before_dispatch(self):
        for bad in [
            "a.js\na.js",
            "a.py\nb.py\nc.py\nd.py\ne.py",
            "a.html\nb.html",
            "\na.js",
            "a.js\n../b.js",
        ]:
            with self.assertRaises(LabError):
                model.draft(bad, "改成蓝色", None, self.cancel)
        for source in [
            "foo",
            {},
            {"card.html": "x"},
            {**self.files, "other.js": "x"},
            {**self.files, "ui.css": "a\x00"},
        ]:
            with self.assertRaises(LabError):
                model.edit(self.spec, source, self.cancel)
        self.query.assert_not_called()

    def test_multi_then_subset_replacements_on_current_version(self):
        self.query.return_value = {"changes": [self.style, self.page]}, USAGE
        changes, usage = model.edit(self.spec, self.files, self.cancel)
        self.assertEqual(self.data()["source"], self.files)
        self.assertEqual(usage, USAGE)
        self.assertEqual(changes, {"card.html": "<h1>New</h1>\n", "ui.css": "h1 { color: blue }\r\n"})
        self.query.return_value = (
            {"changes": [{"file": "ui.css", "edits": [{"old": "blue", "new": "navy"}]}]},
            None,
        )
        updated, _ = model.edit(self.spec, changes, self.cancel)
        self.assertEqual(updated, {"ui.css": "h1 { color: navy }\r\n"})
        self.assertEqual(self.data()["source"], changes)

    def test_bad_second_file_rejects_the_entire_reply(self):
        for bad in [
            self.page,
            dict(self.style, edits=[]),
            dict(self.style, file="unknown.js"),
            dict(self.style, file=[]),
            dict(self.style, extra=True),
            dict(self.style, edits=self.page["edits"]),
        ]:
            self.query.return_value = {"changes": [self.page, bad]}, None
            with self.assertRaises(LabError):
                model.edit(self.spec, self.files, self.cancel)
            self.assertIn("Old", self.files["card.html"])
