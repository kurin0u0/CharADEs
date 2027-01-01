"""E3, E6 and E7. No CLI, subscription, model or project dependencies."""

import json
import os
import select
import signal
import subprocess
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import provider
from codex_relay import observation
from execution import Execution, valid_tokens
from spoken import json_receipt
from test_provider import END, START, command, stream


def counts(n=10, m=5):
    return {"input_tokens": n, "output_tokens": m}


def frame(kind, rid, usage=None):
    response = {"id": rid}
    if usage is not None:
        response["usage"] = usage
    event = {"type": kind, "response": response}
    return f"event: {kind}\r\ndata: {json.dumps(event)}\r\n\r\n".encode()


def opening(rid):
    return frame("response.created", rid)


def closing(rid, usage):
    return frame("response.completed", rid, usage)


def request(e, rid, usage, *, extra=b"", complete=True):
    req = e.request()
    for byte in opening(rid) + closing(rid, usage) + extra:
        req.feed(bytes([byte]))
    req.close(complete=complete)
    return req


def launch(e, code, *, prompt="", validate=None, timeout=4):
    return provider.run_cli([sys.executable, "-I", "-c", code], None, {}, prompt, e,
                            threading.Event(), None, validate=validate, timeout=timeout)


def output(e, data, *, code=0, stderr=""):
    return launch(e, f"import sys; sys.stdout.write({data!r}); sys.stderr.write({stderr!r}); "
                     f"sys.exit({code})")


def receipt(usage):
    return stream(START, command(), dict(END, usage=usage))


class AccountingTests(unittest.TestCase):
    def test_cli_delivery_and_accounting_reject_the_same_broken_events(self):
        message = {"type": "item.completed", "item": {"type": "agent_message", "text": "{}"}}
        thread = {"type": "thread.started", "thread_id": "thread"}
        start = dict(START, turn_id="turn")
        end = dict(END, usage=counts(), turn_id="turn", thread_id="thread")
        terminal = stream(end)
        broken = [
            terminal.replace('"input_tokens": 10', '"input_tokens": ' + value)
            for value in ("NaN", "Infinity", "-Infinity", "1e999", '1, "input_tokens": 10')
        ] + [terminal + "\n", terminal.replace('"type":', '"type": "turn.failed", "type":')]
        for fields in (
            {"status": "failed"}, {"status": "incomplete"}, {"error": {}},
            {"incomplete_details": {}}, {"incomplete": True}, {"turn_id": "other"},
            {"thread_id": "other"}, {"turn": {"id": "other"}}, {"turn": {"error": {}}},
        ):
            broken.append(stream(end | fields))
        for item, validate in ((message, lambda raw: json_receipt(0, raw, "")),
                               (command(), lambda raw: provider.verify_turn(0, raw))):
            prefix = stream(thread, start, item)
            for index, bad in enumerate(broken + [stream({"type": "unknown"}, end)]):
                with self.subTest(item=item["item"]["type"], case=index):
                    data = prefix + bad
                    e = Execution(local=True)
                    request(e, "r", counts())
                    e.observe_cli(data.encode(), natural=True)
                    with self.assertRaises(provider.LabError):
                        validate(data)
                    self.assertIsNone(e.seal())
                    self.assertEqual(e.report()["request_tokens"], [counts()])
            good = prefix + stream(dict(end, status="completed", error=None, incomplete_details=None))
            validate(good)
            e = Execution(local=True)
            request(e, "r", counts())
            e.observe_cli(good.encode(), natural=True)
            self.assertEqual(e.seal(), counts())

    def test_missing_usage_is_not_a_broken_receipt(self):
        item = {"type": "item.completed", "item": {"type": "agent_message", "text": '{"note":"NaN"}'}}
        for usage, expected in ((None, None), (counts(True), None), (counts(1.5), None),
                                (counts(2**53), None), (counts(0, 0), counts(0, 0))):
            with self.subTest(usage=usage):
                end = END if usage is None else dict(END, usage=usage)
                data = stream(START, item, end)
                self.assertEqual(json_receipt(0, data, ""), ({"note": "NaN"}, expected))
                e = Execution(local=True)
                req = e.request()
                response = dict(id="r", status="completed", error=None, incomplete_details=None,
                                usage=usage, temperature=0.25)
                event = {"type": "response.completed", "response": response}
                reduced = observation(json.dumps(event).encode())
                req.feed(opening("r") + b"data: " + json.dumps(reduced).encode() + b"\n\n")
                req.close()
                e.observe_cli(data.encode(), natural=True)
                self.assertEqual(e.seal(), expected)
                self.assertEqual(e.report()["request_tokens"], [expected])
                self.assertEqual(e.report()["cli_tokens"], expected)

    def test_payload_syntax_failure_preserves_separately_proven_usage(self):
        for text in ('{"n":NaN}', '{"n":Infinity}', '{"n":-Infinity}', '{"n":1e999}', '{"n":1,"n":2}'):
            with self.subTest(text=text):
                item = {"type": "item.completed", "item": {"type": "agent_message", "text": text}}
                raw = stream(START, item, dict(END, usage=counts()))
                e = Execution(local=True)
                request(e, "a", counts())
                e.observe_cli(raw.encode(), natural=True)
                with self.assertRaises(provider.LabError):
                    json_receipt(0, raw, "")
                self.assertEqual(e.seal(), counts())

    def test_response_must_be_consistent_before_and_after_projection(self):
        response = {"id": "a", "usage": counts()}
        end = {"type": "response.completed", "response": response}
        broken = []
        for fields in ({"status": "failed"}, {"status": "cancelled"}, {"status": "in_progress"},
                       {"status": "incomplete"}, {"error": {}}, {"incomplete_details": {}},
                       {"incomplete": True}, {"response_id": "other"}):
            broken.extend([end | fields, end | {"response": response | fields}])
        frames = [json.dumps(event).encode() for event in broken]
        frames.append(json.dumps(end).encode().replace(b'"usage": {', b'"usage": {"total_tokens": NaN,'))
        for value in (b"NaN", b"Infinity", b"-Infinity", b"1e999", b'0,"extra":1'):
            frames.append(b'{"extra":' + value + b',' + json.dumps(end).encode()[1:])
        for index, raw in enumerate(frames):
            with self.subTest(case=index):
                e = Execution(local=True)
                req = e.request()
                req.feed(opening("a") + b"data: " + raw + b"\n\n")
                req.close()
                e.observe_cli(receipt(counts()).encode(), natural=True)
                self.assertIsNone(e.seal())
                self.assertEqual(e.report()["request_tokens"], [None])
                with self.assertRaises(ValueError):
                    observation(raw)

    def test_completed_response_with_failed_status_is_not_a_total(self):
        e = Execution(local=True)
        req = e.request()
        req.feed(opening("a") + closing("a", counts()).replace(
            b'"id": "a"', b'"id": "a", "status": "failed"'))
        req.close()
        self.assertEqual(output(e, receipt(counts())), counts())
        self.assertIsNone(e.seal())
        report = e.report()
        self.assertEqual(report["cli_tokens"], counts())
        self.assertEqual(report["request_tokens"], [None])
        self.assertEqual(report["requests_complete"], 0)

    def test_pair_is_bounded_and_filters_details(self):
        for key in counts():
            for value in (None, -1, True, 0.5, "5", 2**53):
                self.assertIsNone(valid_tokens(counts() | {key: value}))
            self.assertIsNone(valid_tokens({key: 1}))
        self.assertIsNone(valid_tokens([]))
        pair = counts(2**53 - 1, 0)
        self.assertEqual(valid_tokens(dict(pair, cached_input_tokens=5)), pair)

    def test_equal_requests_are_distinct_and_not_added_to_cli(self):
        for n in (0, 10):
            e = Execution(local=True)
            for rid in ("private-a", "private-b"):
                request(e, rid, counts(n, n), extra=b"data: [DONE]\n\n")
            total = counts(2 * n, 2 * n)
            self.assertEqual(output(e, receipt(total)), total)
            self.assertEqual(e.seal(), total)
            report = e.report()
            self.assertEqual(report["requests_complete"], 2)
            self.assertEqual(report["request_tokens"], [counts(n, n)] * 2)
            self.assertNotIn("private-", json.dumps(report))
            report["tokens"]["input_tokens"] = 42
            self.assertEqual(e.seal(), total)

    def test_done_cannot_hide_a_failed_sse_event(self):
        e = Execution(local=True)
        req = request(e, "a", counts(), extra=b"event: response.failed\ndata: [DONE]\n\n")
        e.observe_cli(receipt(counts()).encode(), natural=True)
        self.assertIsNone(e.seal())
        self.assertFalse(req.successful)
        self.assertEqual(e.report()["request_tokens"], [counts()])

    def test_duplicate_terminals_never_make_a_total(self):
        for where in ("cli", "sse"):
            for conflict in (False, True):
                with self.subTest(where=where, conflict=conflict):
                    e = Execution(local=True)
                    second = counts(12) if conflict else counts()
                    extra = closing("a", second) if where == "sse" else b""
                    request(e, "a", counts(), extra=extra)
                    request(e, "b", counts())
                    total = counts(20, 10)
                    data = receipt(total)
                    if where == "cli":
                        duplicate = counts(22, 10) if conflict else total
                        with self.assertRaises(provider.LabError):
                            output(e, data + stream(dict(END, usage=duplicate)))
                    else:
                        output(e, data)
                    self.assertIsNone(e.seal(total))
                    report = e.report()
                    expected_cli = None if conflict and where == "cli" else total
                    expected_a = None if conflict and where == "sse" else counts()
                    self.assertEqual(report["cli_tokens"], expected_cli)
                    self.assertEqual(report["request_tokens"], [expected_a, counts()])

    def test_missing_mismatched_truncated_foreign_and_invalid_request(self):
        good = closing("b", counts())
        bad_key = good.replace(b'"output_tokens": 5', b'"output_tokens": 2, "output_tokens": 5')
        for second in (
            b"", good, opening("b"), opening("b") + good[:-2],
            opening("b") + good + b"data: {", opening("b") + bad_key,
            opening("b") + closing("c", counts()), opening("b") + closing("b", counts(11)),
            opening("a") + closing("a", counts()), opening("b") + closing("b", counts(True)),
            opening("b") + closing("b", counts(-1)), opening("b") + closing("b", counts(2**53)),
            opening("b") + closing("b", {"output_tokens": 5}),
        ):
            with self.subTest(index=len(second)):
                e = Execution(local=True)
                request(e, "a", counts())
                b = e.request()
                b.feed(second)
                b.close()
                output(e, receipt(counts(20, 10)))
                self.assertIsNone(e.seal())
                self.assertEqual(e.report()["request_tokens"][0], counts())
        for reason in ("overflow", "truncated", "no-request"):
            with self.subTest(reason=reason):
                e = Execution(local=True)
                if reason == "overflow":
                    request(e, "a", counts(2**53 - 1))
                    request(e, "b", counts(1))
                elif reason == "truncated":
                    request(e, "a", counts(), complete=False)
                output(e, receipt(counts()))
                self.assertIsNone(e.seal(counts()))

    def test_invalid_cli_frames_and_stderr_cannot_supply_usage(self):
        valid = receipt(counts())
        for data, code in (
            (valid, 1), (valid[:-4], 0), (valid + "{", 0),
            (stream(command(), START, dict(END, usage=counts())), 0),
            (valid.replace('"input_tokens":', '"input_tokens": 99, "input_tokens":'), 0),
            (stream(START, command(), END), 0),
            (stream(START, command(), dict(END, usage=counts(2**53))), 0),
        ):
            with self.subTest(code=code, length=len(data)):
                e = Execution()
                try:
                    output(e, data, code=code, stderr=valid)
                except provider.LabError:
                    pass
                self.assertIsNone(e.seal(counts()))
                self.assertIsNone(e.report()["request_tokens"])

    def test_stop_after_natural_exit_keeps_complete_usage_even_if_result_rejected(self):
        e = Execution()

        def reject(*_):
            e.set()
            raise provider.LabError("synthetic edit rejected")

        with self.assertRaises(provider.LabError):
            launch(e, f"print({receipt(counts())!r}, end='')", validate=reject)
        self.assertEqual(e.seal(), counts())
        self.assertIsNone(e.report()["cli_ms"])

    def test_failed_item_cannot_supply_total_even_after_successful_command(self):
        error = {"type": "item.completed", "item": {"type": "error"}}
        contradicted = [dict(command(), item=command()["item"] | fields)
                        for fields in ({"error": {}}, {"incomplete_details": {}})]
        for bad in (error, command(1), command(0, "failed"), command(False), command(0.0), *contradicted):
            with self.subTest(item=bad):
                e = Execution(local=True)
                request(e, "a", counts())
                with self.assertRaises(provider.LabError):
                    output(e, stream(START, bad, command(), dict(END, usage=counts())))
                self.assertIsNone(e.seal(counts()))
                self.assertEqual(e.report()["cli_tokens"], counts())
        warning = {"type": "item.completed", "item": {"type": "error", "severity": "warning"}}
        e = Execution()
        output(e, stream(START, warning, command(), dict(END, usage=counts())))
        self.assertEqual(e.seal(), counts())

    def test_started_items_must_finish_with_their_own_id_and_kind(self):
        pending = {"type": "item.started", "item": {
            "id": "tool", "type": "command_execution", "status": "in_progress"}}
        update = dict(pending, type="item.updated")
        finished = command()
        finished["item"]["id"] = "tool"
        other = dict(finished, item=finished["item"] | {"id": "other"})
        message = {"type": "item.completed", "item": {"id": "m", "type": "agent_message", "text": "{}"}}
        wrong = dict(message, item=message["item"] | {"id": "tool"})
        for items, valid in (
            ([message, pending], False), ([pending, other], False), ([pending, wrong, other], False),
            ([pending, pending, finished], False), ([update, finished], False),
            ([pending, update, finished], True), ([pending, other, finished, message], True),
        ):
            with self.subTest(items=items):
                e = Execution(local=True)
                request(e, "a", counts())
                request(e, "b", counts())
                total = counts(20, 10)
                raw = stream(START, *items, dict(END, usage=total))
                e.observe_cli(raw.encode(), natural=True)
                with self.assertRaises(provider.LabError):
                    json_receipt(0, raw, "")  # This project never accepts tools.
                if valid:
                    self.assertEqual(provider.verify_turn(0, raw), total)
                else:
                    with self.assertRaises(provider.LabError):
                        provider.verify_turn(0, raw)
                self.assertEqual(e.seal(), total if valid else None)
                self.assertEqual(e.report()["request_tokens"], [counts(), counts()])

    def test_admission_and_seal_are_one_way(self):
        e = Execution(local=True)
        active = e.request()
        active.feed(opening("a"))
        e.set()
        self.assertIsNone(e.request())
        with patch("provider.subprocess.Popen") as spawn, self.assertRaises(provider.Cancelled):
            launch(e, "pass")
        spawn.assert_not_called()
        active.feed(closing("a", counts()))
        active.close()
        e.seal()
        before = e.report()
        self.assertEqual(before["request_tokens"], [counts()])
        active.feed(closing("a", counts(999)))
        active.close(complete=False)
        e.set()
        self.assertFalse(e.begin("model"))
        self.assertEqual(e.report(), before)


class ExitTests(unittest.TestCase):
    def test_internal_cancellation_closes_admission_without_stop_metrics(self):
        e = Execution(local=True)
        self.assertTrue(e.begin("model"))
        e.cancel_without_stop()
        self.assertTrue(e.is_set())
        self.assertFalse(e.begin("cli"))
        self.assertIsNone(e.request())
        e.set()
        e.finish("model")
        e.seal()
        report = e.report()
        for key in ("t0_ns", "cli_ms", "total_ms", "on_time"):
            self.assertIsNone(report[key])

    def test_failed_cli_launch_is_still_cleanup_when_model_was_active(self):
        now = 5
        e = Execution(local=True, clock=lambda: now)
        e.begin("model")
        e.begin("cli")
        e.set()
        e.cancel_without_stop()
        now += 100
        e.finish("model")
        now += 2_000_000_000
        e.not_started("cli")
        e.seal()
        report = e.report()
        self.assertEqual(report["t0_ns"], 5)
        self.assertIsNone(report["cli_ms"])
        self.assertEqual(report["total_ms"], 2000.0001)
        self.assertIs(report["on_time"], False)

    def test_last_proof_ns_controls_deadline_not_rounded_cli_time(self):
        for ns in (1_999_999_999, 2_000_000_000, 2_000_000_001):
            now = 99
            e = Execution(clock=lambda: now)
            for name in ("relay", "model", "cli"):
                self.assertTrue(e.begin(name))
            e.set()
            now = e.t0 + 100_000_000
            e.finish("cli")
            e.finish("model")
            now = e.t0 + ns
            e.finish("relay")
            e.seal()
            stats = e.report()
            self.assertEqual(stats["cli_ms"], 100)
            self.assertEqual(stats["total_ms"], ns / 1e6)
            self.assertIs(stats["on_time"], ns <= 2_000_000_000)

    def test_unconfirmed_exit_is_not_a_timestamp(self):
        e = Execution()
        self.assertTrue(e.begin("relay"))
        e.set()
        e.finish("relay", confirmed=False, timed_out=True)
        self.assertTrue(e.uncertain)
        e.seal()
        before = e.report()
        self.assertIsNone(before["total_ms"])
        self.assertIsNone(before["resources"]["relay"]["exited_ns"])
        e.finish("relay")
        self.assertEqual(e.report(), before)

    def test_unconfirmed_exit_is_final_before_seal(self):
        for timeout in (True, False):
            e = Execution()
            e.begin("tool")
            e.set()
            e.finish("tool", confirmed=False, timed_out=timeout)
            original = e.report()
            e.finish("tool")
            e.not_started("tool")
            e.signal("tool", forced=True)
            self.assertEqual(e.report(), original)
            e.seal()
            self.assertTrue(e.uncertain)
            self.assertIsNone(e.report()["resources"]["tool"]["exited_ns"])
            self.assertIsNone(e.report()["on_time"])

    def test_termination_handler_flushes_while_pipes_under_pressure(self):
        # Readiness FD is independent of the full stdin and flooded stderr.
        ready, writer = os.pipe()
        self.addCleanup(os.close, ready)
        self.addCleanup(os.close, writer)
        e = Execution()
        real_spawn = subprocess.Popen

        def start(*args, **kwargs):
            return real_spawn(*args, pass_fds=(writer,), **kwargs)

        data = receipt(counts(19, 7)).encode()
        script = f"""
import os, signal
def stop(*_):
    os.write(1, {data[19:]!r})
    os._exit(0)
signal.signal(signal.SIGTERM, stop)
os.write(1, {data[:19]!r})
for _ in range(128):
    os.write(2, b'x' * 16384)
os.write({writer}, b'y')
signal.pause()
"""
        with ThreadPoolExecutor(1) as pool, patch("provider.subprocess.Popen", side_effect=start):
            running = pool.submit(launch, e, script, prompt="p" * 2_000_000, timeout=8)
            try:
                self.assertTrue(select.select([ready], [], [], 5)[0])
            finally:
                e.set()
            with self.assertRaises(provider.Cancelled):
                running.result(timeout=3)
        self.assertIsNone(e.seal())
        stats = e.report()
        self.assertEqual(stats["cli_tokens"], counts(19, 7))
        self.assertTrue(stats["on_time"])
        self.assertTrue(stats["resources"]["cli"]["confirmed"])

    def test_leader_exit_and_eof_do_not_prove_group_exit(self):
        # Both are direct children so the test can reap the survivor even on bare CI.
        args = [sys.executable, "-I", "-c", "import time; time.sleep(12)"]
        leader = subprocess.Popen(args, process_group=0)
        children = [leader]
        try:
            member = subprocess.Popen(args, process_group=leader.pid, stdin=subprocess.DEVNULL,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            children.append(member)
            leader.terminate()
            leader.wait(timeout=3)
            self.assertTrue(provider.signal_group(leader, 0))
            e = Execution()
            e.begin("cli")
            e.set()
            with ThreadPoolExecutor(1) as pool:
                reaper = pool.submit(member.wait, timeout=3)
                provider.stop_process(leader, execution=e)
                self.assertEqual(reaper.result(), -signal.SIGTERM)
            self.assertFalse(provider.signal_group(leader, 0))
            e.finish("cli")
            e.seal()
            self.assertTrue(e.report()["on_time"])
        finally:
            for process in children:
                process.kill()
                process.wait(timeout=3)

    def test_permission_loss_does_not_claim_group_exit_or_retry(self):
        real_spawn = subprocess.Popen
        children = []
        e = Execution()

        def start(*args, **kwargs):
            children.append(real_spawn(*args, **kwargs))
            e.set()
            return children[-1]

        try:
            with (patch("provider.subprocess.Popen", side_effect=start),
                  patch("provider.os.killpg", side_effect=PermissionError) as send,
                  self.assertRaises(provider.ExitUnconfirmed)):
                launch(e, "import time; time.sleep(10)")
            self.assertTrue(e.uncertain)
            self.assertEqual(send.call_count, 1)
            self.assertIsNone(e.report()["resources"]["cli"]["exited_ns"])
        finally:
            for process in children:
                process.kill()
                process.wait(timeout=3)
