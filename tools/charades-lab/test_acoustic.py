"""Bounded local second opinion, with synthetic PCM only."""

import threading
import unittest
from unittest.mock import Mock, patch

import acoustic
import natural_speech_cases as natural
import spoken_target
import test_voice_session as voice


class Decisions(unittest.TestCase):
    def test_natural_speech_targets(self):
        for case, direction, first, second, expected in natural.pairs(natural.CASES + natural.ADDITIONAL):
            with self.subTest(case=case, direction=direction):
                self.assertIsNone(acoustic.decide(first, second))
                self.assertIsNone(acoustic.decide(first, first, prefer=True))
                result = acoustic.decide(first, second, prefer=True)
                if expected == "观察":
                    self.assertIn(result, (None, {"decision": "use", "text": second},
                                           {"decision": "repeat", "text": second}))
                elif expected == "首份":
                    self.assertIsNone(result)
                else:
                    action = {"核对": "repeat", "第二份": "use"}[expected]
                    self.assertEqual(result, {"decision": action, "text": second})

    def test_preference_cannot_change_an_explicit_target(self):
        for a, b in (
            ("嗯，把长度提示改成深蓝色。", "把输入框改成深蓝色"),
            ("把备注改成墨绿色", "呃把重名提示改成墨绿色"),
            ("给搜索框加个长度限制", "给标题加个长度限制"),
        ):
            for first, second in ((a, b), (b, a)):
                with self.subTest(first=first, second=second):
                    self.assertEqual(
                        acoustic.decide(first, second, prefer=True),
                        {"decision": "repeat", "text": second},
                    )
                    self.assertIsNone(acoustic.decide(first, second))

    def test_look_with_a_numeral_stays_outside_target_inference(self):
        a = "看一下标题和备注，把那个改成蓝色"
        b = "看一下标题和备注，把标题改成蓝色"
        with patch.object(spoken_target, "conflict") as target:
            for first, second in ((a, b), (b, a)):
                for prefer in (False, True):
                    self.assertEqual(acoustic.decide(first, second, prefer=prefer),
                                     {"decision": "repeat", "text": second})
            target.assert_not_called()

    def test_target_comparison_is_limited_to_the_same_complete_operation(self):
        # ADR 0028: differing colors no longer hide a changed target.
        self.assertTrue(spoken_target.conflict("把标题改成蓝色", "把备注改成绿色"))
        for first, second in (
            ("把标题改成蓝色", "把标题改成绿色"),
            ("给标题加个长度限制", "把备注改成红色"),
            ("把标题改成红色再加粗", "把备注改成红色再加粗"),
            ("把标题改成红色", "把小标题改成红色"),
            ("把标题、备注改成红色", "把备注和标题改成红色"),
            ("把标题改成红色，再把备注改成蓝色", "把备注改成蓝色，再把标题改成红色"),
            ("显示「把标题改成红色」", "显示「把备注改成红色」"),
            ("显示“示例：『把备注改成红色』”", "显示“示例：『把标题改成红色』”"),
            ("把标题改成红色，给它加个长度限制", "把标题改成红色。给它加个长度限制"),
        ):
            with self.subTest(first=first, second=second):
                # No match here is not proof that the readings are equivalent.
                self.assertFalse(spoken_target.conflict(first, second))
        self.assertEqual(
            acoustic.decide("给备注加个长限制", "给备注加个长度限制", prefer=True),
            {"decision": "use", "text": "给备注加个长度限制"},
        )

    def test_multiple_actions_keep_their_owners_even_if_nouns_match(self):
        for a, b in (
            ("把标题改成红色，再把备注改成蓝色", "把标题改成蓝色，再把备注改成红色"),
            ("把标题改成米白色，给备注加个长度限制", "给标题加个长度限制，把备注改成米白色"),
            ("请把备注改为橘色吧", "嗯，麻烦把搜索框改为橘色吧"),
            ("给长度提示加个字数限制", "给重名提示加个字数限制"),
        ):
            for first, second in ((a, b), (b, a)):
                with self.subTest(first=first, second=second):
                    self.assertEqual(acoustic.decide(first, second, prefer=True),
                                     {"decision": "repeat", "text": second})

    def test_only_complete_equivalent_phrases_can_replace_the_final(self):
        for first, second in (
            ("十个字福", "十个字符"),
            ("长数限制十二字", "长度限制十二字"),
            ("那就改成15个字服吧", "那就改成15个字符吧"),
            ("嗯那个二十个紫符", "嗯那个二十个字符"),
        ):
            with self.subTest(first=first):
                self.assertEqual(
                    acoustic.decide(first, second), {"text": second, "decision": "use"}
                )
                self.assertNotEqual(
                    (acoustic.decide(second, first) or {}).get("decision"), "use"
                )
        for text in ("十个字福", "改成标题", "把收入改成输入", "先改布局", "先别改"):
            self.assertIsNone(acoustic.decide(text, text))

    def test_grounded_recovery_preserves_object_and_value(self):
        for a, b in (
            ("给备注加个长限制", "给备注加个长度限制"),
            ("给标题加个长度限制", "嗯给标题加个长度限制"),
            ("请把标题改成八个字福", "请把标题改成八个字符"),
            ("标题最多九个字服", "标题最多九个字符"),
        ):
            self.assertEqual(acoustic.decide(a, b), {"text": b, "decision": "use"})
        for a, b in (
            ("给标题加个长度限制", "给简介加个长度限制"),
            ("按钮改成十个字福", "标题改成十个字符"),
            ("不要改成十个字福", "不要改成十个字符"),
            ("改成十个字福吗", "改成十个字符吗"),
        ):
            self.assertNotEqual((acoustic.decide(a, b) or {}).get("decision"), "use")
        for a, b in (
            ("我想的是十五个字", "嗯我想的是十五个字"),
            ("就用三十个字符", "就先用三十个字符"),
            ("嗯不要改布局", "不要改布局"),
        ):
            self.assertIsNone(acoustic.decide(a, b))

    def test_disagreement_does_not_change_a_number_unit_or_negation(self):
        for a, b in (
            ("十五个字", "五十个字"),
            ("换成字", "换成七个字"),
            ("先别改成十五个", "改成十五个"),
            ("标题不要改", "标题要改"),
            ("十个字", "十个字节"),
            ("十二岁", "十二个字"),
            ("十秒", "十分钟"),
            ("十二米", "十二厘米"),
            ("先别改标题", "先别改按钮"),
            ("上限三十", "下限三十"),
            ("十个字以内", "十个字以上"),
            ("负二十", "二十"),
            ("-20", "20"),
            ("1.5", "15"),
            ("1,5", "15"),
            ("取消按钮", "保留按钮"),
            ("不要把按钮改成绿色", "把不要动的标题改成绿色"),
            ("二点五", "二五"),
            ("十万", "十"),
            ("不要改标题", "标题改成绿色"),
            ("先改标题", "算了"),
        ):
            for first, second in ((a, b), (b, a)):
                with self.subTest(first=first):
                    self.assertEqual(
                        acoustic.decide(first, second),
                        {"text": second, "decision": "repeat"},
                    )
        for first, second in (
            ("标题", "标题改成测试"),
            ("十个字吗", "十个字"),
            ("不对，标题十二个字", "按钮十二个字"),
            ("把收入保留", "把输入保留"),
        ):
            self.assertNotEqual(
                (acoustic.decide(first, second) or {}).get("decision"), "use"
            )

    def test_negated_states_and_exclusions_require_a_repeat_in_both_modes(self):
        for original, changed in (
            ("显示未完成的任务", "显示已完成的任务"),
            ("隐藏未付款订单", "隐藏已付款订单"),
            ("显示非会员", "显示会员"),
            ("排除过期订单", "列出过期订单"),
            ("甭改标题", "改标题"),
            ("拒绝访问", "允许访问"),
        ):
            for a, b in ((original, changed), (changed, original)):
                for prefer in (False, True):
                    with self.subTest(first=a, second=b, prefer=prefer):
                        self.assertEqual(
                            acoustic.decide(a, b, prefer=prefer),
                            {"text": b, "decision": "repeat"},
                        )

    def test_preferred_model_only_for_unprotected_ordinary_speech(self):
        first, other = "给页首加个帮助链结", "给页首加个帮助链接"
        self.assertIsNone(acoustic.decide(first, other))
        self.assertEqual(
            acoustic.decide(first, other, prefer=True),
            {"decision": "use", "text": other},
        )
        for original, changed in (
            ("最多五行", "最多七行"),
            ("不要动按钮", "修改按钮"),
            ("别动标题", "别动按钮"),
            ("左下角", "右上角"),
            ("上限五", "下限五"),
            ("列表", "停止编码"),
            ("标题", "确认提交"),
            ("改成十五个", "删除十五个"),
            ("标题限制十五个", "姓名限制十五个"),
            ("现在的标题", "二〇二六"),
            ("保留输入框", "删除输入框"),
        ):
            with self.subTest(original=original):
                self.assertNotEqual(
                    (acoustic.decide(original, changed, prefer=True) or {}).get(
                        "decision"
                    ),
                    "use",
                )

    def test_never_offer_commands_codes_or_bad_transcripts(self):
        for bad in (
            "",
            " ",
            "x" * 1501,
            "a\nb",
            "先停下",
            "核对了",
            "确认编码",
            "确认运行 1234",
            "确认提交",
            "整理一下方案",
            "回滚",
            "退出对话",
            "一二三四",
            "４ ３ ２ １",
            "继续 1、2、3、4",
            "确认，提交",
            "确认 编码",
            "确认。运行",
        ):
            for first, second in ((bad, "改成十个字"), ("改成十个字", bad)):
                with self.subTest(bad=bad):
                    self.assertIsNone(acoustic.decide(first, second))


class LocalTurns(unittest.TestCase):
    request = voice.VoiceSessions.request
    grant = voice.VoiceSessions.grant
    turn = voice.VoiceSessions.turn

    def setUp(self):
        voice.VoiceSessions.setUp(self)
        self.check_headers = {"X-Lab-Notes": "1", "X-Lab-ASR-Check": "1"}
        self.lab.stream_notes = True
        self.lab.selected = ["form.tsx"]
        self.room.captions = Mock()
        self.decode.return_value = "十个字福"
        self.second = Mock(return_value="十个字符")
        self.room.relisten = acoustic.Listener(self.second)
        self.sid = self.grant()

    def send(self, i=1, pcm=b"00"):
        return self.turn(self.sid, i, audio=pcm, **{"X-Lab-Notes": "1"})

    def test_blank_project_comparison_is_display_only_and_per_turn(self):
        self.lab.selected = []
        for n, second in enumerate(("十个字符", "十个字福", "十五个字符"), 1):
            self.second.return_value = second
            heard, done = self.turn(self.sid, n, **self.check_headers)
            self.assertEqual(heard["heard"], "十个字福")
            self.assertEqual(done, {"done": True, "tokens": None, "asr_check": second})
        self.assertEqual(self.send(4)[-1], {"done": True, "tokens": None})
        self.assertEqual(self.second.call_count, 3)
        self.assertFalse(self.room.history)
        self.assertIsNone(self.room.approval)
        self.model.assert_not_called()

    def test_check_header_requires_local_notes_and_an_idle_blank_project(self):
        headers = self.check_headers
        self.turn(self.sid, status=409, **headers)
        self.lab.selected = []
        self.turn(self.sid, status=400, **{"X-Lab-ASR-Check": "1"})
        for key, value in (
            ("X-Lab-ASR-Check", "0"),
            ("x-lab-asr-check", "1"),
            ("X-Lab-Voice", "1"),
            ("X-Lab-Prefer-ASR", "1"),
            ("X-Lab-Partial", "1"),
        ):
            self.turn(self.sid, status=400, **(headers | {key: value}))
        self.turn(self.sid, status=400, frame=True, **headers)
        self.lab.phase = "SPEC_DRAFTING"
        self.turn(self.sid, status=409, **headers)
        self.lab.phase = "IDLE"
        self.room.close(self.sid)
        self.lab.hands_free = True
        authorized = self.grant(hands_free=True)
        self.turn(authorized, status=409, **headers)
        self.room.relisten = None
        self.turn(authorized, status=400, **headers)
        self.decode.assert_not_called()
        self.second.assert_not_called()

    def test_check_skips_controls_overruns_and_unsafe_alternatives(self):
        self.lab.selected = []
        for n, text in enumerate(("确认提交", "先停下", "回滚", "整理一下方案"), 1):
            self.decode.return_value = text
            self.assertEqual(
                self.turn(self.sid, n, **self.check_headers), [{"control": "ignored"}]
            )
        plain = {"done": True, "tokens": None}
        self.decode.return_value = "一二三四"
        self.assertEqual(
            self.turn(self.sid, 5, **self.check_headers), [{"control": "ignored"}]
        )
        self.second.assert_not_called()
        self.decode.return_value = "十个字符"
        self.assertEqual(
            self.turn(
                self.sid, 6, audio=bytes(acoustic.MAX_AUDIO + 2), **self.check_headers
            )[-1],
            {
                "done": True,
                "tokens": None,
                "asr_check": "十个字符十个字符",
                "asr_segments": 2,
            },
        )
        self.assertEqual(self.second.call_count, 2)
        for n, text in enumerate(("确认编码", "回滚", "４３２１", "", "字" * 501), 7):
            self.second.return_value = text
            self.assertEqual(self.turn(self.sid, n, **self.check_headers)[-1], plain)
        self.second.side_effect = RuntimeError("private")
        self.assertEqual(self.turn(self.sid, 12, **self.check_headers)[-1], plain)
        self.decode.return_value = "结束对话"
        self.assertEqual(
            self.turn(self.sid, 13, **self.check_headers)[-1]["control"], "end"
        )
        self.assertIsNone(self.room.approval)
        self.model.assert_not_called()

    def test_check_suppresses_late_selection_and_cancellation(self):
        def select(_):
            self.lab.selected.append("form.tsx")
            return "十个字符"

        def cancel(_):
            self.room.cancel(self.sid, 2)
            return "十个字符"

        self.lab.selected = []
        self.second.side_effect = select
        self.assertEqual(self.turn(self.sid, **self.check_headers)[-1], {"error": True})
        self.lab.selected = []
        self.second.side_effect = cancel
        self.assertEqual(
            self.turn(self.sid, 2, **self.check_headers)[-1], {"error": True}
        )

    def test_only_valid_preferred_readings_report_exact_match(self):
        headers = {"X-Lab-Notes": "1", "X-Lab-Prefer-ASR": "1"}
        self.second.return_value = self.decode.return_value
        done = self.turn(self.sid, **headers)[-1]
        self.assertEqual(done, {"done": True, "tokens": None, "asr_match": True})
        self.second.return_value = "十个字符"
        done = self.turn(self.sid, 2, **headers)[-1]
        self.assertIs(done["asr_match"], False)
        self.assertEqual(done["relisten"]["decision"], "use")
        self.assertNotIn("asr_match", self.send(3)[-1])
        self.second.return_value = "确认提交"
        self.assertEqual(
            self.turn(self.sid, 4, **headers)[-1], {"done": True, "tokens": None}
        )

    def test_preference_is_strict_and_one_utterance_only(self):
        headers = {"X-Lab-Notes": "1", "X-Lab-Prefer-ASR": "1"}
        self.turn(self.sid, status=400, **{"X-Lab-Prefer-ASR": "1"})
        self.turn(self.sid, status=400, **dict(headers, **{"x-lab-prefer-asr": "1"}))
        self.turn(self.sid, status=400, **dict(headers, **{"X-Lab-Prefer-ASR": "0"}))
        self.decode.return_value = "给页首加个帮助链结"
        self.second.return_value = "给页首加个帮助链接"
        done = self.turn(self.sid, **headers)[-1]
        self.assertEqual(done["relisten"]["decision"], "use")
        self.assertNotIn("relisten", self.send(2)[-1])
        self.decode.return_value = "确认提交"
        self.assertEqual(self.turn(self.sid, 3, **headers), [{"control": "ignored"}])
        self.room.relisten = None
        self.turn(self.sid, 4, status=400, **headers)

    def test_paired_pcm_and_unchanged_first_event(self):
        first, done = self.send()
        self.assertEqual(first["heard"], "十个字福")
        self.assertEqual(done["relisten"], {"text": "十个字符", "decision": "use"})
        self.decode.assert_called_once_with(b"00")
        self.second.assert_called_once_with(b"00")
        self.second.return_value = "十六个字符"
        self.assertEqual(self.send(2)[-1]["relisten"]["decision"], "repeat")
        self.second.return_value = "确认编码"
        self.assertEqual(self.send(3)[-1], {"done": True, "tokens": None})
        self.model.assert_not_called()

    def test_ineligible_turns_never_consult_second_recognizer(self):
        self.lab.selected = []
        self.send()
        self.lab.selected = ["form.tsx"]
        self.send(2, bytes(12 * 32000 + 2))
        self.turn(self.sid, 3, **{"X-Lab-Partial": "1"})
        self.turn(self.sid, 4)
        for n, text in enumerate(
            (
                "先停下",
                "回滚",
                "确认提交",
                "确认运行",
                "核对了",
                "确认编码",
                "一二三四",
            ),
            5,
        ):
            self.decode.return_value = text
            self.send(n)
        self.decode.return_value = "十个字福"
        self.room.approval = object()
        self.send(12)
        self.second.assert_not_called()

    def test_slow_listener_cannot_block_controls_or_queue_audio(self):
        started, resume = threading.Event(), threading.Event()

        def slow(pcm):
            started.set()
            resume.wait(4)
            return "十个字符"

        self.second.side_effect = slow
        try:
            with patch.object(acoustic, "WAIT", 0.05):
                self.assertNotIn("relisten", self.send()[-1])
            self.assertTrue(started.wait(1))
            self.assertNotIn("relisten", self.send(2)[-1])
            self.decode.return_value = "先停下"
            self.assertEqual(self.send(3)[-1]["control"], "stop")
            self.second.assert_called_once()
        finally:
            resume.set()

    def test_failure_late_revision_and_close(self):
        self.second.side_effect = RuntimeError("private")
        self.assertEqual(self.send()[-1], {"done": True, "tokens": None})

        def advance(_):
            self.lab.revision += 1
            return "十个字符"

        self.second.side_effect = advance
        self.assertEqual(self.send(2)[-1], {"error": True})
        self.second.side_effect = lambda _: (self.room.close(self.sid), "十个字符")[1]
        self.assertEqual(self.send(3)[-1], {"error": True})
