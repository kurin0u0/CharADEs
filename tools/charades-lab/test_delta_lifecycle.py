"""Adversarial event ordering at the real isolated listener. No real media or user project."""

import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from unittest.mock import patch

from delta_cases import LIFE, POSITIONS
from delta_fixture import API, JSX, card
from test_preview_delta import setup


@contextmanager
def blocked(obj, method, when=None):
    arrived, release = threading.Event(), threading.Event()
    original = getattr(obj, method)

    def barrier(*args):
        result = original(*args)
        if when is None or args[0] == when:
            arrived.set()
            if not release.wait(12):
                raise TimeoutError
        return result

    with patch.object(obj, method, barrier):
        try:
            yield arrived, release
        finally:
            release.set()


class Lifetimes(unittest.TestCase):
    def test_lifecycle(self):
        for reasons in LIFE:
            for reason in reasons:
                for stage in POSITIONS:
                    with self.subTest(reason=reason, stage=stage):
                        self.check_fault(reason, stage)

    def check_fault(self, reason, stage):
        with setup() as (c, fake, clock), ThreadPoolExecutor(1) as pool:
            lab, service = c.server.lab, c.server.delta
            c.open()
            old = c.session
            if stage != "recognizing":
                answer = c.turn()
                if stage == "draft":
                    draft = c.target(answer)
            method = "decode" if stage == "recognizing" else "observe"
            with blocked(service, method, "proposing" if stage == "proposing" else None) as (wait, release):
                if stage == "recognizing":
                    pending = pool.submit(c.binary)
                if stage == "proposing":
                    pending = pool.submit(c.post, "target", target_ref=answer["target_ref"])
                if stage != "draft":
                    self.assertTrue(wait.wait(4))
                # At this layer these are independent, trusted event injections. No UI.
                if reason == "heartbeat":
                    clock.now += 3
                    self.assertEqual(c.post("live")[0], 409)
                elif reason in ("hmr", "rollback", "restart"):
                    lab.runtime.generation += 1
                    if reason == "rollback":
                        lab.runtime.generation += 1  # same iteration and URL
                elif reason == "unknown_exit":
                    lab.runtime.exit_unconfirmed = True
                elif reason == "task":
                    lab.revision += 1
                elif reason in ("selection", "applied", "base", "diff"):
                    if reason == "selection":
                        lab.selected.reverse()
                    elif reason == "applied":
                        lab.applied["goal"] += "!"
                    elif reason == "base":
                        lab.project.base = "0"*40
                    else:
                        (lab.task.path / JSX).write_text("drift")
                    # Do not simulate a correct response by closing the grant here.
                    # The server must detect drift while the original snapshot still exists.
                elif reason == "remount":
                    c.prove("second_load")
                else:
                    # Stop, track, focus and restriction signals all close the same grant.
                    c.close()
                if stage == "recognizing" and service.current is None:
                    self.assertEqual(c.request("prepare", dict(revision=lab.revision))[0], 409)
                release.set()
                code = c.publish(draft)[0] if stage == "draft" else pending.result(5)[0]
                self.assertEqual(code, 409)
            if service.worker:
                service.worker.join(2)
                self.assertFalse(service.worker.is_alive())
            self.assertIsNone(service.current)
            self.assertEqual(len(fake.calls), 1)
            self.assertEqual(len(fake.seen), int(stage != "recognizing"))
            self.assertEqual(lab.phase == "AWAITING_APPROVAL", False)
            self.assertEqual(lab.provider.calls, ["SPEC_DRAFTING", "EXECUTING"])
            if reason in ("unknown_exit", "selection", "applied", "base", "diff"):
                if reason != "unknown_exit":
                    self.assertTrue(lab.keep)
                    self.assertEqual(lab.phase, "FAILED")
                self.assertEqual(c.request("prepare", dict(revision=lab.revision))[0], 409)
                if reason != "unknown_exit":
                    self.assertTrue(lab.keep)
                else:
                    self.assertTrue(lab.runtime.exit_unconfirmed)
                    lab.runtime.exit_unconfirmed = False  # fixture teardown only
            else:
                self.assertEqual(lab.spec, card())
                c.open()
                self.assertNotEqual(old, c.session)
                self.assertEqual(c.post("live", session=old)[0], 409)
                self.assertEqual(c.post("live")[0], 200)
                c.close()

    def test_close_and_live_are_not_queued_behind_git(self):
        for stage in ("proposing", "adopting"):
            with self.subTest(stage=stage), setup() as (c, _, clock), ThreadPoolExecutor(1) as pool:
                c.open()
                out = c.turn()
                if stage == "adopting":
                    draft = c.target(out)
                with blocked(c.server.delta, "observe", stage) as (wait, release):
                    job = (pool.submit(c.publish, draft) if stage == "adopting" else
                           pool.submit(c.post, "target", target_ref=out["target_ref"]))
                    self.assertTrue(wait.wait(4))
                    self.assertEqual(c.post("live")[0], 200)
                    c.close()
                    self.assertFalse(job.done())
                    release.set()
                    self.assertEqual(job.result(4)[0], 409)
                self.assertEqual(c.state()["phase"], "PREVIEW_ALIGN")

    def test_elapsed_includes_target_queue(self):
        for elapsed in (4.999, 5, 5.001):
            with self.subTest(elapsed=elapsed), setup() as (c, fake, clock):
                service = c.server.delta
                c.open()
                out = c.turn()
                original = service.target

                def delayed(**kwargs):
                    for tick in (2, 4):
                        clock.now = tick
                        service.live(c.session, c.revision)
                    return original(**kwargs)

                def finish(stage):
                    if stage == "returning":
                        clock.now = elapsed

                service.observe = finish
                with patch.object(service, "target", delayed):
                    status, _ = c.post("target", target_ref=out["target_ref"])
                self.assertEqual(status, 200 if elapsed < 5 else 409)
                self.assertEqual((service.times["received"], service.times["started"]), (0, 4))
                if status == 200:
                    self.assertEqual(service.times["returned"], elapsed)
                else:
                    self.assertIsNone(service.current)

    def test_late_decoder_keeps_slot_until_exit(self):
        with setup() as (c, fake, clock), ThreadPoolExecutor(1) as pool:
            service = c.server.delta
            c.open()
            with blocked(service, "decode") as (wait, release):
                pending = pool.submit(c.binary)
                self.assertTrue(wait.wait(4))
                for t in range(2, 25, 2):
                    clock.now = t
                    service.live(c.session, c.revision)
                clock.now = 25
                self.assertEqual(pending.result(2)[0], 409)
                self.assertTrue(service.worker.is_alive())
                self.assertEqual(c.request("prepare", dict(revision=c.revision))[0], 409)
                release.set()
                service.worker.join(2)
                self.assertFalse(service.worker.is_alive())
            self.assertFalse(fake.seen)
            c.open()
            c.close()

    def test_rollback_and_expiry_cancel_an_active_model(self):
        for event in ("rollback", "expiry", "close", "state"):
            with self.subTest(event=event), setup() as (c, _, clock), ThreadPoolExecutor(1) as pool:
                service = c.server.delta
                entered, cancelled = threading.Event(), threading.Event()

                def holding(turn, **kwargs):
                    turn.interrupt(cancelled.set)
                    entered.set()
                    cancelled.wait(4)
                    yield "任务名称过长"

                service.model = holding
                clock.now = 1
                c.open()
                pending = pool.submit(c.binary)
                self.assertTrue(entered.wait(3))
                if event == "close":
                    c.close()
                elif event == "state":
                    runtime = c.server.lab.runtime
                    runtime.generation += 1
                    self.assertNotIn("adopt_delta", c.state()["actions"])
                    runtime.generation -= 1
                    self.assertEqual(c.post("live")[0], 409)
                else:
                    clock.now = 0 if event == "rollback" else 4
                    self.assertEqual(c.post("live")[0], 409)
                self.assertTrue(cancelled.wait(2))
                self.assertEqual(pending.result(3)[0], 409)
                clock.now = 5
                service.worker.join(2)
                self.assertFalse(service.worker.is_alive())
                c.open()
                c.close()

    def test_k5_dropped_reply_never_triggers_replay(self):
        from http.client import RemoteDisconnected
        from delta_http import DeltaHandler

        for endpoint in ("/preview-delta/turn", "/preview-delta/target", "/action"):
            with self.subTest(endpoint=endpoint), setup() as (c, fake, _):
                c.open()
                if endpoint != "/preview-delta/turn":
                    out = c.turn()
                if endpoint == "/action":
                    draft = c.target(out)
                original, sent = DeltaHandler.reply, []

                def no_response(handler, code, result):
                    if handler.path != endpoint or code != 200:
                        return original(handler, code, result)
                    sent.append(endpoint)
                    handler.close_connection = True
                    raise ConnectionAbortedError

                with patch.object(DeltaHandler, "reply", no_response):
                    with self.assertRaises(RemoteDisconnected):
                        if endpoint == "/action":
                            c.adopt(draft)
                        elif endpoint == "/preview-delta/turn":
                            c.turn()
                        else:
                            c.target(out)
                    state = c.state()  # only recovery allowed
                    self.assertEqual(sent, [endpoint])
                changed = endpoint == "/action"
                self.assertEqual(state["revision"], c.revision + changed)
                self.assertEqual(state["iteration"], 1)
                self.assertEqual(state["spec"], draft["spec"] if changed else card())
                self.assertEqual(state["phase"], "AWAITING_APPROVAL" if changed else "PREVIEW_ALIGN")
                self.assertNotIn("adopt_delta", state["actions"])
                self.assertEqual(len(fake.seen), 1)
                self.assertEqual(c.server.lab.provider.calls, ["SPEC_DRAFTING", "EXECUTING"])

    def test_target_double_click_and_adoption_before_close(self):
        from delta_http import DeltaHandler

        with setup() as (c, _, _), ThreadPoolExecutor(2) as pool:
            c.open()
            out = c.turn()
            self.assertEqual(c.publish({"draft_ref": out["target_ref"]})[0], 409)
            replies = list(pool.map(lambda _: c.post("target", target_ref=out["target_ref"]), range(2)))
            self.assertEqual(sorted(code for code, _ in replies), [200, 409])
            draft, = (payload for code, payload in replies if code == 200)
            started, resume = threading.Event(), threading.Event()
            original = DeltaHandler.reply

            def wait_for_close(handler, code, result):
                if handler.path == "/action":
                    started.set()
                    resume.wait(5)
                return original(handler, code, result)

            with patch.object(DeltaHandler, "reply", wait_for_close):
                job = pool.submit(c.adopt, draft)
                try:
                    self.assertTrue(started.wait(4))
                    c.close()
                    self.assertEqual(c.state()["spec"], draft["spec"])
                finally:
                    resume.set()
                self.assertEqual(job.result(4)["revision"], c.revision+1)
            self.assertEqual(c.publish(draft)[0], 409)

    def test_g1_expire_during_the_final_check(self):
        with setup() as (c, _, clock):
            c.prepare()
            c.mounted()
            clock.now = 20
            c.activate()
            for sec in range(21, 291):
                clock.now = sec
                c.server.delta.live(c.session, c.revision)
            draft = c.target(c.turn())
            for sec in range(291, 300):
                clock.now = sec
                c.server.delta.live(c.session, c.revision)

            def delayed(stage):
                if stage == "adopting":
                    clock.now = 300.2

            c.server.delta.observe = delayed
            clock.now = 299.9
            self.assertEqual(c.publish(draft)[0], 409)
            self.assertEqual(c.state()["spec"], card())

    def test_model_failure_is_safe_and_supplies_no_answer(self):
        for stage in ("decode", "model"):
            with self.subTest(stage=stage), setup() as (c, fake, _):
                c.open()
                with patch.object(c.server.delta, stage, side_effect=RuntimeError("sensitive")):
                    status, out = c.binary()
                self.assertEqual((status, out), (503, {"error": "本机识别不可用。"}))
                self.assertIsNone(c.server.delta.current)
                self.assertEqual(c.state()["revision"], c.revision)
                self.assertEqual(c.state()["spec"], card())
                self.assertFalse(fake.seen)

    def test_exact_card_and_last_instant_before_publication(self):
        import delta_project
        for target, color, at in (
            ("duplicate", "deep_blue", 0), ("length", "deep_green", 0),
            ("length", "deep_blue", 0), ("length", "deep_blue", 2.999),
            ("length", "deep_blue", 3), ("length", "deep_blue", 3.001),
        ):
            with self.subTest(target=target, color=color, at=at), setup() as (c, _, clock):
                service, lab = c.server.delta, c.server.lab
                c.open()
                shown = c.target(c.turn())
                with lab.lock, service.gate:
                    g = service.current
                    g.draft = delta_project.propose(g.context, target, color)
                    same = g.draft == shown["spec"]

                validate = delta_project.validate_spec

                def set_clock(*args):
                    value = validate(*args)
                    clock.now = at
                    return value

                with patch.object(delta_project, "validate_spec", set_clock):
                    status, _ = c.publish(shown)
                accepted = same and at < 3
                self.assertEqual(status, 200 if accepted else 409)
                self.assertEqual(lab.spec, shown["spec"] if accepted else card())
                self.assertEqual(lab.revision, c.revision + accepted)
                self.assertFalse(lab.keep)
                self.assertIsNone(service.current)
                self.assertEqual(c.publish(shown)[0], 409)
                if not accepted:
                    c.open()
                    self.assertEqual(c.publish(shown)[0], 409)
                    self.assertEqual(c.post("live")[0], 200)

    def test_revoke_before_freeze_waits_for_preview_retirement(self):
        for stage in ("before_decode", "proposing", "returning", "adopting"):
            with self.subTest(stage=stage), setup() as (c, _, clock), ThreadPoolExecutor(1) as pool:
                lab, service = c.server.lab, c.server.delta
                c.open()
                if stage != "before_decode":
                    out = c.turn()
                    if stage == "adopting":
                        shown = c.target(out)

                def inject(point):
                    if stage == point:
                        (lab.task.path / JSX).write_text("drift")

                service.observe = inject
                grant = service.current
                with blocked(lab.runtime, "close") as (closed, release):
                    if stage == "before_decode":
                        job = pool.submit(c.binary)
                    elif stage == "adopting":
                        job = pool.submit(c.publish, shown)
                    else:
                        job = pool.submit(c.post, "target", target_ref=out["target_ref"])
                    self.assertTrue(closed.wait(5))
                    self.assertTrue(lab.keep)
                    self.assertEqual(lab.phase, "FAILED")
                    self.assertFalse(lab.runtime.running)
                    clock.now = 1
                    self.assertEqual(c.post("live")[0], 409)
                    self.assertEqual(grant.live_until, 3)
                    self.assertIsNone(service.current)
                    self.assertIsNone(grant.receipt)
                    self.assertIsNone(grant.draft)
                    self.assertTrue(grant.turn.cancelled.is_set())
                    self.assertFalse(job.done())
                    release.set()
                    self.assertEqual(job.result(4)[0], 409)
                self.assertEqual(lab.spec, card())
                self.assertFalse(lab.task.can_discard)

    def test_both_trees_rechecked_after_collecting_context(self):
        import delta_project
        for tree in ("source", "task"):
            for point in ("_verify", "_diff", "_texts", "validate_spec"):
                with self.subTest(tree=tree, point=point), setup() as (c, _, _):
                    lab = c.server.lab
                    c.open()
                    shown = c.target(c.turn())
                    owner = delta_project if point == "validate_spec" else lab.task
                    path = (lab.project.root if tree == "source" else lab.task.path) / API
                    original = getattr(owner, point)
                    changed = False

                    def once(*args):
                        nonlocal changed
                        value = original(*args)
                        if not changed:
                            changed = True
                            path.write_text("drift")
                        return value

                    with patch.object(owner, point, once):
                        status, _ = c.publish(shown)
                    self.assertTrue(changed)
                    self.assertEqual(status, 409)
                    self.assertEqual((lab.phase, lab.keep, lab.task.can_discard), ("FAILED", True, False))
                    self.assertEqual(lab.spec, card())
                    self.assertIsNone(c.server.delta.current)
                    self.assertEqual(c.post("live")[0], 409)
                    self.assertEqual(c.publish(shown)[0], 409)

    def test_reply_deadlines_include_write_completion(self):
        from delta_http import DeltaHandler
        for op, limit in (("turn", 25), ("target", 5)):
            for delta in (-.001, 0, .001):
                with self.subTest(op=op, delta=delta), setup() as (c, _, clock):
                    c.open()
                    if op == "target":
                        choice = c.turn()
                    service = c.server.delta
                    original, finish = DeltaHandler.reply, DeltaHandler.finish
                    done = threading.Event()

                    def delayed(handler, code, payload):
                        if handler.path == "/preview-delta/" + op and code == 200:
                            for tick in range(2, limit, 2):
                                clock.now = tick
                                service.live(c.session, c.revision)
                            clock.now = limit + delta
                        return original(handler, code, payload)

                    def finished(handler):
                        finish(handler)
                        if handler.path == "/preview-delta/" + op:
                            done.set()

                    with patch.object(DeltaHandler, "reply", delayed), patch.object(DeltaHandler, "finish", finished):
                        out = c.turn() if op == "turn" else c.target(choice)
                        self.assertTrue(done.wait(3))
                    result = c.post("target", target_ref=out["target_ref"]) if op == "turn" else c.publish(out)
                    self.assertEqual(result[0], 200 if delta < 0 else 409)
                    if delta >= 0:
                        self.assertIsNone(service.current)
                        self.assertEqual(c.server.lab.spec, card())

    def test_no_consumption_before_delivery_or_stale_callback_on_next_session(self):
        from delta_http import DeltaHandler
        for op, limit in (("turn", 25), ("target", 5)):
            for elapsed in (limit - .001, limit):
                with self.subTest(op=op, elapsed=elapsed), setup() as (c, _, clock):
                    c.open()
                    choice = c.turn() if op == "target" else None
                    lab, service = c.server.lab, c.server.delta
                    held, release, finished = (threading.Event() for _ in range(3))
                    original = DeltaHandler.reply

                    def pause(handler, code, payload):
                        original(handler, code, payload)
                        if handler.path == "/preview-delta/" + op and code == 200 and not held.is_set():
                            held.set()
                            release.wait(15)

                    finish = DeltaHandler.finish

                    def complete(handler):
                        finish(handler)
                        if handler.path == "/preview-delta/" + op and release.is_set():
                            finished.set()

                    with patch.object(DeltaHandler, "reply", pause), patch.object(DeltaHandler, "finish", complete):
                        try:
                            out = c.turn() if op == "turn" else c.target(choice)
                            self.assertTrue(held.wait(2))
                            for tick in range(2, limit, 2):
                                clock.now = tick
                                self.assertEqual(c.post("live")[0], 200)
                            clock.now = elapsed
                            actions = c.state()["actions"]
                            reply = c.publish(out) if choice else c.post("target", target_ref=out["target_ref"])
                            self.assertEqual(reply[0], 409)
                            self.assertNotIn("adopt_delta", actions)
                            self.assertEqual((lab.revision, lab.spec), (c.revision, card()))
                            c.close()
                            c.open()
                            new = c.target(c.turn())
                            times = service.times.copy()
                            clock.now = elapsed + .1
                        finally:
                            release.set()
                        self.assertTrue(finished.wait(3))
                    self.assertEqual(service.times, times)
                    self.assertEqual(c.post("live")[0], 200)
                    self.assertEqual(c.adopt(new)["spec"], new["spec"])

    def test_early_request_cannot_wait_for_delivery_in_body(self):
        from delta_http import DeltaHandler
        for op in ("turn", "target"):
            with self.subTest(op=op), setup() as (c, _, _), ThreadPoolExecutor(1) as pool:
                c.open()
                choice = c.turn() if op == "target" else None
                service = c.server.delta
                with blocked(DeltaHandler, "reply") as (sent, finish), blocked(service, "delivered") as (ready, leave):
                    out = c.target(choice) if choice else c.turn()
                    self.assertTrue(sent.wait(3))
                    with blocked(DeltaHandler, "body") as (received, resume):
                        job = (pool.submit(c.publish, out) if choice else
                               pool.submit(c.post, "target", target_ref=out["target_ref"]))
                        self.assertTrue(received.wait(3))
                        finish.set()
                        self.assertTrue(ready.wait(3))
                        leave.set()
                        resume.set()
                        self.assertEqual(job.result(6)[0], 409)
                self.assertEqual(c.server.lab.spec, card())
                self.assertEqual(c.server.lab.revision, c.revision)

    def test_poll_retires_every_observed_stable_mismatch(self):
        with setup() as (c, _, _):
            d, lab = c.server.delta, c.server.lab
            runtime = lab.runtime
            closed = threading.Event()
            closed.set()
            for obj, attr, value in (
                (runtime, "task", object()), (runtime, "generation", True),
                (runtime, "generation", 1.0), (runtime, "exit_unconfirmed", True),
                (lab, "iteration", True), (lab, "revision", float(lab.revision)),
                (lab, "lost", True), (lab, "closing", closed), (lab, "_publishing", True),
                (lab, "decoding", True), (lab, "realtime", None), (lab, "proposal", object()),
                (lab, "_approval", object()), (lab, "worker", threading.current_thread()),
            ):
                with self.subTest(attr=attr, kind=type(value).__name__):
                    c.open()
                    try:
                        shown = c.target(c.turn())
                        with patch.object(obj, attr, value), patch.object(lab, "_current") as git:
                            status, state = c.request("state", None)
                            git.assert_not_called()
                        self.assertEqual(status, 200)
                        self.assertNotIn("adopt_delta", state["actions"])
                        self.assertIsNone(d.current)
                        self.assertEqual(c.post("live")[0], 409)
                        self.assertEqual(c.publish(shown)[0], 409)
                        self.assertEqual((lab.revision, lab.spec, lab.keep), (c.revision, card(), False))
                    finally:
                        c.close()
            c.open()
            draft = c.target(c.turn())
            # A transient inside the project lock need not be visible to readers.
            with lab.lock, patch.object(runtime, "task", object()):
                pass
            self.assertIn("adopt_delta", c.state()["actions"])
            self.assertEqual(c.adopt(draft)["revision"], c.revision + 1)

    def test_runtime_task_at_load_delivery_and_final_consumption(self):
        import delta_project
        for case in ("load", "turn", "target", "turn.bool", "target.bool", "turn.exit",
                     "target.exit", "confirm", "admit"):
            point, _, fault = case.partition(".")
            with self.subTest(point=case), setup() as (c, _, _):
                service, lab = c.server.delta, c.server.lab
                runtime = lab.runtime
                if point == "load":
                    c.prepare()
                    with patch.object(runtime, "task", object()):
                        c.prove()
                    self.assertEqual(c.post("mounted", mount=c.mount)[0], 409)
                else:
                    c.open()
                    if point != "turn":
                        answer = c.turn()
                    if point in ("turn", "target"):
                        sent = threading.Event()
                        original = service.delivered

                        def mismatched(*args):
                            field, value = {"": ("task", object()), "bool": ("generation", True),
                                            "exit": ("exit_unconfirmed", True)}[fault]
                            with patch.object(runtime, field, value):
                                original(*args)
                            sent.set()

                        with patch.object(service, "delivered", mismatched):
                            out = c.turn() if point == "turn" else c.target(answer)
                            self.assertTrue(sent.wait(3))
                        if point == "target":
                            self.assertNotIn("returned", service.times)
                        code = (c.post("target", target_ref=out["target_ref"])[0]
                                if point == "turn" else c.publish(out)[0])
                        self.assertEqual(code, 409)
                    elif point == "confirm":
                        with patch.object(runtime, "task", object()):
                            self.assertEqual(c.post("target", target_ref=answer["target_ref"])[0], 409)
                    else:
                        draft = c.target(answer)
                        original = delta_project.snapshot

                        def after_verify(*args, **kwargs):
                            result = original(*args, **kwargs)
                            if kwargs.get("final"):
                                runtime.task = object()
                            return result

                        with patch.object(runtime, "task", lab.task), patch.object(delta_project, "snapshot", after_verify):
                            self.assertEqual(c.publish(draft)[0], 409)
                self.assertIsNone(service.current)
                self.assertEqual(c.post("live")[0], 409)
                self.assertEqual((lab.revision, lab.spec, lab.keep), (c.revision, card(), False))

    def test_prepare_disconnect_only_releases_its_own_session(self):
        from http.client import RemoteDisconnected
        from delta_http import DeltaHandler

        for error, replaced in ((BrokenPipeError, False), (ConnectionResetError, False),
                                (TimeoutError, False), (BrokenPipeError, True)):
            with self.subTest(error=error, replaced=replaced), setup() as (c, fake, clock), ThreadPoolExecutor(1) as pool:
                held, fail = threading.Event(), threading.Event()
                original = DeltaHandler.reply

                def disconnect(handler, code, payload):
                    if handler.path != "/preview-delta/prepare" or code != 200 or held.is_set():
                        return original(handler, code, payload)
                    held.set()
                    fail.wait(10)
                    handler.close_connection = True
                    raise error

                with patch.object(DeltaHandler, "reply", disconnect):
                    job = pool.submit(c.request, "prepare", {"revision": c.server.lab.revision})
                    try:
                        self.assertTrue(held.wait(4))
                        if replaced:
                            clock.now = 5
                            c.open()
                    finally:
                        fail.set()
                    with self.assertRaises(RemoteDisconnected):
                        job.result(3)
                if not replaced:
                    self.assertIsNone(c.server.delta.current)
                    c.open()
                self.assertEqual(c.post("live")[0], 200)
                self.assertFalse(fake.calls or fake.seen)

    def test_expire_drains_once_outside_gate_even_after_discovery(self):
        from delta_fixture import published
        from preview_delta import Session
        from realtime import Turn
        from test_preview_delta import Clock

        with published() as lab:
            for reason in ("deadline", "rollback", "state", "load"):
                with self.subTest(reason=reason):
                    clock = Clock()
                    clock.now = 10
                    service = Session(lab, None, None, clock=clock)
                    service.prepare(lab.revision)
                    g = service.current
                    g.turn = Turn(1)
                    calls = []
                    g.turn.interrupt(lambda: calls.append(service.gate.locked()))
                    clock.now = 14.999
                    service.expire()
                    self.assertIs(service.current, g)
                    self.assertFalse(calls)
                    if reason == "state":
                        with patch.object(lab.runtime, "generation", 2):
                            service.state()
                    elif reason == "load":
                        service.loaded(g.mount, lab.runtime, "failed")
                    else:
                        clock.now = 15 if reason == "deadline" else 10
                    service.expire()
                    self.assertIsNone(service.current)
                    self.assertTrue(g.turn.cancelled.is_set())
                    self.assertFalse(service.retired)
                    service.expire()
                    self.assertEqual(calls, [False])

    def test_oserror_releases_only_the_writer_without_second_reply(self):
        from delta_http import DeltaHandler
        from http.client import RemoteDisconnected

        for op in ("prepare", "mounted", "open", "live", "turn", "target", "action", "close", "late"):
            with self.subTest(op=op), setup() as (c, _, _), ThreadPoolExecutor(1) as pool:
                server, held, release = c.server, threading.Event(), threading.Event()
                lab, service = server.lab, server.delta
                revision = lab.revision
                if op != "prepare":
                    c.prepare()
                if op not in ("prepare", "mounted"):
                    c.mounted()
                if op not in ("prepare", "mounted", "open"):
                    c.activate()
                if op in ("target", "action", "late"):
                    choice = c.turn()
                if op == "action":
                    draft = c.target(choice)
                send = {
                    "prepare": c.prepare, "mounted": c.mounted, "open": c.activate,
                    "turn": c.turn, "live": lambda: c.post("live"), "close": c.close,
                    "target": lambda: c.target(choice), "late": lambda: c.target(choice),
                    "action": lambda: c.adopt(draft),
                }[op]
                original = DeltaHandler.reply
                sender, codes = [], []

                def failed(handler, code, payload):
                    if handler.command != "POST" or (sender and sender[0] is not handler):
                        return original(handler, code, payload)
                    sender.append(handler)
                    codes.append(code)
                    held.set()
                    if op == "late":
                        release.wait(12)
                    raise OSError("synthetic write failure")

                with patch.object(DeltaHandler, "reply", failed), patch.object(server, "handle_error") as uncaught:
                    pending = pool.submit(send)
                    try:
                        self.assertTrue(held.wait(6))
                        if op == "late":
                            c.close()
                            c.open()
                    finally:
                        release.set()
                    with self.assertRaises(RemoteDisconnected):
                        pending.result(4)
                self.assertEqual(codes, [200])
                if op == "late":
                    self.assertEqual(c.post("live")[0], 200)
                else:
                    if op != "prepare":
                        self.assertEqual(c.post("live")[0], 409)
                    self.assertIsNone(service.current)
                self.assertEqual(lab.revision, revision + (op == "action"))
                self.assertEqual(lab.spec, draft["spec"] if op == "action" else card())
                uncaught.assert_not_called()

    def test_business_oserror_is_not_a_failed_write(self):
        from http.client import RemoteDisconnected

        with setup() as (c, _, _):
            c.open()
            with patch.object(c.server.delta, "live", side_effect=OSError("not a socket")), \
                    patch.object(c.server, "handle_error") as uncaught:
                with self.assertRaises(RemoteDisconnected):
                    c.post("live")
            uncaught.assert_called_once()
            self.assertEqual(c.post("live")[0], 200)


class RequestOrder(unittest.TestCase):
    """Pause just one request. Heartbeats, close and later requests use the real listener."""

    @contextmanager
    def pause(self, op, point, send):
        from delta_http import DeltaHandler

        method = "valid_write" if point == "headers" else "body"
        original = getattr(DeltaHandler, method)
        entered, resume = threading.Event(), threading.Event()
        hits = []

        def barrier(handler, *args):
            if handler.path != "/preview-delta/" + op or hits:
                return original(handler, *args)
            hits.append(point)
            if point == "after":
                result = original(handler, *args)
            entered.set()
            if not resume.wait(12):
                raise TimeoutError
            return result if point == "after" else original(handler, *args)

        with patch.object(DeltaHandler, method, barrier), ThreadPoolExecutor(1) as pool:
            job = pool.submit(send)
            job.add_done_callback(lambda _: entered.set())  # Rejected before body.
            try:
                self.assertTrue(entered.wait(5))
                yield job, hits
            finally:
                resume.set()

    def test_no_retroactive_qualification(self):
        for op in ("prepare", "mounted", "open", "live", "turn"):
            for point in ("headers", "before", "after"):
                with self.subTest(op=op, point=point), setup() as (c, fake, _):
                    c.prepare()
                    if op in ("live", "turn"):
                        c.mounted()

                    def request():
                        if op == "prepare":
                            return c.request(op, dict(revision=c.revision))
                        if op == "turn":
                            return c.binary()
                        return c.post(op, **({} if op == "live" else dict(mount=c.mount)))

                    with self.pause(op, point, request) as (job, hits):
                        if op == "prepare":
                            c.close()
                        elif op == "mounted":
                            c.prove()
                        elif op == "open":
                            c.mounted()
                        else:
                            c.activate()
                    self.assertEqual(job.result()[0], 409)
                    self.assertEqual(hits, [] if op == "turn" and point != "headers" else [point])
                    self.assertFalse(fake.calls or fake.seen)
                    if op in ("live", "turn"):
                        self.assertEqual(c.post("live")[0], 200)

    def test_empty_slot_cannot_be_reused_or_held_after_failure(self):
        from preview_delta import Expired

        with setup() as (c, _, _):
            d = c.server.delta
            revision = c.state()["revision"]

            def prepare():
                return c.request("prepare", dict(revision=revision))

            with self.pause("prepare", "before", prepare) as (job, _):
                c.prepare()
                c.close()
            self.assertEqual(job.result()[0], 409)
            with patch.object(d, "observe", side_effect=Expired):
                self.assertEqual(prepare()[0], 409)
            with ThreadPoolExecutor(1) as pool, blocked(d, "observe", "prepare") as (entered, resume):
                pending = pool.submit(prepare)
                self.assertTrue(entered.wait(4))
                self.assertEqual(prepare()[0], 409)  # No waiting for the first Git snapshot.
                resume.set()
                self.assertEqual(pending.result(6)[0], 200)

    def test_only_one_authorized_body_and_independent_live(self):
        from delta_http import DeltaHandler

        with setup() as (c, fake, _):
            c.open()
            old = c.session
            c.close()
            c.open()
            reads, body = [], DeltaHandler.body

            def count(h, maximum):
                if h.path.endswith("/turn"):
                    reads.append(h.headers["Content-Length"])
                return body(h, maximum)

            with patch.object(DeltaHandler, "body", count):
                for key, value in (("Revision", str(c.revision+1)), ("Session", old)):
                    with self.subTest(key=key):
                        self.assertEqual(c.binary(extra={"X-Lab-"+key: value})[0], 409)
                        self.assertEqual(reads, [])
                    reads.clear()
                with self.pause("turn", "before", c.binary) as (first, hits):
                    self.assertTrue(hits)
                    self.assertEqual(c.post("live")[0], 200)
                    second = c.binary(pcm=bytes(320))
                    before_resume = reads.copy()
                replay = c.binary()
                self.assertEqual((first.result()[0], second[0], replay[0]), (200, 409, 409))
                self.assertEqual((before_resume, reads), ([], ["643"]))
                self.assertEqual((fake.calls, len(fake.seen)), ([640], 1))

    def test_close_and_replacement_while_reading(self):
        for replace in (False, True):
            with self.subTest(replace=replace), setup() as (c, fake, _):
                c.open()
                with self.pause("turn", "before", c.binary) as (job, hits):
                    self.assertTrue(hits)
                    c.close()
                    if replace:
                        c.open()
                self.assertEqual(job.result()[0], 409)
                self.assertFalse(fake.calls or fake.seen)
                if replace:
                    self.assertEqual(c.post("live")[0], 200)
                    self.assertEqual(c.turn()["kind"], "target")

    def test_version_lost_before_upload_and_late_reader_failure(self):
        from delta_http import DeltaHandler

        with setup() as (c, fake, _):
            lab, read = c.server.lab, DeltaHandler.body
            for owner, attr, value in ((lab, "revision", lab.revision + 1), (lab.runtime, "task", object()),
                                       (lab.runtime, "generation", lab.runtime.generation + 1),
                                       (lab.runtime, "exit_unconfirmed", True)):
                for restore in (False, True):
                    with self.subTest(field=attr, restore=restore):
                        c.open()
                        old, reads = getattr(owner, attr), []

                        def reader(h, maximum):
                            reads.append(maximum)
                            if restore:
                                with lab.lock:
                                    setattr(owner, attr, old)
                            return read(h, maximum)

                        try:
                            with lab.lock:
                                setattr(owner, attr, value)
                            with patch.object(DeltaHandler, "body", reader):
                                code, _ = c.binary()
                        finally:
                            with lab.lock:
                                setattr(owner, attr, old)
                        live = c.post("live")[0]
                        current = c.server.delta.current
                        c.close()
                        counts = len(fake.calls), len(fake.seen)
                        fake.calls.clear()
                        fake.seen.clear()
                        self.assertEqual((code, reads, counts, live, current), (409, [], (0, 0), 409, None))
                        self.assertFalse(lab.keep)
            c.open()

            def failed(h, maximum):
                if h.path.endswith("/turn"):
                    raise TimeoutError
                return read(h, maximum)

            with patch.object(DeltaHandler, "body", failed):
                with self.pause("turn", "before", c.binary) as (job, hits):
                    self.assertTrue(hits)
                    c.close()
                    c.open()
            self.assertEqual(job.result()[0], 400)
            self.assertFalse(fake.calls or fake.seen)
            self.assertEqual(c.post("live")[0], 200)

    def test_body_failure_retires_only_the_upload(self):
        from delta_http import DeltaHandler

        with setup() as (c, fake, _):
            for failure in (ValueError, TimeoutError, OSError):
                with self.subTest(failure=failure):
                    c.open()
                    try:
                        with patch.object(DeltaHandler, "body", side_effect=failure):
                            self.assertEqual(c.binary()[0], 400)
                        self.assertEqual(c.post("live")[0], 409)
                        self.assertEqual(c.binary()[0], 409)
                        self.assertFalse(fake.calls or fake.seen)
                    finally:
                        c.close()

    def test_slow_live_tracks_the_grant_not_the_original_active_stage(self):
        for op in ("turn", "target", "replacement", "close", "expiry", "terminal"):
            with self.subTest(op=op), setup() as (c, fake, clock):
                c.open()
                if op == "target":
                    choice = c.turn()
                with self.pause("live", "after", lambda: c.post("live")) as (job, hits):
                    self.assertTrue(hits)
                    if op == "turn":
                        c.turn()
                    elif op == "target":
                        c.target(choice)
                    elif op == "terminal":
                        fake.speech = "确认编码"
                        self.assertEqual(c.turn()["kind"], "ignored")
                    elif op == "expiry":
                        clock.now = 3
                    else:
                        c.close()
                        if op == "replacement":
                            c.open()
                self.assertEqual(job.result()[0], 200 if op in ("turn", "target") else 409)
                if op == "replacement":
                    self.assertEqual(c.post("live")[0], 200)

    def test_close_can_cancel_a_terminal_response_before_write(self):
        with setup() as (c, fake, _), ThreadPoolExecutor(1) as pool:
            c.open()
            fake.speech = "确认编码"
            service = c.server.delta
            entering, resume = threading.Event(), threading.Event()
            original = service.returning

            def delayed(*args):
                entering.set()
                if not resume.wait(12):
                    raise TimeoutError
                return original(*args)

            with patch.object(service, "returning", delayed):
                pending = pool.submit(c.binary)
                try:
                    self.assertTrue(entering.wait(5))
                    self.assertEqual(c.post("live")[0], 409)
                    c.close()
                    c.open()
                finally:
                    resume.set()
                self.assertEqual(pending.result(3)[0], 409)
            self.assertEqual(c.post("live")[0], 200)

    def test_terminal_turn_obeys_original_limits_before_write(self):
        for limit in (3, 300):
            for delta in (-.001, 0, .001):
                with self.subTest(limit=limit, delta=delta), setup() as (c, fake, clock):
                    d = c.server.delta
                    c.open()
                    fake.speech = "确认编码"
                    if limit == 300:
                        for tick in range(2, 300, 2):
                            clock.now = tick
                            d.live(c.session, c.revision)
                    returning = d.returning

                    def delayed(*args):
                        clock.now = limit + delta
                        return returning(*args)

                    with patch.object(d, "returning", delayed):
                        code, result = c.binary()
                    self.assertEqual(code, 200 if delta < 0 else 409)
                    if code == 200:
                        self.assertEqual(result["kind"], "ignored")
                    self.assertIsNone(d.current)
                    self.assertFalse(d.ready_ref() or fake.seen)
                    self.assertEqual(c.state()["spec"], card())


class ProbeBatch(unittest.TestCase):
    """In-memory B control. No actual synthesis, permission, device or model."""
    @contextmanager
    def control(self):
        import os
        import struct
        import sys
        import time
        from types import SimpleNamespace
        import preview_delta_probe as probe

        read, write = os.pipe()
        with os.fdopen(read, "rb", buffering=0) as reader, os.fdopen(write, "wb", buffering=0) as sender:
            self.rows, self.calls = [], []
            self.exit_fault = None
            self.trigger = lambda key: None
            self.halt = lambda: sender.write(bytes(16))
            self.send = sender.write
            self.pulse = lambda: sender.write(struct.pack("!QQ", time.monotonic_ns(), time.time_ns()))
            self.disconnect = sender.close

            def call(name):
                self.calls.append(name)
                self.trigger(name)

            def fake_trial(case, row, *args, **kw):
                call(case.id)
                row["counts"].update(state=1, prepare=1, mounted=1, open=1, turn=1, asr=1, close=1)

            def say(*args):
                call("synthesis")
                return bytes((0, 1))*640

            @contextmanager
            def local_model():
                call("load_vision")
                model = SimpleNamespace(running=lambda: "exit" not in self.calls or self.exit_fault == "alive")
                try:
                    yield model
                finally:
                    call("exit")
                    if self.exit_fault == "exception":
                        raise RuntimeError("not for output")

            modules = dict(speech_server=SimpleNamespace(load_decoder=lambda: call("load_asr")),
                           realtime_local=SimpleNamespace(local_model=local_model))

            def lookup():
                if self.exit_fault != "socket":
                    raise FileNotFoundError

            with patch.dict(sys.modules, modules), patch.object(sys, "stdin", reader), \
                    patch.object(probe, "trial", fake_trial), patch.object(probe, "emit", self.rows.append), \
                    patch.object(probe, "socket_directory", return_value=SimpleNamespace(lstat=lookup)), \
                    patch.object(probe, "synthesize", say):
                yield probe

    def test_first_stop_before_synthesis(self):
        with self.control() as probe:
            self.halt()
            rc = probe.run()
            self.assertEqual(self.calls, [])
            self.assertEqual(rc, 2)
            self.assert_stopped()

    def test_stop_after_case_admission(self):
        with self.control() as probe:
            self.pulse()
            self.trigger = lambda name: self.halt() if name == "P1" else None
            rc = probe.run()
            self.assertNotIn("P2", self.calls)
            self.assertEqual(self.calls[-2:], ["P1", "exit"])
            self.assertEqual(rc, 2)
            self.assert_stopped()

    def test_full_single_pass(self):
        from delta_cases import cases
        from delta_extra import additional

        with self.control() as probe:
            self.pulse()
            rc = probe.run()
            keys = [c.id for c in cases() if not c.injected] + [c.id for c in additional()]
            self.assertEqual(len(keys), 61)
            self.assertEqual(self.calls[self.calls.index("load_vision")+1:-1], keys)
            self.assertEqual([r["id"] for r in self.rows if "id" in r], keys)
            self.assertEqual(rc, 0)
            self.assertEqual(self.rows[-1], dict(stage="ready"))
            self.assertNotIn("released", [r["stage"] for r in self.rows])
            self.assertEqual(self.calls[-1], "exit")


    def test_stop_during_load_work_and_shutdown(self):
        for at in ("synthesis", "load_asr", "load_vision", "exit"):
            with self.subTest(at=at), self.control() as probe:
                self.pulse()
                self.trigger = lambda name: self.halt() if name == at else None
                self.assertEqual(probe.run(), 2)
                self.assertEqual(self.calls[self.calls.index(at)+1:], ["exit"] if at == "load_vision" else [])
                self.assert_stopped()

    def assert_stopped(self):
        events = {r["stage"]: r for r in self.rows}
        self.assertEqual(self.rows[-1]["stage"], "stopped")
        self.assertNotIn("ready", events)
        self.assertNotIn("released", events)
        self.assertEqual(events["stop_confirmed"]["admitted"], events["resources"]["admitted"])
        self.assertEqual(events["drain"], dict(stage="drain", active={}, new_admissions=0))
        self.assertEqual(events["resources"]["cleanup"], "confirmed")

    def test_missing_control_and_uncertain_exit(self):
        import json
        for fault in ("missing", "eof", "exception", "alive", "socket"):
            with self.subTest(fault=fault), self.control() as probe:
                if fault != "missing":
                    self.pulse()
                if fault == "eof":
                    self.disconnect()
                self.exit_fault = fault
                rc = probe.run()
                if fault in ("missing", "eof"):
                    self.assertEqual(self.calls, [])
                    self.assertEqual(rc, 2)
                    self.assert_stopped()
                else:
                    self.assertEqual(rc, 1)
                    self.assertEqual(self.rows[-1]["stage"], "abnormal")
                    self.assertEqual(self.rows[-2]["socket" if fault == "socket" else "model"], "unknown")
                    self.assertNotIn("not for output", json.dumps(self.rows))

    def test_freshness_in_both_clocks(self):
        import sys
        from delta_stop import FRAME, GAP, Monitor

        for channel in (0, 1):
            for offset in (-1, GAP-1, GAP):
                for queued in (False, True):
                    with self.subTest(channel=channel, offset=offset, queued=queued), self.control():
                        monitor = Monitor(sys.stdin.fileno())
                        start = (GAP, GAP)
                        now = [GAP+1, GAP+1]
                        now[channel] = GAP+offset
                        with patch("delta_stop.time") as clock:
                            clock.monotonic_ns.return_value, clock.time_ns.return_value = now
                            self.send(FRAME.pack(*start))
                            if queued:
                                self.send(FRAME.pack(*now))
                            self.assertEqual(monitor() is None, offset == GAP-1)
        with self.control() as probe:
            self.send(b"x")
            self.assertEqual(probe.run(), 2)
            self.assertEqual(self.calls, [])
            self.assert_stopped()

    def test_stop_reaches_callbacks_and_both_delivery_waits(self):
        for stage in ("normal", "asr", "vision", "asr_error", "vision_error", "target", "draft",
                      "before_action", "accepted"):
            with self.subTest(stage=stage):
                self.loopback(stage)

    def loopback(self, stage):
        from delta_cases import BLUE, cases
        from delta_stop import Batch, Halt
        from preview_delta import Session
        import preview_delta_probe as probe

        case = next(c for c in cases() if c.id == "P1")
        stop, confirmed = threading.Event(), threading.Event()
        log, calls = [], []
        row = dict(stage="start", counts=dict(asr=0, vision=0), durations={})

        def collect(entry):
            log.append(entry)
            if entry["stage"] == "stop_confirmed":
                confirmed.set()

        batch = Batch(lambda: "requested" if stop.is_set() else None, collect)
        original, proof, adopt = Session.delivered, probe.delivery_proof, probe.Meter.adopt

        def callback(name):
            calls.append(name)
            if name == stage:
                stop.set()
                if not confirmed.wait(5):
                    calls.append("timeout")
            elif stage == name+"_error":
                raise probe.Stop("callback")

        def decode(data):
            callback("asr")
            return BLUE

        def model(turn, **kwargs):
            callback("vision")
            yield "任务名称过长"

        def writer(delta, session, ref):
            if delta.current and delta.current.stage == stage:
                return  # Hold this receipt while the probe waits.
            original(delta, session, ref)

        def delivery(client, phase, ref, stale):
            changed = client.server.delta.delivery
            wait = changed.wait

            def waiting(timeout):
                stop.set()
                return wait(timeout)

            if phase == stage:
                with patch.object(changed, "wait", waiting):
                    return proof(client, phase, ref, stale)
            return proof(client, phase, ref, stale)

        def adoption(client, draft):
            if stage == "before_action":
                stop.set()
            result = adopt(client, draft)
            if stage == "accepted":
                stop.set()
                self.assertTrue(confirmed.wait(5))
            return result

        samples = bytes(5760)
        info = dict(kind="middle", samples=1, origin=1845, candidate=0, t0=320)
        replay = info, (1, 1, b"\xff\0\0"), samples
        batch.watcher.start()
        try:
            with patch.object(probe, "replay", return_value=replay), patch.object(Session, "delivered", writer), \
                    patch.object(probe, "delivery_proof", delivery), patch.object(probe.Meter, "adopt", adoption):
                try:
                    probe.trial(case, row, samples, {}, decode, model, batch=batch)
                except (probe.Stop, Halt):
                    self.assertNotIn(stage, ("normal", "accepted"))
                self.assertEqual(calls, ["asr"] if stage.startswith("asr") else ["asr", "vision"])
                sent_target = stage in ("normal", "draft", "before_action", "accepted")
                self.assertEqual(row["counts"].get("target", 0), int(sent_target))
                self.assertEqual(row["counts"].get("action", 0), int(stage in ("normal", "accepted")))
                self.assertEqual(row["counts"]["close"], 1)
                if stage in ("normal", "accepted"):
                    self.assertEqual(row["adoption"], "accepted")
                if stage != "normal":
                    self.assertTrue(confirmed.wait(5))
                    for name in ("live", "case", "asr", "vision", "target", "action"):
                        with self.assertRaises(Halt):
                            batch.check(name)
                    self.assertEqual(dict(batch.admitted), batch.frozen)
                    self.assertEqual(dict(+batch.active), {})
        finally:
            batch.done.set()
            batch.watcher.join(2)
            self.assertFalse(batch.watcher.is_alive())


    def test_stop_between_halves_and_after_first_lease(self):
        import sys
        from delta_cases import cases
        from delta_stop import Batch, Halt, Monitor

        y15 = next(c for c in cases() if c.id == "Y15")
        for event in ("disconnect", "frame", "signal"):
            with self.subTest(event=event), self.control() as probe:
                self.pulse()
                batch = Batch(Monitor(sys.stdin.fileno()), self.rows.append)
                stop = {"disconnect": self.disconnect, "frame": self.halt, "signal": batch.signal}[event]
                self.trigger = lambda name: stop()
                with self.assertRaises(Halt):
                    probe.render(y15, batch)
                self.assertEqual(self.calls, ["synthesis"])
                self.assertEqual(batch.frozen, {"synthesis": 1})
                with self.assertRaises(Halt):
                    batch.check("load_asr")

    def test_guard_reads_only_expected_local_counters(self):
        import io
        import delta_supervisor as parent

        data = "Sleep Count:1\nDark Wake Count: 2\nUser Wake Count:3\n"
        with patch("delta_supervisor.subprocess.check_output", side_effect=[data, "0"]):
            self.assertEqual(parent.observation(), ([1, 2, 3], 0))
        with patch("delta_supervisor.subprocess.check_output", return_value="Sleep Count:1"), \
                patch("delta_supervisor.subprocess.Popen") as launch:
            window = parent.Window(parent.time.time_ns()+30_000_000_000)
            log = io.BytesIO()
            self.assertEqual(parent.launch(window, io.BytesIO(), log), 2)
            launch.assert_not_called()
            self.assertIn(b"not_started", log.getvalue())

    def test_guard_checks_local_continuity_before_each_pulse(self):
        from delta_supervisor import Window, GAP

        base = ([1, 2, 3], 0)
        for event in ("normal", "start_hot", "sleep", "wake", "thermal", "error", "signal", "gap", "wall"):
            with self.subTest(event=event), patch("delta_supervisor.observation") as observe, \
                    patch("delta_supervisor.time") as clock:
                clock.monotonic_ns.return_value = clock.time_ns.return_value = GAP
                window = Window(10*GAP)
                observe.return_value = (base[0], 1) if event == "start_hot" else base
                self.assertEqual(bool(window.sample()), event != "start_hot")
                observe.return_value = {"sleep": ([2, 2, 3], 0), "wake": ([1, 2, 4], 0),
                                        "thermal": (base[0], 2)}.get(event, base)
                if event == "error":
                    observe.side_effect = OSError
                if event == "signal":
                    window.interrupt()
                clock.time_ns.return_value = 2*GAP if event == "wall" else GAP+1
                clock.monotonic_ns.return_value = 2*GAP if event == "gap" else GAP+1
                self.assertEqual(bool(window.sample()), event == "normal")
                if event != "normal":
                    self.assertIsNone(window.sample())

    def test_only_parent_can_seal_after_observed_exit(self):
        import io
        import json
        import os
        import subprocess
        from unittest.mock import Mock
        from delta_supervisor import FRAME, supervise

        def finish(rows, rc, *, late=False, veto=False, leftover=False, hang=False, closed=False):
            monitor = Mock(stop=False)
            pulse = FRAME.pack(1, 1)
            monitor.sample.side_effect = ([None if veto else pulse] if closed or veto else []) + [
                None if late else pulse]
            proc, directory = Mock(), Mock()
            proc.poll.return_value = None if veto or closed else rc
            timeout = subprocess.TimeoutExpired("stub", 1)
            proc.wait.side_effect = ([timeout] if veto or closed else []) + [timeout if hang else rc]
            directory.iterdir.return_value = iter([1] if leftover else [])
            stats = io.BytesIO(b"".join(json.dumps(r).encode()+b"\n" for r in rows))
            control = io.BytesIO()
            reader, writer = os.pipe()
            with os.fdopen(reader, "rb") as pipe:
                if closed:
                    pipe.close()
                code = supervise(monitor, proc, writer, stats, control, directory)
                if not closed:
                    self.assertEqual(pipe.read(), bytes(FRAME.size) if veto else b"")
            events = [json.loads(line)["stage"] for line in control.getvalue().splitlines()]
            self.assertEqual(stats.getvalue().count(b'"released"'), int(code == 0))
            if hang:
                self.assertEqual(events[-1], "exit_unknown")
            return code

        with self.control() as probe:
            self.pulse()
            self.assertEqual(probe.run(), 0)
            rows = self.rows
        self.assertEqual(finish(rows, 0), 0)
        self.assertEqual(finish(rows, 0, closed=True), 0)
        self.assertEqual(finish(rows[:-1], 0, closed=True), 1)
        self.assertEqual(finish(rows, 0, closed=True, late=True), 2)
        self.assertEqual(finish(rows, 0, closed=True, veto=True), 2)
        self.assertEqual(finish(rows, 0, closed=True, hang=True), 1)
        self.assertEqual(finish(rows, 0, late=True), 2)
        self.assertEqual(finish(rows, 0, veto=True), 2)
        self.assertEqual(finish(rows, 0, leftover=True), 1)
        self.assertEqual(finish(rows, 1), 1)
        self.assertEqual(finish(rows, 0, hang=True, veto=True), 1)
        for missing in (0, 1, 56, 61, 62, 63):
            self.assertEqual(finish(rows[:missing]+rows[missing+1:], 0), 1)
        incomplete = [rows[0], {**rows[1], "counts": {}}, *rows[2:]]
        self.assertEqual(finish(incomplete, 0), 1)
        with self.control() as probe:
            self.halt()
            self.assertEqual(probe.run(), 2)
            self.assertEqual(finish(self.rows, 2, veto=True), 2)
            for phase in ("stop_requested", "stop_confirmed", "drain", "resources", "stopped"):
                self.assertEqual(finish([r for r in self.rows if r["stage"] != phase], 2, veto=True), 1)


class ProbeDelivery(unittest.TestCase):
    """Keep the HTTP adapter intact. Control when the in-process writer publishes its receipt."""

    def test_turn_before_target(self):
        self.check_orders("target", 25)

    def test_target_before_adoption(self):
        self.check_orders("draft", 5)

    def check_orders(self, stage, limit):
        for order in ("registered", "body_first", "just_before", "equal", "missing", "close", "replace"):
            with self.subTest(order=order):
                self.exercise(stage, limit, order)

    def exercise(self, stage, limit, order):
        from types import SimpleNamespace
        from delta_cases import cases
        from delta_client import Client
        from preview_delta_probe import Stop, expected_card, inspect_card

        case = next(c for c in cases() if c.id == "P1")
        with setup() as (c, fake, clock), ThreadPoolExecutor(1) as pool:
            d, lab = c.server.delta, c.server.lab
            c.open()
            obs = SimpleNamespace(heard=fake.speech, hint=fake.hint)
            stale, parked = threading.Event(), threading.Event()
            registered = {name: threading.Event() for name in ("target", "draft")}
            issued, calls, waits = {}, [], []
            publish, send = d.delivered, c.request
            changed = d.delivery
            wait = changed.wait

            def writer(session, ref):
                if session != c.session:
                    return publish(session, ref)
                phase = d.current.stage
                issued[phase] = (session, ref)
                if phase != stage or order == "registered":
                    publish(session, ref)
                registered[phase].set()

            def request(op, *args, **kwargs):
                calls.append(op)
                status, value = send(op, *args, **kwargs)
                if status == 200 and op in ("turn", "target"):
                    if not registered[value["kind"]].wait(5):
                        raise AssertionError("writer did not reach the barrier")
                return status, value

            def waiting(timeout=None):
                waits.append(timeout)
                parked.set()
                if order == "missing":
                    self.assertEqual(len(waits), 1)
                    return False  # The original remaining budget elapsed with no callback.
                return wait(timeout)

            with patch.object(changed, "wait", waiting), \
                    patch.object(d, "delivered", writer), patch.object(c, "request", request):
                out = c.turn()
                row = dict(durations={})
                work = pool.submit(inspect_card, case, row, c, out, obs, stale, True)
                work.add_done_callback(lambda _: parked.set())
                self.assertTrue(parked.wait(8))
                if order != "registered":
                    self.assertTrue(waits, f"advanced before delivery: {calls}")
                    self.assertEqual(waits[0], 3)  # Heartbeat is the earliest original cutoff.
                    self.assertEqual(calls, ["turn"] if stage == "target" else ["turn", "target"])
                    if order in ("close", "replace"):
                        c.close()
                        if order == "replace":
                            other = Client(c.server)
                            other.open()
                        publish(*issued[stage])  # Late callback cannot enable another session.
                    elif order != "missing":
                        for t in range(2, limit, 2):
                            clock.now = t
                            self.assertEqual(c.post("live")[0], 200)
                        clock.now = {"just_before": limit-.001, "equal": limit}.get(order, limit-1)
                        publish(*issued[stage])
                else:
                    self.assertFalse(waits)

                accepted = order in ("registered", "body_first", "just_before")
                if accepted:
                    work.result(6)
                    self.assertEqual(row["durations"]["proposal"]["returned"],
                                     round(clock.now*1000) if stage == "draft" else 0)
                else:
                    with self.assertRaisesRegex(Stop, "unproven_return"):
                        work.result(4)
                if order == "replace":
                    self.assertEqual(other.post("live")[0], 200)
                    other.close()
                self.assertEqual(calls.count("turn"), 1)
                self.assertEqual(calls.count("target"), int(accepted or stage == "draft"))
                self.assertEqual(calls.count("action"), int(accepted))
                self.assertEqual(lab.revision, c.revision + int(accepted))
                self.assertEqual(lab.spec, expected_card(case) if accepted else card(case.limit))
                self.assertEqual(len(fake.calls), 1)
                self.assertEqual(len(fake.seen), 1)


class ServiceClocks(unittest.TestCase):
    """Faults affect exactly one local reading, never the HTTP payload or other threads."""

    def exercise(self, c, clock, op, point, value=None, delay=None):
        from delta_http import DeltaHandler
        from preview_delta import Expired

        service = c.server.delta
        clock.now += 40
        start = clock.now
        c.open()
        choice = c.turn() if op == "target" else None
        flags = threading.local()
        done = threading.Event()
        start_post, body = DeltaHandler.do_POST, DeltaHandler.body
        reply, finish, action = DeltaHandler.reply, DeltaHandler.finish, getattr(service, op)
        hits, codes, renewals = [], [], []

        def stamp():
            if getattr(flags, "armed", False):
                flags.armed = False
                hits.append(service.gate.locked())
                if isinstance(value, Exception):
                    raise value
                return start + value
            return clock()

        def slow():
            limit = 25 if op == "turn" else 5
            for t in range(2, limit, 2):
                clock.now = start + t
                try:
                    service.live(c.session, c.revision)
                except Expired:
                    return
                renewals.append(t)
            clock.now = start + limit + delay

        def entering(h):
            flags.armed = point == "received"
            return start_post(h)

        def reading(h, *args):
            data = body(h, *args)
            if point == "body":
                slow()
            return data

        def business(**kw):
            result = action(**kw)
            flags.armed = point == "returning"
            return result

        def writing(h, status, payload):
            codes.append(status)
            if status == 200 and delay is not None and point != "body":
                slow()
            reply(h, status, payload)
            flags.armed = point == "returned"

        def complete(h):
            finish(h)
            done.set()

        with patch.object(service, "clock", stamp), patch.object(service, op, business), \
                patch.object(DeltaHandler, "do_POST", entering), patch.object(DeltaHandler, "body", reading), \
                patch.object(DeltaHandler, "reply", writing), patch.object(DeltaHandler, "finish", complete):
            code, out = c.post("target", target_ref=choice["target_ref"]) if choice else c.binary()
            self.assertTrue(done.wait(4))
        self.assertEqual(codes, [code])
        if point == "body":
            self.assertEqual(len(renewals), 12 if op == "turn" else 2)
        good = (value is None or value == 0) and (delay is None or delay < 0)
        self.assertEqual(bool(service.ready_ref()), good)
        self.assertEqual(c.post("live")[0], 200 if good else 409)
        if point in ("received", "returning", "returned"):
            self.assertEqual(hits, [True])
        if point == "returned" or good:
            self.assertEqual(code, 200)
        else:
            self.assertEqual(code, 409)
        if not good:
            self.assertIsNone(service.current)
            self.assertNotIn("adopt_delta", c.state()["actions"])
            if "draft_ref" in out:
                self.assertEqual(c.publish(out)[0], 409)
        self.assertEqual(c.server.lab.revision, c.revision)
        self.assertFalse(c.server.lab.keep)

    def test_received_spikes_and_concurrent_healthy_reads(self):
        with setup() as (c, _, clock):
            for op in ("turn", "target"):
                for value, delay in ((0, None), (-1, None), (float("nan"), None),
                                     (1, 0), (float("inf"), 0), (float("nan"), 0.001)):
                    with self.subTest(op=op, value=value, delay=delay):
                        try:
                            self.exercise(c, clock, op, "received", value, delay)
                        finally:
                            c.close()
                for delay in (-.001, 0, .001):
                    with self.subTest(op=op, delay=delay):
                        try:
                            self.exercise(c, clock, op, "body", delay=delay)
                        finally:
                            c.close()

    def test_single_fault_at_write_boundaries(self):
        with setup() as (c, _, clock):
            for op in ("turn", "target"):
                for point in ("returning", "returned"):
                    for fault in (-1, float("nan"), OSError("clock")):
                        with self.subTest(op=op, point=point, fault=fault):
                            try:
                                self.exercise(c, clock, op, point, fault)
                            finally:
                                c.close()

    def test_queue_start_and_live_have_the_same_clock_guard(self):
        from preview_delta import Expired
        from unittest.mock import MagicMock

        with setup() as (c, _, clock):
            service, lab = c.server.delta, c.server.lab
            for point in ("queue", "started", "live", "poll"):
                with self.subTest(point=point):
                    clock.now += 40
                    c.open()
                    if point == "poll":
                        with patch.object(service, "clock", return_value=float("-inf")):
                            self.assertNotIn("adopt_delta", c.state()["actions"])
                            self.assertIsNone(service.current)
                            c.close()
                        self.assertIsNone(service.current)
                        continue
                    if point == "live":
                        with patch.object(service, "clock", return_value=None):
                            self.assertEqual(c.post("live")[0], 409)
                    else:
                        choice = c.turn()
                        original, lock = service._consume, lab.lock
                        proxy, armed, hits = MagicMock(), threading.local(), []

                        def consume(*args):
                            out = original(*args)
                            armed.bad = point == "queue"
                            return out

                        def enter():
                            lock.acquire()
                            armed.bad = point == "started"

                        def read():
                            if getattr(armed, "bad", False):
                                armed.bad = False
                                hits.append(service.gate.locked())
                                return clock.now - 1
                            return clock.now

                        proxy.__enter__.side_effect = enter
                        proxy.__exit__.side_effect = lambda *_: lock.release()
                        with patch.object(service, "clock", read), patch.object(service, "_consume", consume), \
                                patch.object(lab, "lock", proxy):
                            with self.assertRaises(Expired):
                                service.target(c.session, c.revision, choice["target_ref"], clock.now, {})
                        self.assertEqual(hits, [True])
                    self.assertIsNone(service.current)
                    self.assertEqual(c.post("live")[0], 409)
                    self.assertEqual(lab.revision, c.revision)
                    c.close()
