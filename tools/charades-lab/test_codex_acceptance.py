"""No model, subscription, or real repository. Exercise the isolated acceptance boundary."""

import json
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch

import project_model
from provider import LabError


class RoutingTests(unittest.TestCase):
    def setUp(self):
        from codex_acceptance import LocalTrial
        self.local = LocalTrial()
        self.subscription = self.enterContext(patch("project_model.query"))
        self.addCleanup(self.subscription.assert_not_called)

    def turn(self, stage, revision):
        event = threading.Event()
        event.lab_provider = self.local
        event.lab_stage = stage
        event.lab_revision = revision
        return event

    def test_fixture_requires_a_matching_turn_stage_and_schema(self):
        turn = self.turn("SPEC_DRAFTING", 5)
        schema = project_model.SPEC_SCHEMA
        with self.assertRaises(LabError):
            self.local.query("", schema, turn)  # no card
        self.local.prepare(5, "Blue", "Green")
        with self.assertRaises(LabError):
            self.local.query("", schema, self.turn("SPEC_DRAFTING", 4))
        with self.assertRaises(LabError):
            self.local.query("", project_model.EDIT_SCHEMA, turn)
        turn.lab_stage = "EXECUTING"
        with self.assertRaises(LabError):
            self.local.query("", schema, turn)
        turn.lab_stage = "SPEC_DRAFTING"
        card, tokens = project_model.draft("index.html", "Update the title to Green", None, turn)
        self.assertIsNone(tokens)
        self.assertEqual(card["scope"], "index.html")
        self.assertEqual(card["question"], "")
        with self.assertRaises(LabError):
            self.local.query("", schema, turn)  # consumed

    def test_no_subscription_on_local_failure(self):
        turn = self.turn("EXECUTING", 9)
        with self.assertRaises(LabError):
            self.local.query("", project_model.EDIT_SCHEMA, turn)
        with self.assertRaises(LabError):
            project_model.draft("index.html", "Update the title", None, turn)
        with self.assertRaises(LabError):
            project_model.draft("index.html", "Update the title", None, turn, image=b"forbidden")


class BoundaryTests(unittest.TestCase):
    def test_local_schema_turn_is_tool_free_without_changing_input_or_schema(self):
        from codex_relay import model_request
        data = {"model": "charades-local", "stream": True, "input": [{"role": "user"}],
                "text": {"format": {"type": "json_schema", "schema": {"type": "object"}}}}
        extra = {"tools": [{"name": "message_user", "type": "namespace"}],
                 "tool_choice": "auto", "parallel_tool_calls": True}
        self.assertEqual(json.loads(model_request(data | extra)), data)
        self.assertEqual(json.loads(model_request(data)), data)
        for invalid in ({"tools": [{"name": "shell"}]}, {"tool_choice": "required"},
                        {"text": {}}, {"stream": False}, {"model": "other"}):
            with self.assertRaises(ValueError):
                model_request(data | extra | invalid)

    def test_relay_accepts_one_explicit_target(self):
        from codex_relay import admitted
        fields = {"Content-Length": "8", "Host": "127.0.0.1:9876", "X-Charades": "one"}
        def ok(path="/v1/responses", **overrides):
            return admitted(path, fields | overrides, "one", 9876)
        self.assertEqual(ok(), 8)
        for changes in (
            {"Authorization": "rejected"}, {"Host": "localhost:9876"}, {"Cookie": "denied"},
            {"X-Charades": "wrong"}, {"Content-Length": "0"}, {"Content-Length": "5000000"},
            {"Transfer-Encoding": "chunked"}, {"Content-Encoding": "gzip"},
        ):
            with self.subTest(changes=changes):
                self.assertIsNone(ok(**changes))
        self.assertIsNone(ok("/v1/responses?other=1"))

    def test_metadata_never_includes_generated_text_or_duplicates(self):
        from codex_relay import observation
        usage = {"input_tokens": 3, "output_tokens": 2}
        event = {"type": "response.completed",
                 "response": {"id": "r", "usage": usage, "output": ["private"]}}
        reduced = observation(json.dumps(event).encode())
        self.assertEqual(reduced["response"], {"id": "r", "usage": usage})
        with self.assertRaises(ValueError):
            observation(b'{"type":"response.completed","response":{},"response":{}}')

    def test_unsupported_platform_blocks_before_any_process(self):
        from codex_isolation import preflight
        with patch("sys.platform", "other"), patch("subprocess.Popen") as popen:
            with self.assertRaises(LabError):
                preflight()
            popen.assert_not_called()

class ReceiptTests(unittest.TestCase):
    def test_unsafe_cli_count_is_not_a_total(self):
        from spoken import json_receipt
        usage = {"input_tokens": 1, "output_tokens": 1 << 53}
        events = [
            {"type": "turn.started"},
            {"type": "item.completed", "item": {"type": "agent_message", "text": "{}"}},
            {"type": "turn.completed", "usage": usage},
        ]
        _, tokens = json_receipt(0, "\n".join(map(json.dumps, events)), "")
        self.assertIsNone(tokens)


class LocalStopTests(unittest.TestCase):
    def test_stop_reaches_model_while_cli_still_running(self):
        from codex_local import LocalCall
        from execution import Execution
        from provider import Cancelled
        turn = Execution(local=True)
        call = LocalCall(turn)
        exited = threading.Event()

        def serve(*_):
            turn.begin("model")
            call.groups["model"] = subprocess.Popen(
                [sys.executable, "-I", "-S", "-B", "-c", "import time; time.sleep(6)"],
                start_new_session=True,
            )

        def delayed_cli(*_, **__):
            turn.set()
            try:
                call.groups["model"].wait(timeout=1.5)
                exited.set()
            except subprocess.TimeoutExpired:
                pass
            raise Cancelled()

        with patch.object(call, "_start_model", serve), patch.object(call, "_start_relay"), \
                patch("codex_local.run_cli", delayed_cli), self.assertRaises(Cancelled):
            call.run("synthetic", project_model.EDIT_SCHEMA)
        self.assertTrue(exited.is_set())
        self.assertFalse(turn.uncertain)
