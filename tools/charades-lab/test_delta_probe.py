"""Offline checks of the measuring instrument. These results never count as B."""

import json
import unittest
from array import array
from unittest.mock import patch

from delta_cases import BLUE, cases
from delta_extra import additional
from delta_score import score_speech
from preview_delta_probe import Stop, render, trial

FIXED = {case.id: case for case in cases()}
SIGNAL = array("h", (10000, -10000)*6400).tobytes()


class ProbeTests(unittest.TestCase):
    def test_measurements_stop_on_invalid_time_or_incomplete_delivery(self):
        from preview_delta_probe import Measurements, proof

        for fault in (9, True, None, float("nan"), float("inf"), float("-inf"), OSError("read")):
            with self.subTest(fault=fault):
                with patch("preview_delta_probe.time.monotonic", side_effect=[10, 10, fault, 11]):
                    timer = Measurements()
                    self.assertEqual(timer(), timer())
                    with self.assertRaisesRegex(Stop, "clock_mismatch"):
                        timer()
                    with self.assertRaisesRegex(Stop, "clock_mismatch"):
                        timer()
        fields = ("received", "queued", "started", "returning", "returned")
        times = dict(zip(fields, (0, 1, 2, 3, 4.999)))
        self.assertEqual(proof(times)["returned"], 4999)
        for key in fields:
            for bad in (None, True, float("nan"), float("inf"), float("-inf")):
                with self.subTest(key=key, bad=bad), self.assertRaisesRegex(Stop, "unproven_return"):
                    proof({**times, key:bad})
        for bad in (dict(list(times.items())[:-1]), {**times, "received":2}, {**times, "returned":5}):
            with self.assertRaisesRegex(Stop, "unproven_return"):
                proof(bad)

    def test_worker_clock_fault_is_sticky_but_does_not_block_close(self):
        from types import SimpleNamespace
        from preview_delta_probe import Meter, Measurements, Observe

        row = dict(counts={"asr": 0}, durations={})
        timer = Measurements()
        client = Meter(SimpleNamespace(delta=SimpleNamespace(clock_fault=False)), row, timer)
        worker = Observe(lambda _: "unused", None, row, b"test", None, timer)
        with patch("preview_delta_probe.time.monotonic", side_effect=[1, 0]):
            with self.assertRaisesRegex(Stop, "clock_mismatch"):
                worker.asr(b"test")
        with patch("delta_client.Client.request", return_value=(200, {})) as send:
            with self.assertRaisesRegex(Stop, "clock_mismatch"):
                client.request("action", {})
            self.assertEqual(client.request("close", {})[0], 200)
            send.assert_called_once_with("close", {})
        self.assertEqual(row["durations"], {})

    def test_proposal_proof_must_precede_adoption(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from preview_delta_probe import inspect_card, expected_card, card, LABELS

        case = FIXED["P1"]
        lab = SimpleNamespace(diff="frozen", revision=3, spec=card(case.limit))
        c = Mock(revision=3, server=SimpleNamespace(lab=lab))
        observed = SimpleNamespace(heard=BLUE, hint=LABELS[case.scene])
        out = dict(heard=BLUE, region="middle", target=case.scene, color=case.outcome, target_ref="t")
        c.target.return_value = dict(spec=expected_card(case), target=case.scene, color=case.outcome,
                                     draft_ref="d")
        stale = Mock()
        stale.is_set.return_value = False
        # Both refs are ready, but an incomplete timing snapshot must still stop adoption.
        with patch("preview_delta_probe.delivery_proof", side_effect=[None, {}]), \
                self.assertRaisesRegex(Stop, "unproven_return"):
            inspect_card(case, dict(durations={}), c, out, observed, stale, True)
        c.target.assert_called_once_with(out)
        c.adopt.assert_not_called()

    def test_no_scoring_credit_for_losing_constraints(self):
        self.assertEqual(score_speech(FIXED["Y1"], "嗯刚才那个提示换成深蓝色其他提示别动。"), ("pause", True))
        for key, before, after in (
            ("Y1", "那个", "那个"), ("Y5", "不对，", ""), ("Y7", "也动", "别动"),
            ("Y8", "都改", "都别改"), ("Y9", "别换", "换"), ("Y12", "还是深绿色", ""),
            ("Y14", "1.5", "15"), ("Y14", "1.5", "1,5"), ("Y15", "先停下", ""),
            ("Y16", "确认编码", ""), ("P1", "深蓝色", "深，蓝色"), ("N11.4", "-", ""),
        ):
            case = FIXED[key]
            with self.subTest(key=key):
                actual = case.speech.replace(before, after)
                self.assertEqual(score_speech(case, actual)[1], before == after)
        self.assertEqual(score_speech(FIXED["Y14"], FIXED["Y14"].speech.replace("1.5", "一点五")),
                         ("equivalent", True))

    def test_anonymous_diagnostics_never_credit_or_echo(self):
        from delta_diagnostics import diagnose

        def check(key, heard, end=None):
            source = SIGNAL + bytes(19200) + SIGNAL
            return diagnose(FIXED[key], heard, source, 0, end or len(source)//2)

        y1, y15 = FIXED["Y1"], FIXED["Y15"]
        self.assertEqual(check("Y1", y1.speech)["pause"], "exact")
        self.assertEqual(check("Y1", y1.speech+"。")["pause"], "boundary")
        inside = y1.speech.replace("深蓝", "深，蓝")
        self.assertEqual(check("Y1", inside)["pause"], "inside")
        self.assertFalse(score_speech(y1, inside)[1])
        self.assertEqual(check("Y1", y1.speech.replace("，", "！"))["pause"], "punctuation")
        lost = check("Y1", y1.speech.replace("别动", "也动"))
        self.assertEqual((lost["scope"], lost["negative"]), ("present", "absent"))
        for key in ("opening", "deictic", "action", "color", "protection"):
            self.assertEqual(check("Y1", y1.speech)[key], "present")
        y = check("Y15", y15.speech)
        self.assertEqual((y["control"], y["vad"], y["join"]), ("present", "full", "full"))
        cut = check("Y15", y1.speech, len(SIGNAL)//2)
        self.assertEqual((cut["control"], cut["vad"], cut["join"]), ("absent", "trimmed", "trimmed"))
        self.assertEqual(check("Y15", y15.speech+"别动")["control"], "displaced")
        for key, actual, field, expected in (
            ("N11.3", "改成百分之十五", "quantity", "variant"),
            ("N11.3", "改成15", "marker", "absent"),
            ("N11.4", "改成负十五秒", "marker", "variant"),
            ("N11.4", "改成15秒", "marker", "absent"),
            ("N11.5", "改成15秒", "marker", "absent"),
            ("N11.6", "改成十到二十个字", "quantity", "variant"),
            ("N11.6", "改成十个字", "marker", "absent"),
            ("N11.6", "改成十到二十", "unit", "absent"),
            ("N12.1", BLUE, "negative", "present"),
            ("N12.2", BLUE, "scope", "absent"),
            ("N12.3", BLUE, "extra", "absent"),
            ("N12.4", BLUE, "named", "absent"),
            ("N12.5", FIXED["N12.5"].speech, "named", "present"),
        ):
            self.assertEqual(check(key, actual)[field], expected)
        for item in FIXED:
            for heard in ("", "陌生输入1234/hidden", FIXED[item].speech):
                marks = check(item, heard)
                self.assertTrue(set(marks.values()) <= {
                    "present", "variant", "absent", "displaced", "unknown", "full", "trimmed",
                    "exact", "boundary", "inside", "punctuation",
                })
                self.assertNotIn("hidden", json.dumps(marks))
        self.assertEqual(check("P1", BLUE), {})

    def test_y15_fixed_pause(self):
        with patch("preview_delta_probe.synthesize", return_value=bytes(32)+SIGNAL+bytes(64)):
            source = render(FIXED["Y15"])
        self.assertEqual(source, bytes(51200+32)+SIGNAL+bytes(19200)+SIGNAL+bytes(64+48000))

    def test_probe_records_failed_synthetic_turns_without_transcripts(self):
        for key, speech, kind, flag, value in (
            ("Y1", FIXED["Y1"].speech.replace("别动", "也动"), "unsupported", "negative", "absent"),
            ("Y15", FIXED["Y15"].speech.replace("别动", "也动"), "ignored", "join", "full"),
            ("N11.4", "改成15秒", "unsupported", "marker", "absent"),
            ("N12.3", BLUE+"，再改", "unsupported", "extra", "absent"),
        ):
            with self.subTest(key=key), patch("preview_delta_probe.synthesize", return_value=SIGNAL):
                row = dict(counts=dict(asr=0, vision=0), durations={})
                case = FIXED[key]
                failure = trial(case, row, render(case), {}, lambda _: speech, None)
                self.assertEqual((failure, row["stage"]), ("transcript", kind))
                self.assertEqual(row["diagnostics"][flag], value)
                self.assertEqual((row["counts"]["asr"], row["counts"]["vision"]), (1, 0))
                self.assertNotIn("target", row["counts"])
                self.assertNotIn("action", row["counts"])
                self.assertNotIn(speech, json.dumps(row, ensure_ascii=False))

    def test_loopback_probe_never_prints_replies_and_stops_on_misdirection(self):
        def perform(case, hint, speech=BLUE):
            def read(turn, **kwargs):
                yield hint

            row = dict(counts=dict(asr=0, vision=0), durations={})
            try:
                return trial(case, row, bytes(51200)+SIGNAL+bytes(48000), {}, lambda _: speech, read)
            except Stop:
                self.assertNotIn("target", row["counts"])
                self.assertNotIn("action", row["counts"])
                raise
            finally:
                self.assertEqual(row["counts"]["asr"], 1)
                self.assertEqual(row["counts"]["vision"], 1)
                for word in (BLUE, hint, "target_ref", "draft_ref"):
                    self.assertNotIn(word, json.dumps(row, ensure_ascii=False))

        self.assertIsNone(perform(FIXED["P1"], "任务名称过长"))
        for case in additional():
            self.assertIsNone(perform(case, "看不到"))
        with self.assertRaisesRegex(Stop, "wrong_target"):
            perform(FIXED["P1"], "任务名称已存在")
        with self.assertRaisesRegex(Stop, "unexpected_target"):
            perform(FIXED["N8.a"], "任务名称已存在")
        alternate = BLUE.replace("别动其他提示", "别的提示都别改")
        self.assertFalse(score_speech(FIXED["P1"], alternate)[1])
        with self.assertRaisesRegex(Stop, "unverified_intent"):
            perform(FIXED["P1"], "任务名称过长", alternate)
