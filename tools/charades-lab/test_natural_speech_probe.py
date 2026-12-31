"""A15 accounting with stub decoders and byte fixtures only."""

import base64
import json
import unittest
from unittest.mock import Mock, patch

import natural_speech_probe as probe


def fixture(raw=b"\0\1"):
    return [{"turns": [base64.b64encode(raw)], "chunks": ["AAE=", "AgM="]}, {"turns": []}]


class NaturalSpeechProbe(unittest.TestCase):
    def setUp(self):
        self.capture = self.enterContext(patch.object(probe, "capture", return_value=fixture()))
        listing = "\n".join(name + "    zh_CN    # sample" for name in probe.VOICES)
        self.voices = self.enterContext(patch.object(probe.subprocess, "check_output", return_value=listing))
        self.caption, self.first, self.second = (Mock(return_value="请把标题改成红色") for _ in range(3))
        self.enterContext(patch.object(probe, "load_captions", return_value=lambda: self.caption))
        self.load_first = self.enterContext(patch.object(probe, "load_decoder", return_value=self.first))
        self.load_second = self.enterContext(
            patch.object(probe.acoustic, "load_relistener", return_value=self.second)
        )

    def test_fixed_pairs_warm_once_then_reuse_pcm_and_last_caption(self):
        self.caption.side_effect = lambda pcm: "最后字幕" if pcm == b"\2\3" else "上一段"
        startup = {}
        rows = list(probe.samples(startup))
        self.assertEqual(len(rows), 32)
        self.assertEqual([r["id"] for r in rows], [
            f"V{i}-{voice}-{rate}" for i in range(1, 9)
            for voice in ("Tingting", "Eddy") for rate in (190, 245)
        ])
        self.assertEqual(self.capture.call_count, 32)
        self.capture.assert_any_call("嗯，给备注/加个长度限制", "Tingting", 190)
        self.assertEqual(rows[4]["reference"], "嗯，给备注加个长度限制")
        self.assertTrue(all(r["caption"] == "最后字幕" for r in rows))
        self.assertTrue(all(set(startup[k]) >= {"load_ms", "warmup_ms"} for k in probe.LAYERS))
        self.assertTrue(startup["second"]["drained"])
        self.assertEqual((self.first.call_count, self.second.call_count, self.caption.call_count), (33, 33, 65))
        self.assertIs(self.first.call_args.args[0], self.second.call_args.args[0])
        self.assertNotIn("pcm", rows[0])
        for r in rows:
            r["first"] = r["reference"]
        report = probe.report(rows)
        scores = report["groups"]["all"]["first"]
        self.assertEqual((scores["exact"], scores["errors"], scores["deletions"]), (32, 0, 0))
        for key, n in zip(probe.CHECKS, (32, 12, 8, 32, 12), strict=True):
            self.assertEqual(scores[key], {"correct": n, "n": n})
        self.assertEqual(report["pairs"]["second_only_wrong"], 28)
        self.assertIsNone(report["groups"]["long"]["first"]["p95_ms"])
        with self.assertRaises(ValueError):
            probe.report(rows[1:])
        with self.assertRaises(ValueError):
            probe.report(rows[:-1] + rows[:1])

    def test_split_truncation_capture_error_and_invalid_pcm_keep_cer_denominator(self):
        self.capture.side_effect = [
            [{"turns": ["AAE=", "AAE="]}], [{"turns": [""]}], [{"turns": []}],
            fixture(b"X"), TimeoutError("not for display"),
        ] + [fixture()] * 27
        self.first.return_value = "未公开合成词"
        self.second.side_effect = RuntimeError("not for display")
        self.caption.return_value = ""
        startup = {}
        report = probe.report(probe.samples(startup))
        self.assertEqual(report["pairs"]["incomplete"], 32)
        failed = report["groups"]["missing"]["first"]
        self.assertEqual((failed["n"], failed["cer"], failed["timed"]), (5, 1, 0))
        self.assertEqual(failed["deletions"], failed["chars"])
        self.assertEqual(report["groups"]["all"]["caption"]["missing"], 32)
        for key in ("vad.split", "vad.truncated", "vad.missing", "vad.invalid_pcm", "capture.timeout"):
            self.assertEqual(report["failures"][key], 1)
        output = json.dumps([startup, report], ensure_ascii=False)
        for raw in ("未公开合成词", "not for display", "把标题", "AAE="):
            self.assertNotIn(raw, output)

    def test_voice_and_model_absence_never_change_the_plan(self):
        self.voices.return_value = "Tingting zh_CN # sample"
        self.load_first.side_effect = ImportError("not available")
        startup = {}
        result = probe.report(probe.samples(startup))
        self.assertEqual(result["failures"]["capture.voice_unavailable"], 16)
        self.assertEqual(self.capture.call_count, 16)
        self.assertEqual(result["failures"]["first.unavailable"], 32)
        self.assertEqual(result["groups"]["all"]["second"]["missing"], 32)
        self.assertEqual(startup["first"], {"failure": "error"})
        self.assertEqual(self.second.call_count, 1)  # warmup only

    def test_mainland_voice_alias_keeps_the_frozen_say_argument(self):
        self.voices.return_value = (
            "Tingting (Chinese (China mainland))    zh_CN    # sample\n"
            "Eddy (Chinese (China mainland))        zh_CN    # sample\n"
            "Eddy (Chinese (Taiwan))                zh_TW    # sample"
        )
        self.assertEqual(probe._voices(), set(probe.VOICES))
        next(probe.samples())
        self.capture.assert_called_once_with(probe.TEXTS["V1"], "Tingting", 190)
        self.voices.return_value = "Tingting (Chinese (Taiwan)) zh_TW\nEddy zh_CN"
        self.assertEqual(probe._voices(), set())

    def test_duration_boundary_and_second_timeout_count(self):
        self.capture.side_effect = [fixture(bytes(384000)), fixture(bytes(384002))] + [fixture()] * 30
        self.second.side_effect = ["预热", "短句", "最后", "一段"] + ["标题"] * 30
        rows = list(probe.samples())
        self.assertEqual(rows[1]["second"], "最后一段")
        self.assertEqual([r["segments"] for r in rows[:2]], [1, 2])
        self.assertEqual(rows[0]["duration_ms"], 12000)
        self.assertGreater(rows[1]["duration_ms"], 12000)
        for index, row in enumerate(rows):
            row["first_ms"] = index + 1
        report = probe.report(rows)
        self.assertEqual(report["groups"]["long"]["first"]["n"], 1)
        self.assertEqual(report["groups"]["all"]["first"]["p95_ms"], 31)
        self.capture.side_effect = None
        self.second.side_effect = None
        with patch.object(probe.acoustic.Listener, "read", return_value=None), \
                patch.object(probe, "perf_counter", side_effect=(0, .01, 1, 1.02, 2, 4.1, 5, 5.1)):
            timeout = next(probe.samples())
        self.assertEqual(timeout["failures"]["second"], "timeout")
        self.assertEqual(timeout["second_ms"], 2100)

    def test_late_decoder_does_not_fill_a_timeout_or_start_a_second_call(self):
        release = probe.threading.Event()

        def slow(pcm):
            release.wait(1)
            return "迟到结果"

        listener = probe._listener(slow)
        models = {"second": listener}
        first = dict(first="请把标题改成红色", second=None, failures={})
        second = dict(first="请把标题改成灰色", second=None, failures={})
        try:
            with patch.object(probe.acoustic, "WAIT", .05):
                probe._recognize(first, fixture()[0], models)
                probe._recognize(second, fixture()[0], models)
            self.assertTrue(first["busy_after"])
            self.assertEqual(first["failures"]["second"], "timeout")
            self.assertEqual(second["failures"]["second"], "busy")
        finally:
            release.set()
            stats = {}
            probe._drain(listener, stats)
        self.assertTrue(stats["drained"])
        self.assertIsNone(first["second"])
        self.assertIsNone(second["second"])

    def test_decoder_errors_distinct_from_early_empty_or_busy(self):
        self.second.side_effect = ["预热", RuntimeError(), TimeoutError(), ""]
        rows = probe.samples()
        self.assertEqual([next(rows)["failures"]["second"] for _ in range(3)],
                         ["error", "timeout", "empty_or_rejected"])
        rows.close()

    def test_target_order_units_negation_and_last_clause(self):
        self.assertFalse(probe.score("V4", "把重名提示改成红色，再把长度提示改成灰色")["target_ok"])
        self.assertFalse(probe.score("V7", probe.TEXTS["V7"].split("最后")[0])["tail_ok"])
        for number in ("15", "１５", "十五"):
            for unit in ("字", "个字", "字符", "个字符"):
                checks = probe.score("V6", f"备注最多{number}{unit}")
                self.assertTrue(checks["quantity_ok"] and checks["target_ok"] and checks["tail_ok"])
        for bad in ("备注最多15个字节", "标题最多15个字符", "备注最多1.5个字符", "备注最多50个字符",
                    "备注最多-15个字符", "备注最多015个字符", "备注最多十五个字福", "备注最多15个字母",
                    "备注最多15个字符或十个字符", "备注最多15个字服", "备注最多15%个字符"):
            self.assertFalse(probe.score("V6", bad)["quantity_ok"])
        self.assertFalse(probe.score("V5", "标题最多十个字符，改后端，提示放在输入框下方")["negation_ok"])
        self.assertFalse(probe.score("V8", None)["negation_ok"])
        self.assertIsNone(probe.score("V1", None)["quantity_ok"])
