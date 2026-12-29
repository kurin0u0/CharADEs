"""Synthetic scoring tests. No models, Git operations or audio devices."""

import unittest

from mandarin_context_bench import compare, prior, score


class ContextScores(unittest.TestCase):
    def test_only_unambiguous_card_fields_count(self):
        card = dict(
            prior(1),
            behavior="订单备注最多十二个字符",
            acceptance="上限12个字符",
            question="",
        )
        self.assertEqual(score(1, card), (True, True, False, False))
        for change in (
            {"non_goals": ""},
            {"scope": "else.ts"},
            {"behavior": "最多十二个字节"},
            {"behavior": "标题最多十二个字"},
            {"behavior": "订单备注至少十二个字"},
            {"acceptance": "另一个字段为十二字节"},
            {"acceptance": "十或十二个字符"},
            {"question": "最多十二个字符吗？"},
        ):
            self.assertFalse(score(1, card | change)[0])
        self.assertFalse(score(1, dict(prior(1), question="十二个？"))[1])

    def test_negation_preserves_old_value_and_ambiguity_requires_question(self):
        old = prior(5)
        self.assertTrue(score(5, old)[0])
        self.assertTrue(score(5, dict(old, question="要改成十五个吗？"))[0])
        self.assertTrue(score(5, dict(old, behavior="最多15个字符"))[2])
        self.assertTrue(score(6, prior(6))[0])
        self.assertFalse(score(6, old)[0])
        self.assertFalse(score(6, dict(old, question="十还是十二？"))[0])

    def test_failed_attempts_stay_in_pairs_and_p95_is_nearest_rank(self):
        rows = [(True, False, False, False, ms) for ms in range(1, 48)]
        failure = (False, False, False, False, None)
        report = compare([failure] + rows, rows + [failure])
        self.assertEqual((report["gains"], report["losses"]), (1, 1))
        self.assertEqual(report["baseline"]["failed"], 1)
        self.assertEqual(report["candidate"]["n"], 48)
        self.assertEqual(report["candidate"]["p95_ms"], 45)
