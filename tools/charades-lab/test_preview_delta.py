"""A: real loopback, temporary Git, independent doubles for the prior publication and models."""

import http.client
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

from delta_cases import BLUE, GREEN, GIT_FAULTS, GIT_STAGES, cases
from delta_fixture import JSX, card, published
from preview_recall import PROMPT
from provider import LabError
from delta_client import Client
from delta_http import experiment
from delta_media import evidence


class Clock:
    now = 0

    def __call__(self):
        return self.now


class Fake:
    def __init__(self):
        self.speech, self.hint = BLUE, "任务名称过长"
        self.calls, self.seen = [], []

    def decode(self, pcm):
        self.calls.append(len(pcm))
        return self.speech

    def __call__(self, turn, **request):
        self.seen.append(request)
        yield self.hint


@contextmanager
def setup(**options):
    fake, clock = Fake(), Clock()
    with published(**options) as lab, experiment(lab, fake.decode, fake, clock=clock) as server:
        yield Client(server), fake, clock


class MacFrames(unittest.TestCase):
    def test_p_y_n_matrix(self):
        for limit in (10, 20):
            with setup(limit=limit) as (c, fake, _):
                lab = c.server.lab
                before = lab.diff
                for case in cases():
                    if case.limit != limit:
                        continue
                    with self.subTest(case=case.id):
                        fake.speech = case.speech
                        region, frame = evidence(case.scene)
                        fake.hint = case.injected or {
                            "length": "任务名称过长", "duplicate": "任务名称已存在",
                            "similar": "任务名称已存档", "control": "确认运行",
                        }.get(case.scene, "看不到")
                        fake.calls.clear()
                        fake.seen.clear()
                        c.open()
                        old = c.revision
                        out = c.turn(region, frame)
                        self.assertEqual(out["kind"], case.kind)
                        self.assertEqual(len(fake.calls), 1)
                        self.assertEqual(len(fake.seen), case.vision)
                        if fake.seen:
                            args = fake.seen[0].copy()
                            self.assertTrue(args.pop("image"))
                            self.assertEqual(args, dict(text=PROMPT, audio=b"", history=[],
                                                       phase="PREVIEW_ALIGN", iteration=1))
                        self.assertEqual(lab.spec, card(limit))
                        self.assertEqual(lab.revision, old)
                        if case.kind != "target":
                            self.assertEqual(set(out), {"kind", "revision", "iteration"})
                            self.assertEqual(c.post("target", target_ref="a"*48)[0], 409)
                            continue
                        self.assertEqual((out["heard"], out["target"], out["region"], out["color"]),
                                         (case.speech, case.scene, "middle", case.outcome))
                        self.assertNotIn("adopt_delta", c.state()["actions"])
                        draft = c.target(out)
                        expected = card(limit)
                        label = "超长" if case.scene == "length" else "重名"
                        color = "深蓝色" if case.outcome == "deep_blue" else "深绿色"
                        for key in ("behavior", "acceptance"):
                            expected[key] = expected[key].replace(label+"提示文字为红色", label+"提示文字为"+color)
                        self.assertEqual(draft["spec"], expected)
                        self.assertEqual(lab.spec, card(limit))
                        self.assertIn("adopt_delta", c.state()["actions"])
                        self.assertEqual(c.adopt(draft)["phase"], "AWAITING_APPROVAL")
                        self.assertEqual((lab.revision, lab.spec, lab.applied), (old+1, expected, card(limit)))
                        self.assertEqual((lab.diff, lab.iteration), (before, 1))
                        self.assertEqual(lab.provider.calls, ["SPEC_DRAFTING", "EXECUTING"])
                        lab.action(dict(action="resume", revision=lab.revision))
                        self.assertEqual(lab.spec, card(limit))
                        self.assertEqual(lab.diff, before)


class PreviewTests(unittest.TestCase):
    def test_n11_pauses_only_between_complete_components(self):
        with setup() as (c, fake, _):
            for word, expected in (
                ("改成，十五", "clarify_number"), ("改成 15。", "clarify_number"),
                ("改成, 十五还是五十个字", "clarify_number"),
                ("改成十，五", "unsupported"), ("改成1，5", "unsupported"),
                ("改成，15%", "unsupported"), ("改成，-15秒", "unsupported"),
                ("改成，1.5秒", "unsupported"), ("改成，10到20个字", "unsupported"),
                ("改成，十五，确认编码", "ignored"), ("改成，十五，先停下", "ignored"),
            ):
                with self.subTest(word=word):
                    fake.speech = word
                    c.open()
                    out = c.turn()
                    self.assertEqual(out, dict(kind=expected, revision=c.revision, iteration=1))
                    self.assertIsNone(c.server.delta.current)
                    self.assertEqual(c.server.lab.spec, card())
                    self.assertFalse(fake.seen)

    def test_j4_n_z5_reject_without_vision(self):
        with setup() as (c, fake, _):
            for word in ("深绿色", "十五", "重名提示", BLUE.replace("别动", "也改"), BLUE+"，确认提交"):
                c.open()
                fake.speech = word
                self.assertEqual(c.turn()["kind"], "ignored" if "确认" in word else "unsupported")
            self.assertFalse(fake.seen)

    def test_k_reidentify_only_after_new_grant_and_no_replay(self):
        with setup() as (c, fake, _):
            for why in ("button", "voice"):
                for stage in ("target", "draft"):
                    c.open()
                    fake.speech = BLUE
                    out = c.turn()
                    if stage == "draft":
                        draft = c.target(out)
                    if why == "button":
                        c.close()
                    else:
                        c.server.delta.invalidate()
                    self.assertEqual(c.post("target", target_ref=out["target_ref"])[0], 409)
                    if stage == "draft":
                        self.assertEqual(c.publish(draft)[0], 409)
                    c.open()
                    fake.speech = "不对，深绿色"
                    self.assertEqual(c.turn()["kind"], "unsupported")
            c.open()
            fake.speech = "不对，" + GREEN
            self.assertEqual(c.post("target", target_ref="d"*48)[0], 409)
            out = c.turn()
            draft = c.target(out)
            self.assertEqual(c.post("target", target_ref=out["target_ref"])[0], 409)
            self.assertEqual(draft["color"], "deep_green")
            with ThreadPoolExecutor(2) as pool:
                codes = sorted(pool.map(lambda _: c.publish(draft)[0], range(2)))
            self.assertEqual(codes, [200, 409])
            self.assertEqual(c.state()["revision"], c.revision+1)
            self.assertEqual(c.publish(draft)[0], 409)
            self.assertEqual(c.state()["spec"], draft["spec"])

    def test_mixed_headers_rejected_in_both_directions_on_isolated_listener(self):
        # Only the isolated listener is under test, not the old daily handlers.
        with setup() as (c, fake, _):
            c.open()
            for key in ("Recall", "Notes", "Prefer-ASR", "ASR-Chat", "ASR-Check",
                        "ASR-Answer", "Voice", "Partial", "Turn", "Chunk"):
                header = {"X-Lab-" + key: "middle" if key == "Recall" else "1"}
                self.assertEqual(c.binary(extra=header)[0], 400)
            server = c.server
            headers = {"Host": server.host, "Origin": server.origin, "X-Lab-Token": server.token,
                       "Content-Type": "application/octet-stream", "X-Lab-Revision": str(c.revision),
                       "X-Lab-Delta-Region": "none"}
            for path in ("/speech", "/utterance", "/realtime/turn", "/realtime/caption"):
                conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                try:
                    conn.request("POST", path, bytes(640), headers)
                    self.assertEqual(conn.getresponse().status, 403)
                finally:
                    conn.close()
            self.assertFalse(fake.calls or fake.seen)
            self.assertEqual(server.lab.spec, card())
            self.assertEqual(server.lab.revision, c.revision)
            self.assertEqual(c.turn()["kind"], "target")  # Same session works on its own route.
            self.assertEqual((fake.calls, len(fake.seen)), ([640], 1))

    def test_strict_routes_and_media(self):
        with setup() as (c, fake, _):
            self.assertTrue(c.state()["preview_delta"])
            body = dict(revision=c.server.lab.revision)
            for extra in (dict(files=[]), dict(approve=True), dict(revision=True), dict(revision=2**53)):
                self.assertEqual(c.request("prepare", body | extra)[0], 400)
            for raw in (b'{"revision":1,"revision":1}', b'[]', b'\xff', b" "*513):
                self.assertEqual(c.request("prepare", raw, mime="application/json")[0], 400)
            for field in ("Host", "Origin", "X-Lab-Token", "Content-Type"):
                self.assertEqual(c.request("prepare", body, {field: "wrong"})[0], 403)
            c.open()
            for key in ("X-Lab-Recall", "X-Lab-Notes", "Content-Encoding", "Transfer-Encoding"):
                self.assertEqual(c.binary(extra={key: "1"})[0], 400)
            for key, value in (("Width", "0"), ("Height", "481"), ("Delta-Region", "unknown"),
                               ("Revision", "0"), ("Session", "abc")):
                self.assertEqual(c.binary(extra={"X-Lab-"+key: value})[0], 400)
            for count in (0, 1, 384001, 384002):
                status, error = c.binary(pcm=bytes(count))
                self.assertEqual(status, 400)
                if count > 384000:
                    self.assertEqual(error, {"error": "整段录音超过 12 秒，本次未采用"})
            self.assertFalse(fake.calls)
            for n in (191999, 192000):
                self.assertEqual(c.binary(pcm=bytes(n*2))[0], 200)
                c.close()
                c.open()
            self.assertEqual(fake.calls, [383998, 384000])
            draft = c.target(c.turn())
            for key in ("text", "spec", "proof", "notes", "diff"):
                self.assertEqual(c.publish(draft, **{key: "forged"})[0], 400)
            self.assertEqual(c.server.lab.phase, "PREVIEW_ALIGN")

    def test_wrong_mount_on_bound_runtime_is_terminal(self):
        for stage in ("prepare", "loaded", "bound", "open", "target", "draft"):
            with self.subTest(stage=stage), setup() as (c, fake, _):
                d, lab = c.server.delta, c.server.lab
                c.prepare()
                other = ("0" if c.mount[0] != "0" else "1") + c.mount[1:]
                if stage == "loaded":
                    c.prove()
                if stage in ("bound", "open", "target", "draft"):
                    c.mounted()
                if stage in ("open", "target", "draft"):
                    c.activate()
                if stage in ("target", "draft"):
                    choice = c.turn()
                if stage == "draft":
                    shown = c.target(choice)
                d.loaded(other, lab.runtime, None)
                if stage == "prepare":
                    c.prove()  # A later matching event cannot undo the mismatch.
                self.assertIsNone(d.current)
                self.assertEqual(c.post("mounted", mount=c.mount)[0], 409)
                self.assertEqual(c.post("open", mount=c.mount)[0], 409)
                if stage == "draft":
                    self.assertEqual(c.publish(shown)[0], 409)
                if stage == "target":
                    self.assertEqual(c.post("target", target_ref=choice["target_ref"])[0], 409)
                self.assertIsNone(d.current)
                self.assertEqual(len(fake.calls), int(stage in ("target", "draft")))
                self.assertEqual(lab.spec, card())
                self.assertFalse(lab.keep)

    def test_wrong_load_is_distinct_from_an_unrelated_old_request(self):
        with setup() as (c, fake, _):
            c.prepare()
            old_session, old_mount = c.session, c.mount
            c.close()
            c.prepare()
            c.server.delta.loaded(old_mount, object(), "old publication")
            self.assertEqual(c.post("mounted", session=old_session, mount=old_mount)[0], 409)
            c.mounted()
            self.assertEqual(c.post("open", session=old_session, mount=old_mount)[0], 409)
            c.activate()
            self.assertEqual(c.post("live")[0], 200)
            self.assertFalse(fake.calls)

            c.close()
            for op in ("mounted", "open"):
                c.prepare()
                if op == "mounted":
                    c.prove()
                else:
                    c.mounted()
                self.assertEqual(c.post(op, mount=old_mount)[0], 409)
                self.assertIsNone(c.server.delta.current)

    def test_poll_is_authenticated_and_never_renews(self):
        with setup() as (c, fake, clock):
            c.open()
            clock.now = 2.999
            for name, value in (("Host", c.server.host), ("Origin", c.server.origin),
                                ("X-Lab-Token", c.server.token)):
                for extra in ({name: "wrong"}, {name.lower(): value}):
                    self.assertEqual(c.request("state", None, extra)[0], 403)
            self.assertEqual(c.state(), c.server.lab.state() | {"preview_delta": True})
            clock.now = 3
            self.assertEqual(c.post("live")[0], 409)
            self.assertFalse(fake.calls or fake.seen)

    def test_state_stays_readable_after_binding_changes(self):
        with setup() as (c, _, _):
            lab, delta = c.server.lab, c.server.delta
            for stage in ("prepared", "bound", "open", "target", "draft"):
                for field in ("generation", "revision", "url", "running"):
                    with self.subTest(stage=stage, field=field):
                        c.prepare()
                        if stage != "prepared":
                            c.mounted()
                        if stage not in ("prepared", "bound"):
                            c.activate()
                        if stage in ("target", "draft"):
                            answer = c.turn()
                        if stage == "draft":
                            shown = c.target(answer)
                            self.assertIn("adopt_delta", c.state()["actions"])
                        owner = lab if field == "revision" else lab.runtime
                        value = getattr(owner, field)
                        setattr(owner, field, {"running": False, "url": ""}.get(field, 999))
                        try:
                            original = lab.state()
                            self.assertEqual(c.request("state", None), (200, original | {"preview_delta": True}))
                        finally:
                            setattr(owner, field, value)
                        self.assertIsNone(delta.current)
                        self.assertEqual(c.post("live")[0], 409)
                        if stage == "draft":
                            self.assertEqual(c.publish(shown)[0], 409)
                        elif stage == "target":
                            self.assertEqual(c.post("target", target_ref=answer["target_ref"])[0], 409)
                        self.assertFalse(lab.keep)
                        self.assertEqual(lab.spec, card())

    def test_excess_audio_receives_the_limit_message_and_duplicate_headers_fail(self):
        with setup() as (c, fake, _):
            c.open()
            for i in range(30):
                with self.subTest(i=i):
                    frame = (480, 480, bytes(480*480*3)) if i % 2 else (1, 1, bytes(3))
                    code, body = c.binary(frame=frame, pcm=bytes(384002))
                    self.assertEqual((code, body), (400, {"error": "整段录音超过 12 秒，本次未采用"}))
            # HTTPConnection sends both original and lowercase keys on the wire.
            for key, value in (("x-lab-delta-region", "middle"), ("x-lab-width", "1"),
                               ("x-lab-session", c.session), ("x-lab-revision", str(c.revision))):
                with self.subTest(key=key):
                    self.assertEqual(c.binary(extra={key: value})[0], 400)
            for key, value in (("host", c.server.host), ("origin", c.server.origin),
                               ("x-lab-token", c.server.token), ("content-type", "application/octet-stream")):
                self.assertEqual(c.binary(extra={key: value})[0], 403)
            self.assertFalse(fake.calls or fake.seen)
            for region, frame in (("none", None), ("middle", (480, 480, bytes(480*480*3)))):
                code, body = c.binary(region, frame, pcm=bytes(416000))
                self.assertEqual((code, body), (400, {"error": "整段录音超过 12 秒，本次未采用"}))
                self.assertEqual(c.binary(region, frame, pcm=bytes(384000))[0], 200)
                c.close()
                c.open()
            self.assertEqual((fake.calls, len(fake.seen)), ([384000, 384000], 1))

    def test_publication_and_replay(self):
        with setup() as (c, fake, _):
            c.prepare()
            self.assertEqual(c.post("open", mount=c.mount)[0], 409)
            self.assertEqual(c.post("live")[0], 409)
            self.assertEqual(c.post("mounted", mount=c.mount)[0], 409)  # no controller receipt
            for why in ("missing_module", "ambiguous", "failed", "wrong_mount", "second_load"):
                c.prepare()
                c.prove(why)
                self.assertEqual(c.post("mounted", mount=c.mount)[0], 409)
            c.open()
            old = c.session
            self.assertEqual(c.post("open", mount=c.mount)[0], 409)
            self.assertEqual(c.post("mounted", mount=c.mount)[0], 409)
            self.assertEqual(c.request("prepare", dict(revision=c.revision))[0], 409)
            c.close()
            c.open()
            self.assertEqual(c.request("close", dict(session=old))[0], 200)
            self.assertEqual(c.post("live")[0], 200)
            self.assertEqual(c.post("live", session=old)[0], 409)
            self.assertFalse(fake.calls)

    def test_g1_deadlines(self):
        with setup() as (c, _, clock):
            for delay in (4.999, 5, 5.001):
                c.prepare()
                c.prove()
                clock.now += delay
                self.assertEqual(c.post("mounted", mount=c.mount)[0], 200 if delay < 5 else 409)
                c.close()
            for delay in (59.999, 60, 60.001):
                c.prepare()
                c.mounted()
                clock.now += delay
                self.assertEqual(c.post("open", mount=c.mount)[0], 200 if delay < 60 else 409)
                c.close()
            for delay in (2.999, 3, 3.001):
                c.open()
                clock.now += delay
                self.assertEqual(c.post("live")[0], 200 if delay < 3 else 409)
                c.close()
            for at in (299.999, 300, 300.2):
                origin = clock.now
                c.prepare()
                c.mounted()
                clock.now = origin + 20
                c.activate()
                for sec in range(21, 291):
                    clock.now = origin + sec
                    c.server.delta.live(c.session, c.revision)
                draft = c.target(c.turn())
                for sec in range(291, 300):
                    clock.now = origin + sec
                    c.server.delta.live(c.session, c.revision)
                clock.now = origin + at
                self.assertEqual(c.publish(draft)[0], 200 if at < 300 else 409)
                if at < 300:
                    lab = c.server.lab
                    lab.action(dict(action="resume", revision=lab.revision))
                c.close()
            for position in ("target", "draft"):
                c.open()
                out = c.turn()
                if position == "draft":
                    draft = c.target(out)
                for _ in range(29):
                    clock.now += 1
                    c.server.delta.live(c.session, c.revision)
                clock.now += 1
                code = (c.post("target", target_ref=out["target_ref"]) if position == "target"
                        else c.publish(draft))[0]
                self.assertEqual(code, 409)

    def test_g4_real_git_faults(self):
        for point in GIT_STAGES:
            for fault in GIT_FAULTS:
                with self.subTest(point=point, fault=fault), setup() as (c, fake, _):
                    lab = c.server.lab

                    def corrupt(stage):
                        if point != stage:
                            return
                        if fault == "drift":
                            (lab.task.path / JSX).write_text("drift")
                        elif fault == "mismatch":
                            lab.task.preview += "!"
                        else:
                            def fail():
                                lab.task.can_discard = False
                                raise LabError("private marker")
                            lab.task.current = fail

                    c.server.delta.observe = corrupt
                    if point == "prepare":
                        code, payload = c.request("prepare", {"revision": lab.revision})
                    elif point == "open":
                        c.prepare()
                        c.mounted()
                        code, payload = c.post("open", mount=c.mount)
                    else:
                        c.open()
                        out = c.turn()
                        if point == "adopting":
                            code, payload = c.publish(c.target(out))
                        else:
                            code, payload = c.post("target", target_ref=out["target_ref"])
                    self.assertEqual(code, 409)
                    self.assertNotIn("private marker", json.dumps(payload))
                    self.assertTrue(lab.keep)
                    self.assertFalse(lab.task.can_discard)
                    self.assertEqual((lab.phase, lab._actions()), ("FAILED", []))
                    self.assertEqual(c.request("prepare", {"revision": lab.revision})[0], 409)
                    self.assertEqual(len(fake.calls), int(point not in ("prepare", "open")))
