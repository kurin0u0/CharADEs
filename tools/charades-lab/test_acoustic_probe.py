"""Only artificial strings and stub decoders. No speech devices or models."""

import base64
import json
import unittest
from unittest.mock import Mock, patch

import acoustic_probe as probe


class AcousticProbe(unittest.TestCase):
    def test_alignment_minimizes_deletions_after_edit_distance(self):
        self.assertEqual(probe.align("甲乙", "乙甲"), (2, 0))
        self.assertEqual(probe.align("先别改", "先改"), (1, 1))
        self.assertEqual(probe.align("十二", ""), (2, 2))
        self.assertEqual(probe.align("", "十二"), (2, 0))

    def test_glyphs_are_an_additional_offline_score(self):
        self.assertEqual(probe.glyphs("標題２２個，頁面顯示錯誤"), "标题二十二个页面显示错误")
        self.assertEqual(probe.glyphs("0 9 10 11 20 99 100 02"), "零九十十一二十九十九10002")
        self.assertEqual(probe.glyphs("四十式"), "四十式")
        summary = probe.metrics([{"ref": "二十二", "first": "22"}], "first")
        self.assertEqual((summary["errors"], summary["deletions"]), (3, 1))
        self.assertEqual(summary["glyph_errors"], 0)
        self.assertEqual(summary["numeric_ok"], 1)

    def test_paired_failure_and_domain_accounting(self):
        capture = Mock(side_effect=[TimeoutError(), [{"turns": ["AAE="]}, {"turns": ["", "AAE="]}]])
        one, two = Mock(side_effect=ValueError()), Mock(return_value="保留")
        with patch.object(probe, "capture", capture):
            rows = list(probe.pairs(("甲", "乙"), ("voice",), (190,), (0, 1500), one, two, Mock()))
        one.assert_called_once_with(b"\0\1")
        two.assert_called_once_with(b"\0\1")
        self.assertIs(one.call_args.args[0], two.call_args.args[0])
        stats = probe.report(rows)
        self.assertEqual((stats["total"], stats["capture_failed"], stats["capture_timeout"]), (4, 3, 2))
        self.assertEqual(stats["all"]["first"]["missing"], 4)
        self.assertEqual(stats["all"]["second"]["missing"], 3)
        self.assertEqual(stats["all"]["first"]["exceptions"], 1)
        self.assertEqual(stats["all"]["second"]["timed"], 1)
        self.assertNotIn("保留", json.dumps(stats, ensure_ascii=False))

    def test_no_truncation_of_slow_scores_or_timeout_rewrite(self):
        decide = Mock()
        with patch.object(probe, "perf_counter", side_effect=[0, .01, 1, 3.1]):
            row = probe.recognize(b"aa", lambda pcm: "原话", lambda pcm: "迟到", decide)
        self.assertEqual(row["second"], "迟到")
        self.assertEqual(row["used"], "原话")
        decide.assert_not_called()
        rows = [dict(row, ref="原话", second_ms=i) for i in range(1, 38)]
        slow = probe.metrics(rows + [dict(row, ref="原话")] * 3, "second")
        self.assertEqual((slow["timed"], slow["p95_ms"], slow["over_2s"]), (40, 2100, 3))

    def test_only_overlong_is_outside_and_decoder_timeout_keeps_its_denominator(self):
        items = [{"turns": [base64.b64encode(bytes(n))]} for n in (12 * 32000, 12 * 32000 + 2)]
        with patch.object(probe, "capture", return_value=items):
            rows = list(probe.pairs(("甲",), ("voice",), (190,), (0, 1500), lambda _: "甲",
                                    Mock(side_effect=TimeoutError()), Mock()))
        result = probe.report(rows)
        self.assertEqual(result["outside"], ["1-voice-190-1500"])
        self.assertEqual(result["all"]["second"]["timeouts"], 1)
        self.assertEqual(result["all"]["used"]["exact"], 1)

    def test_a1_requires_both_forms_complete_pairs_and_latency_budget(self):
        first = {"errors": 5, "deletions": 3, "glyph_errors": 4, "glyph_deletions": 1,
                 "numeric_ok": 2, "neg_lost": 0, "timed": 48, "p95_ms": 300}
        second = dict(first, errors=4, deletions=2, p95_ms=1500)
        self.assertTrue(probe.a1(first, second))
        for change in ({"errors": 5}, {"deletions": 3}, {"glyph_errors": 5},
                       {"glyph_deletions": 2}, {"numeric_ok": 1}, {"neg_lost": 1},
                       {"timed": 47}, {"p95_ms": 1500.01}):
            self.assertFalse(probe.a1(first, second | change))
        self.assertFalse(probe.a1(first, second, 96))
        self.assertTrue(probe.a1(dict(first, timed=96), dict(second, timed=96), 96))

    def test_transfer_uses_regional_synthesis_with_a_shared_reference(self):
        def decoded(_):
            return "别换"

        with patch.object(probe, "TRANSFER", (("别换", "別換"),)), \
                patch.object(probe, "capture", return_value=[{"turns": ["AAE="]}]) as synth:
            scores = probe.transfer_report(decoded, decoded, lambda a, b: None)
        self.assertEqual(synth.call_count, 8)
        for call in synth.call_args_list:
            text, voice, _ = call.args
            self.assertEqual(text, "別換" if voice in probe.TW else "别换")
        self.assertEqual(scores["all"]["second"]["exact"], 8)
        self.assertFalse(scores["a1"])
        for region in ("mainland", "taiwan"):
            self.assertEqual(scores["regions"][region]["all"]["used"]["exact"], 4)
        self.assertEqual(len(probe.TRANSFER), 12)

    def test_raw_marker_remains_frozen_but_glyph_view_recognizes_traditional_form(self):
        summary = probe.metrics([{"ref": "别换", "first": "別換"}], "first")
        self.assertEqual((summary["neg_lost"], summary["glyph_neg_lost"]), (1, 0))

    def test_preference_scores_two_policies_without_decoding_twice(self):
        first, second = Mock(return_value="编辑"), Mock(return_value="标题")

        def choose(a, b, *, prefer=False):
            return {"decision": "use" if prefer else "repeat", "text": b}

        with patch.object(probe, "PREFERRED", (("标题", "標題"),) * 16), \
                patch.object(probe, "capture", return_value=[{"turns": ["AAE="]}]) as synth:
            scores = probe.preferred_report(first, second, choose)
        self.assertEqual((synth.call_count, first.call_count, second.call_count), (64, 64, 64))
        self.assertEqual(scores["all"]["second"], scores["equivalent"]["all"]["second"])
        self.assertEqual(scores["all"]["used"]["exact"], 64)
        self.assertEqual(len(scores["equivalent"]["repeat"]), 64)
        self.assertEqual(scores["equivalent"]["all"]["used"]["exact"], 0)
        self.assertTrue(scores["a5"])
        self.assertEqual(len(probe.PREFERRED), 16)

    def test_replaying_a_timeout_does_not_consult_either_policy(self):
        decide = Mock()
        row = {"first": "原标题", "second": "修改", "second_ms": 2200}
        result = probe.replay(row, decide, prefer=True)
        self.assertEqual(result["used"], "原标题")
        decide.assert_not_called()

    def test_repeats_do_not_count_as_automatic_success_or_unsafe_writes(self):
        def exercise(choice):
            return probe.recognize(b"aa", lambda pcm: "别换十二", lambda pcm: "换二十",
                                   lambda a, b: {"decision": choice, "text": b})

        rows = [dict(exercise(d), id=str(i), ref="别换十二") for i, d in enumerate(("use", "repeat"))]
        result = probe.report(rows)
        self.assertEqual(result["repeat"], ["1"])
        self.assertEqual(result["use"], ["0"])
        self.assertEqual(result["all"]["used"]["exact"], 0)
        self.assertEqual(result["all"]["used"]["missing"], 1)
        self.assertEqual(result["used_regressions"]["numeric"], ["0"])
        self.assertEqual(result["used_regressions"]["negation"], ["0"])
        self.assertEqual(result["second_regressions"]["numeric"], ["0", "1"])
        self.assertFalse(result["a2_numbers_and_negation"])
