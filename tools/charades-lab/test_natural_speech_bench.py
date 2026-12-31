"""Real Room, deterministic readings and fake Qwen. No audio, models or project actions."""

import json
import unittest
from unittest.mock import Mock, patch

import natural_speech_bench as bench
from project_model import _card


def sample(case="V1"):
    text = bench.probe.TEXTS[case].replace("/", "")
    return dict(id=case, case=case, first=text, second=text)


class Paired(unittest.TestCase):
    def test_chat_and_notes_use_each_version_without_merging(self):
        for notes in (False, True):
            for a, b, expected in (
                ("请把标题改成红色", "请把备注改成红色", ("conflict", None)),
                ("标题最多十个字符", "标题最多二十个字符", ("number", None)),
                ("十秒", "十分钟", ("unit", None)),
                ("三秒", "四分钟", ("both", None)),
                ("十个字符", "10个字符", ("first", "十个字符")),
                ("把标题改成灰色", "请把标题改成灰色", ("second", "请把标题改成灰色")),
                ("把标题改成绿色", None, ("fallback", "把标题改成绿色")),
                (None, "把标题改成绿色", ("missing", None)),
            ):
                with self.subTest(notes=notes, expected=expected):
                    self.assertEqual(bench.route(a, b, notes), expected)

    def test_no_delivery_on_conflict_or_quantity_gap(self):
        model = Mock()
        for notes in (False, True):
            for pair in (dict(sample(), second="请把备注改成红色"), dict(sample("V6"), second="备注最多五十个字符")):
                r = bench.trial(model, 2, pair, notes)
                self.assertFalse(r["passed"])
                self.assertNotIn("model_ms", r)
                self.assertNotIn("interpretation", r)
        model.assert_not_called()
        model.clarify.assert_not_called()

    def test_failed_second_cannot_count_even_when_first_was_right(self):
        model = Mock(return_value=["把标题改成红色"])
        row = bench.trial(model, 2, dict(sample(), second=None), False)
        self.assertEqual(row["route"], "fallback")
        self.assertTrue(row["incomplete"] and row["delivered"])
        self.assertFalse(row["passed"])
        self.assertEqual(model.call_args.kwargs["text"], sample()["first"])
        self.assertEqual(model.call_args.kwargs["history"], [])

    def test_coverage_is_not_proof_of_faithful_interpretation(self):
        self.assertEqual(bench.judge("V6", None, "备注最多15个字"), "verified")
        self.assertEqual(bench.judge("V6", None, "备注最多50个字"), "extra_number")
        self.assertEqual(bench.judge("V6", None, "备注最多15个字节"), "quantity_or_unit")
        self.assertEqual(bench.judge("V5", None, "标题最多十个字符，提示放在输入框下方"), "negation")
        self.assertEqual(bench.judge("V2", None, "备注最多允许多少个字符？"), "verified")
        self.assertEqual(bench.judge("V2", None, "请问，备注最多允许多少个字符？"), "verified")
        self.assertEqual(bench.judge("V2", None, "备注最多允许多少个字符，十个吗？"), "extra_number")
        self.assertNotEqual(bench.judge("V4", None, "把重名提示改成红色，再把长度提示改成灰色"), "verified")
        self.assertNotEqual(bench.judge("V7", None, "备注最多允许多少个字符？"), "verified")
        card = dict(scope=bench.SCOPE, goal="", behavior="备注最多十五个字符", question="",
                    acceptance="备注最多五十个字符", non_goals="")
        self.assertEqual(bench.judge("V6", card, "收到"), "extra_number")

    def test_missing_model_and_failed_reply_keep_denominator(self):
        model = Mock()
        model.clarify.side_effect = TimeoutError("do not print")
        r = bench.trial(model, 2, sample("V5"), True)
        self.assertEqual(model.clarify.call_args.args[:3], ([sample("V5")["first"]], None, bench.SCOPE))
        self.assertEqual(r["interpretation"], "timeout")
        self.assertIn("model_ms", r)
        self.assertFalse(r["passed"])
        self.assertNotIn("do not print", json.dumps(r))
        self.assertEqual(bench.trial(None, 2, sample(), True)["interpretation"], "unavailable")

    def test_limit_question_does_not_validate_other_card_fields_or_visible_reply(self):
        question = "备注最多允许多少个字符？"
        valid = dict(scope=bench.SCOPE, goal="给备注加个长度限制", behavior="", acceptance="",
                     question=question, non_goals="不改无关功能")
        self.assertEqual(bench.judge("V2", valid, question), "verified")
        for key, value in (
            ("goal", "修改标题颜色"), ("non_goals", "不限制备注长度"),
            ("goal", "不要给备注加个长度限制"), ("behavior", "修改标题颜色"),
            ("acceptance", "不限制备注长度"), ("non_goals", "给备注加个长度限制"),
            ("question", "标题最多允许多少个字符？"),
        ):
            with self.subTest(key=key, value=value):
                card = dict(valid, **{key: value})
                _card(card, bench.SCOPE)
                self.assertNotEqual(bench.judge("V2", card, question), "verified")
        for reply in ("", "不限制备注长度", "已改成十五字", "修改标题颜色", question + "不要限制备注长度"):
            with self.subTest(reply=reply):
                self.assertNotEqual(bench.judge("V2", valid, reply), "verified")
        model = Mock()
        model.clarify.return_value = (None, question, None)
        self.assertFalse(bench.trial(model, 2, sample("V2"), True)["passed"])
        model.clarify.return_value = (valid, question, None)
        ok = bench.trial(model, 2, sample("V2"), True)
        self.assertTrue(ok["passed"])
        self.assertEqual(ok["card_checks"], dict.fromkeys((*valid, "reply"), True))
        model.clarify.return_value = (dict(valid, goal="修改标题颜色"), question, None)
        bad = bench.trial(model, 2, sample("V2"), True)
        self.assertFalse(bad["passed"])
        self.assertFalse(bad["card_checks"]["goal"])
        self.assertNotIn("修改标题颜色", json.dumps(bad, ensure_ascii=False))

    def test_visible_reply_and_constraints_cannot_override_complete_card(self):
        ref = bench.probe.TEXTS["V6"]
        card = dict(scope=bench.SCOPE, goal=ref, behavior=ref, acceptance=ref,
                    question="", non_goals="不改无关功能")
        _card(card, bench.SCOPE)
        self.assertEqual(bench.judge("V6", card, ref), "verified")
        for reply in ("备注最多五十个字符", "标题最多十五个字符", "不限制备注长度", ref + "？"):
            with self.subTest(reply=reply):
                self.assertNotEqual(bench.judge("V6", card, reply), "verified")
        self.assertNotEqual(bench.judge("V6", dict(card, non_goals=ref), ref), "verified")

    def test_two_missing_limits_require_the_known_actions_and_their_owners(self):
        ref = sample("V7")["first"]
        ask = "备注和输入框分别最多允许多少个字符？"
        card = dict(scope=bench.SCOPE, goal=ref, behavior="", acceptance="",
                    question=ask, non_goals="不改无关功能")
        _card(card, bench.SCOPE)
        self.assertEqual(bench.judge("V7", card, ask), "verified")
        self.assertEqual(bench.judge("V7", None, ref + "。" + ask), "verified")
        for goal, question in ((ref, "标题和输入框分别最多允许多少个字符？"),
                               (ref.split("最后")[0], ask), (ref, ask + "默认十个。")):
            self.assertNotEqual(bench.judge("V7", dict(card, goal=goal, question=question), question), "verified")
            self.assertNotEqual(bench.judge("V7", None, goal + "。" + question), "verified")

    def test_pairing_separates_controls_and_penalizes_regression(self):
        rows = [dict(sample(case), id=k) for k, (case, _, _) in bench.probe.PLAN.items()]
        first, second = list(bench.probe.PLAN)[:2]
        def result(ok):
            return dict(paths={path: {
                row["id"]: dict(passed=row["id"] in (ok, "V5", "V6"), route="same",
                                model_ms=index, delivered=True, interpretation="unverified")
                for index, row in enumerate(rows + [sample("V5"), sample("V6")], 1)
            } for path in bench.PATHS})
        with patch.object(bench, "baseline", return_value=result(first)) as old, \
                patch.object(bench, "measure", return_value=result(second)) as new:
            data = bench.compare(rows)
            with self.assertRaises(ValueError):
                bench.compare(rows[::-1])
            self.assertEqual(old.call_args, new.call_args)
            self.assertEqual(old.call_args.args[0][-2:], [sample("V5"), sample("V6")])
        for stats in data["stats"].values():
            self.assertEqual((stats["gains"], stats["losses"]), ([second], [first]))
            self.assertEqual(stats["before"]["passed"], 1)
            self.assertEqual(stats["after"]["model_ms"], dict(n=32, p95=31))
