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

    def test_y15_fixed_pause(self):
        with patch("preview_delta_probe.synthesize", return_value=bytes(32)+SIGNAL+bytes(64)):
            source = render(FIXED["Y15"])
        self.assertEqual(source, bytes(51200+32)+SIGNAL+bytes(19200)+SIGNAL+bytes(64+48000))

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
