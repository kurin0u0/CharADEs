"""No model, subscription, or real repository. Exercise the isolated acceptance boundary."""

import io
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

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

    def test_lost_binding_does_not_select_subscription(self):
        from execution import Execution
        turn = Execution(local=True)
        with self.assertRaises(LabError):
            project_model._query("example", project_model.EDIT_SCHEMA, turn)
        event = self.turn("SPEC_DRAFTING", 5)
        del event.lab_provider
        with self.assertRaises(LabError):
            project_model._query("example", project_model.SPEC_SCHEMA, event)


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

    def test_unavailable_model_blocks_before_launch(self):
        import codex_isolation as iso
        with patch("sys.platform", "darwin"), patch.object(iso.os, "access", return_value=True), \
                patch.object(iso, "verify", side_effect=ValueError), patch("subprocess.Popen") as popen:
            with self.assertRaises(LabError):
                iso.preflight()
            popen.assert_not_called()

    def test_no_redirect_retry_or_untrusted_stream(self):
        from codex_relay import Handler
        body = json.dumps({"model": "charades-local", "input": [], "stream": True,
                           "text": {"format": {"type": "json_schema", "schema": {}}}}).encode()
        for status, mime in [(302, "text/event-stream"), (200, "text/html"), (504, "text/plain")]:
            handler = Handler.__new__(Handler)
            handler.rfile = io.BytesIO(body)
            handler.server = SimpleNamespace(capability="one", port=43210, path="synthetic.sock")
            handler.headers = {"Host": "127.0.0.1:43210", "X-Charades": "one",
                               "Content-Length": str(len(body))}
            handler.path = "/v1/responses"
            handler.send_error = Mock()
            with patch("codex_relay.notify") as notify, patch("codex_relay.socket.socket") as sock, \
                    patch("codex_relay.http.client.HTTPConnection") as http, \
                    patch("codex_relay.sys.stdin", SimpleNamespace(buffer=io.BytesIO(b"1"))):
                upstream = http.return_value.getresponse.return_value.__enter__.return_value
                upstream.status = status
                upstream.headers.get_content_type.return_value = mime
                Handler.do_POST(handler)
            handler.send_error.assert_called_once_with(502)
            sock.return_value.__enter__.return_value.connect.assert_called_once_with("synthetic.sock")
            http.return_value.request.assert_called_once()
            self.assertNotIn("X-Charades", str(http.return_value.request.call_args))
            self.assertEqual([c.args[0] for c in notify.call_args_list], ["admit", "status"])

    def test_truncated_transport_cannot_mark_a_request_complete(self):
        from codex_relay import Handler
        for raw, remaining in ((b'data: [DONE]\n\n', 20), (b'data: [DONE]\n \n', 0)):
            with self.subTest(remaining=remaining), patch("codex_relay.notify") as notify:
                upstream = io.BytesIO(raw)
                upstream.length = remaining
                client = SimpleNamespace(wfile=io.BytesIO())
                if remaining:
                    with self.assertRaises(ValueError):
                        Handler.forward(client, upstream)
                else:
                    Handler.forward(client, upstream)
                    notify.assert_not_called()
                self.assertNotIn("end", [c.args[0] for c in notify.call_args_list])

    def test_relay_to_reader_requires_one_consistent_response_even_without_usage(self):
        from codex_local import LocalCall
        from codex_relay import Handler
        from execution import Execution
        start = {"type": "response.created", "response": {"id": "r", "status": "in_progress"}}
        part = {"type": "response.output_text.delta", "item_id": "item", "delta": "private"}
        end = {"type": "response.completed", "response_id": "r", "response": {
            "id": "r", "status": "completed", "error": None, "incomplete_details": None}}
        counts = {"input_tokens": 10, "output_tokens": 5}
        measured = end | {"response": end["response"] | {"usage": counts}}
        for middle, tail, valid in (
            (part, [measured], True),
            (part, [end], True), (dict(part, response_id="r"), [end], True),
            (dict(part, response_id="foreign"), [end], False),
            (dict(part, response={"id": "foreign"}), [end], False),
            (part, [end, end], False), (part, [], False),
        ):
            with self.subTest(middle=middle, tail=tail):
                data = b"".join(b"data: " + json.dumps(event).encode() + b"\n\n"
                                for event in [start, middle, *tail])
                upstream = io.BytesIO(data)
                upstream.length = 0
                control = io.StringIO()
                client = io.BytesIO()
                with patch("codex_relay.sys.stdout", control):
                    Handler.forward(SimpleNamespace(wfile=client), upstream)
                self.assertEqual(client.getvalue(), data)
                self.assertNotIn("private", control.getvalue())
                turn = Execution(local=True)
                call = LocalCall(turn)
                call.request = turn.request()
                pipe = io.BytesIO(control.getvalue().encode())
                call._consume(SimpleNamespace(stdout=pipe, stdin=io.BytesIO()))
                self.assertEqual(call.ended, valid)
                if not call.ended:
                    call.request.close(complete=False)
                expected = counts if tail == [measured] else None
                self.assertEqual(call.request.complete, expected is not None)
                self.assertEqual(turn.report()["request_tokens"], [expected])
                known = middle in (part, dict(part, response_id="r"))
                self.assertEqual(call.delta.is_set(), known)
                if not known:
                    self.assertEqual(call.request.error, "invalid_stream")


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
    def test_local_group_exit_error_is_terminal_before_supervisor_returns(self):
        from codex_local import LocalCall
        from execution import Execution
        from provider import ExitUnconfirmed
        for name in ("model", "relay"):
            turn = Execution(local=True)
            call = LocalCall(turn)
            turn.begin(name)
            turn.set()
            proc = Mock(pid=1234)
            proc.poll.return_value = 0
            with patch("provider.os.killpg", side_effect=PermissionError), self.assertRaises(ExitUnconfirmed):
                call._stop_group(name, proc)
            turn.finish(name)
            self.assertTrue(turn.uncertain)
            self.assertIsNone(turn.resources[name]["exited_ns"])

    def test_relay_delay_does_not_delay_model_stop(self):
        from codex_local import LocalCall
        from execution import Execution
        from provider import ExitUnconfirmed
        turn = Execution(local=True)
        call = LocalCall(turn)
        signalled = threading.Event()
        observed = []
        for role in ("model", "relay"):
            turn.begin(role)
            proc = call.groups[role] = Mock()
            proc.poll.return_value = None

        def stop(proc, *, execution, name):
            if name == "relay":
                observed.append(signalled.wait(1))
                raise ExitUnconfirmed("delayed")
            signalled.set()

        turn.set()
        with patch("codex_local.stop_process", stop), self.assertRaises(ExitUnconfirmed):
            call._retire()
        self.assertTrue(turn.uncertain)
        self.assertTrue(turn.resources["model"]["confirmed"])
        self.assertEqual(observed, [True])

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

        root = self.enterContext(tempfile.TemporaryDirectory())
        with patch("codex_local.tempfile.mkdtemp", return_value=root), \
                patch.object(call, "_start_model", serve), patch.object(call, "_start_relay"), \
                patch("codex_local.run_cli", delayed_cli), self.assertRaises(Cancelled):
            call.run("synthetic", project_model.EDIT_SCHEMA)
        self.assertTrue(exited.is_set())
        self.assertFalse(turn.uncertain)
