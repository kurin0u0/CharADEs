"""Local HTTP protocol for segmented speech, blank-project chat and short answers."""

import json
import unittest
from unittest.mock import Mock

import acoustic
import natural_speech_cases as natural
import test_voice_session as voice

CHAT = {"X-Lab-ASR-Chat": "1"}
NOTES = {"X-Lab-Notes": "1", "X-Lab-Prefer-ASR": "1"}
ANSWER = "X-Lab-ASR-Answer"
TITLE = "标题最多十五个字符，超限显示红字"
OTHER = TITLE.replace("十五", "五十")
LIMIT = "标题最多十个字符，不改后端，提示放在输入框下方"

# Frozen in #86. Each reading gets a turn as the original, in both modes.
OBJECT_CONFLICTS = (
    ("C1", "把标题改成红色", "把备注改成红色"),
    ("C2", "把长度提示改成红色", "把重名提示改成红色"),
    ("C3", "给标题加个长度限制", "给备注加个长度限制"),
    ("C4", "把搜索框改成灰色", "把输入框改成灰色"),
)
READING_CONTROLS = (
    ("P1", "给页首加个帮助链结", "给页首加个帮助链接"),
    ("P2", "十个字福", "十个字符"),
)


def reading_pairs(cases):
    for case, a, b in cases:
        for headers in (CHAT, NOTES):
            yield case, headers, "AB", a, b
            yield case, headers, "BA", b, a


class Followup(unittest.TestCase):
    request = voice.VoiceSessions.request
    grant = voice.VoiceSessions.grant
    turn = voice.VoiceSessions.turn

    def setUp(self):
        voice.VoiceSessions.setUp(self)
        self.lab.stream_notes = True
        self.lab.selected = []
        self.room.captions = Mock()
        self.second = Mock()
        self.room.relisten = acoustic.Listener(self.second)
        self.sid = self.grant()

    def say(self, number, first, second, headers=CHAT, *, answer=None):
        self.decode.return_value = first
        self.second.return_value = second
        if answer is not None:
            headers = headers | {ANSWER: str(answer)}
        return self.turn(self.sid, number, **headers)

    def cancel(self, number):
        data = {"session": self.sid, "turn": number}
        self.request("/realtime/cancel", json.dumps(data))

    def fresh_reading(self, headers, first, second):
        self.room.close(self.sid)
        self.lab.selected = [] if headers == CHAT else ["form.tsx"]
        self.sid = self.grant()
        self.model.reset_mock()
        heard, *reply, done = self.say(1, first, second, headers)
        self.assertEqual(heard, {"heard": first, "phase": "IDLE", "iteration": 0})
        self.assertIsNone(self.room.approval)
        expected = {"done": True, "tokens": None, "asr_match": False}
        if headers == CHAT:
            expected["asr_check"] = second
        return reply, done, expected

    def test_natural_speech_routing(self):
        for case, direction, first, second, outcome in natural.pairs(natural.CASES + natural.ADDITIONAL):
            for headers in (CHAT, NOTES):
                with self.subTest(case=case, direction=direction, headers=headers):
                    reply, done, expected = self.fresh_reading(headers, first, second)
                    self.assertIsNone(self.room.pending)
                    self.assertEqual(self.lab.selected, [] if headers == CHAT else ["form.tsx"])
                    self.assertEqual((self.lab.revision, self.lab.phase, self.lab.task), (1, "IDLE", None))
                    if headers == NOTES:
                        self.model.assert_not_called()
                        self.assertEqual(self.room.history, [])
                        self.assertEqual(reply, [])
                    if outcome == "观察":
                        # Outside the grammar. Do not turn today's choice into a requirement.
                        self.assertNotIn("control", done)
                        self.assertNotIn("asr_turn", done)
                        continue
                    if outcome == "核对":
                        if headers == NOTES:
                            expected["relisten"] = {"decision": "repeat", "text": second}
                        self.assertEqual(done, expected | {"asr_notice": "conflict"})
                        self.assertEqual(reply, [])
                        self.assertEqual(self.room.history, [])
                        self.model.assert_not_called()
                        self.turn(self.sid, 2, status=409, **(headers | {ANSWER: "1"}))
                    else:
                        adopted = first if outcome == "首份" else second
                        if headers == CHAT:
                            self.assertEqual(reply, [{"delta": "好"}])
                            self.model.assert_called_once()
                            self.assertEqual(self.model.call_args.kwargs["text"], adopted)
                            self.assertEqual(self.room.history, [(adopted, "好")])
                        elif outcome == "第二份":
                            expected["relisten"] = {"decision": "use", "text": second}
                        self.assertEqual(done, expected)

    def test_natural_conflict_never_uses_context_to_resolve_a_target(self):
        for case, direction, first, second, _ in natural.pairs():
            if case not in ("D6", "U1"):
                continue
            for headers in (CHAT, NOTES):
                with self.subTest(case=case, direction=direction, headers=headers):
                    self.room.close(self.sid)
                    self.lab.selected = [] if headers == CHAT else ["form.tsx"]
                    self.lab.phase = "IDLE" if headers == CHAT else "AWAITING_APPROVAL"
                    self.lab.spec = None if headers == CHAT else {"goal": "改标题", "scope": "form.tsx"}
                    old = self.lab.spec.copy() if self.lab.spec else None
                    self.sid = self.grant()
                    if headers == CHAT:
                        self.assertEqual(self.room.history, [])
                        self.say(1, "我要改配色", "我要改配色")
                        self.say(2, "讨论标题", "讨论标题")
                    history = self.room.history.copy()
                    self.model.reset_mock()
                    self.assertEqual(self.say(3, first, second, headers)[-1].get("asr_notice"), "conflict")
                    self.model.assert_not_called()
                    self.assertIsNone(self.room.pending)
                    self.assertIsNone(self.room.approval)
                    self.assertEqual(self.room.history, history)
                    for turn, text in enumerate(("标题", "把标题改成蓝色"), 4):
                        done = self.say(turn, text, text, headers)[-1]
                        self.assertTrue(done["asr_match"])
                        self.assertNotIn("asr_resolved", done)
                        if headers == CHAT:
                            self.assertEqual(self.model.call_args.kwargs["text"], text)
                        else:
                            self.model.assert_not_called()
                    self.assertEqual(self.lab.spec, old)
                    self.assertEqual(self.lab.revision, 1)
                    self.room.close(self.sid)
                    self.assertFalse(self.room.history)

    def test_natural_speech_keeps_number_answers_separate_from_full_restatements(self):
        for headers in (CHAT, NOTES):
            for a, b, kind, answer, restored in (
                (TITLE, OTHER, "数字", "十六", TITLE.replace("十五", "十六")),
                ("刷新间隔十秒", "刷新间隔十分钟", "单位", "分钟", "刷新间隔十分钟"),
                ("刷新间隔三秒", "刷新间隔四分钟", "数字和单位", "五秒", "刷新间隔五秒"),
                (TITLE, OTHER.replace("标题", "备注"), None, None, None),
                (LIMIT, LIMIT.replace("不改后端，", ""), None, None, None),
            ):
                with self.subTest(headers=headers, first=a, second=b):
                    reply, done, _ = self.fresh_reading(headers, a, b)
                    self.assertEqual(reply, [])
                    self.model.assert_not_called()
                    if not kind:
                        self.assertEqual(done["asr_notice"], "conflict")
                        self.assertIsNone(self.room.pending)
                    else:
                        self.assertEqual(done["asr_question"], f"请只补充{kind}。")
                        done = self.say(2, answer, answer, headers, answer=1)[-1]
                        self.assertEqual(done["asr_resolved"], restored)
                        if headers == CHAT:
                            self.assertEqual(self.model.call_args.kwargs["text"], restored)
                        else:
                            self.model.assert_not_called()
                    self.turn(self.sid, 3, status=409, **(headers | {ANSWER: "1"}))

    def test_natural_speech_retry_and_withdrawal_cannot_revive_a_turn(self):
        for headers in (CHAT, NOTES):
            for text, notice in (("算了", "cancelled"), ("换个话题", "changed")):
                with self.subTest(headers=headers, notice=notice):
                    self.fresh_reading(headers, TITLE, OTHER)
                    self.question(2, headers, "十六", "十八", answer=1)
                    self.cancel(1)
                    self.turn(self.sid, 3, status=409, **(headers | {ANSWER: "1"}))
                    done = self.say(4, text, text, headers, answer=2)[-1]
                    self.assertEqual(done["asr_notice"], notice)
                    self.turn(self.sid, 5, status=409, **(headers | {ANSWER: "2"}))
                    self.model.assert_not_called()
                    self.assertIsNone(self.room.pending)

    def test_conflict_in_a_split_final_target(self):
        audio = bytes(acoustic.MAX_AUDIO + 2)
        for headers in (CHAT, NOTES):
            for case, direction, first, second, _ in natural.pairs():
                if case != "D6":
                    continue
                with self.subTest(direction=direction, headers=headers):
                    self.room.close(self.sid)
                    self.lab.selected = [] if headers == CHAT else ["form.tsx"]
                    self.sid = self.grant()
                    self.decode.return_value = first
                    split = second.index("框")
                    self.second.side_effect = [second[:split], second[split:]]
                    heard, *reply, done = self.turn(self.sid, audio=audio, **headers)
                    self.assertEqual(heard["heard"], first)
                    self.assertEqual(done["asr_segments"], 2)
                    self.assertEqual(done.get("asr_notice"), "conflict")
                    self.assertEqual(reply, [])
                    other = done["asr_check"] if headers == CHAT else done["relisten"]["text"]
                    self.assertEqual(other, second)
                    self.assertIsNone(self.room.pending)
                    self.model.assert_not_called()

    def test_numberless_object_conflicts(self):
        for case, headers, direction, first, second in reading_pairs(OBJECT_CONFLICTS):
            with self.subTest(case=case, headers=headers, direction=direction):
                reply, done, expected = self.fresh_reading(headers, first, second)
                if headers == NOTES:
                    expected["relisten"] = {"decision": "repeat", "text": second}
                self.assertEqual(done, expected | {"asr_notice": "conflict"})
                self.assertEqual(reply, [])
                self.assertIsNone(self.room.pending)
                self.assertEqual(self.room.history, [])
                self.model.assert_not_called()
                self.turn(self.sid, 2, status=409, **(headers | {ANSWER: "1"}))

    def test_preferred_reading_controls_preserve_direction(self):
        for case, headers, direction, first, second in reading_pairs(READING_CONTROLS):
            with self.subTest(case=case, headers=headers, direction=direction):
                reply, done, expected = self.fresh_reading(headers, first, second)
                if case == "P2" and direction == "BA":
                    self.assertEqual(done, expected | {
                        "asr_question": "请只补充单位。", "asr_turn": 1,
                    })
                    self.assertEqual(reply, [])
                    self.model.assert_not_called()
                    self.assertEqual(self.room.history, [])
                    resolved = self.say(2, "个字符", "个字符", headers, answer=1)[-1]
                    self.assertEqual(resolved["asr_resolved"], "十个字符")
                    self.assertIsNone(self.room.pending)
                    self.assertIsNone(self.room.approval)
                    self.turn(self.sid, 3, status=409, **(headers | {ANSWER: "1"}))
                    continue
                if headers == CHAT:
                    self.assertEqual(reply, [{"delta": "好"}])
                    self.model.assert_called_once()
                    self.assertEqual(self.model.call_args.kwargs["text"], second)
                    self.assertEqual(self.room.history, [(second, "好")])
                else:
                    expected["relisten"] = {"decision": "use", "text": second}
                    self.assertEqual(reply, [])
                    self.model.assert_not_called()
                    self.assertEqual(self.room.history, [])
                self.assertEqual(done, expected)
                self.assertIsNone(self.room.pending)

    def test_object_conflict_preserves_history_and_restatement_starts_fresh(self):
        self.say(1, "我要改配色", "我要改配色")
        self.model.reset_mock()
        _, a, b = OBJECT_CONFLICTS[0]
        self.assertEqual(self.say(2, a, b)[-1].get("asr_notice"), "conflict")
        self.model.assert_not_called()
        self.assertEqual(self.room.history, [("我要改配色", "好")])
        self.say(3, "把标题改成蓝色", "把标题改成蓝色")
        self.model.assert_called_once()
        self.assertEqual(self.model.call_args.kwargs["text"], "把标题改成蓝色")
        self.assertEqual(self.model.call_args.kwargs["history"], [("我要改配色", "好")])

    def test_object_conflict_does_not_change_default_notes_or_display_only(self):
        _, a, b = OBJECT_CONFLICTS[0]
        manual = {"X-Lab-Notes": "1"}
        check = manual | {"X-Lab-ASR-Check": "1"}
        self.assertEqual(self.say(1, a, b, check)[-1], {
            "done": True, "tokens": None, "asr_check": b,
        })
        self.lab.selected = ["form.tsx"]
        self.assertEqual(self.say(2, a, b, manual)[-1], {"done": True, "tokens": None})
        self.model.assert_not_called()
        self.assertIsNone(self.room.pending)
        self.assertIsNone(self.room.approval)

    def test_object_conflict_leaves_card_and_selection_intact(self):
        self.lab.phase = "AWAITING_APPROVAL"
        self.lab.selected = ["form.tsx"]
        self.lab.spec = {"goal": "改标题", "question": "", "scope": "form.tsx"}
        original = self.lab.spec.copy()
        _, a, b = OBJECT_CONFLICTS[1]
        self.assertEqual(self.say(1, a, b, NOTES)[-1].get("asr_notice"), "conflict")
        self.assertEqual(self.lab.revision, 1)
        self.assertEqual(self.lab.phase, "AWAITING_APPROVAL")
        self.assertEqual(self.lab.selected, ["form.tsx"])
        self.assertEqual(self.lab.spec, original)
        self.assertIsNone(self.room.approval)
        self.assertIsNone(self.room.pending)
        self.assertEqual(self.say(2, a, a, NOTES)[-1], {
            "done": True, "tokens": None, "asr_match": True,
        })
        self.model.assert_not_called()

    def question(self, number=1, headers=CHAT, first=TITLE, second=OTHER, answer=None):
        heard, done = self.say(number, first, second, headers, answer=answer)
        self.assertEqual(heard["heard"], first)
        self.assertTrue(done["done"])
        self.assertEqual(done["asr_turn"], number)
        self.assertTrue(done["asr_question"])
        self.assertNotIn("relisten", done)
        self.assertNotIn("asr_resolved", done)
        self.model.assert_not_called()
        self.assertFalse(self.room.history)
        self.assertIsNone(self.room.approval)

    def test_blank_chat_keeps_raw_heard_and_uses_full_safe_text_for_history(self):
        first, second = "十个字福", "十个字符"
        heard, delta, done = self.say(1, first, second)
        self.assertEqual(heard["heard"], first)
        self.assertEqual(delta, {"delta": "好"})
        self.assertTrue(done["done"])
        self.assertEqual(done["asr_check"], second)
        self.assertIs(done["asr_match"], False)
        self.assertEqual(self.model.call_args.kwargs["text"], second)
        self.assertFalse(self.model.call_args.kwargs["history"])
        self.assertTrue(self.say(2, "用在哪里", "用在哪里")[-1]["done"])
        self.assertEqual(self.model.call_args.kwargs["history"], [(second, "好")])
        self.assertEqual(self.lab.selected, [])
        self.assertEqual(self.lab.phase, "IDLE")
        self.room.close(self.sid)
        self.sid = self.grant()
        self.say(1, "你好", "你好")
        self.assertFalse(self.model.call_args.kwargs["history"])

    def test_blank_chat_filters_controls_and_challenge_digits(self):
        for i, text in enumerate(
            ("确认编码", "确认运行一二三四", "１２３４", "回滚", "先停下"), 1
        ):
            with self.subTest(text=text):
                events = self.say(i, text, "标题改成绿色")
                self.assertEqual(events, [{"control": "ignored"}])
        self.assertEqual(self.say(6, "结束对话", "你好")[-1]["control"], "end")
        self.second.assert_not_called()
        self.model.assert_not_called()
        self.assertIsNone(self.room.approval)
        self.assertFalse(self.room.history)

    def test_strict_header_combinations_before_decoding(self):
        for bad in (
            {"X-Lab-ASR-Chat": "0"},
            CHAT | {"x-lab-asr-chat": "1"},
            CHAT | {"X-Lab-Partial": "1"},
            CHAT | {"X-Lab-Voice": "1"},
            CHAT | {"X-Lab-Notes": "1"},
            CHAT | NOTES,
            {ANSWER: "1"},
            {"X-Lab-Notes": "1", ANSWER: "1"},
            {"X-Lab-Notes": "1", "X-Lab-ASR-Check": "1", ANSWER: "1"},
            NOTES | {"X-Lab-Voice": "1", ANSWER: "1"},
            CHAT | {ANSWER: "1", ANSWER.lower(): "1"},
            *(CHAT | {ANSWER: n} for n in ("", "0", "01", "-1", "+1", "1.0")),
        ):
            with self.subTest(bad=bad):
                self.turn(self.sid, status=400, **bad)
        self.turn(self.sid, frame=True, status=400, **CHAT)
        self.turn(self.sid, 2, status=409, **(CHAT | {ANSWER: "1"}))
        self.lab.realtime = "openai"
        self.turn(self.sid, status=400, **CHAT)
        self.lab.realtime = "local"
        self.room.captions = None
        self.turn(self.sid, status=400, **CHAT)
        self.room.captions = Mock()
        self.room.relisten = None
        self.turn(self.sid, status=400, **CHAT)
        self.decode.assert_not_called()

    def test_chat_only_for_idle_unselected_sessions_without_voice_grant(self):
        self.lab.selected = ["form.tsx"]
        self.turn(self.sid, status=409, **CHAT)
        self.lab.selected = []
        self.lab.phase = "SPEC_DRAFTING"
        self.turn(self.sid, status=409, **CHAT)
        self.lab.phase = "IDLE"
        self.room.close(self.sid)
        self.lab.hands_free = True
        sid = self.grant(hands_free=True)
        self.turn(sid, status=409, **CHAT)
        self.decode.assert_not_called()

    def test_selected_long_note_reports_complete_reading_and_segment_count(self):
        self.lab.selected = ["form.tsx"]
        self.decode.return_value = "给页首加个帮助链结"
        self.second.side_effect = ["给页首加个", "帮助链接"]
        audio = bytes(12 * 32000 + 2)
        heard, done = self.turn(self.sid, audio=audio, **NOTES)
        self.assertEqual(heard["heard"], self.decode.return_value)
        self.assertEqual(done["asr_segments"], 2)
        self.assertEqual(
            done["relisten"], {"decision": "use", "text": "给页首加个帮助链接"}
        )
        self.assertEqual(self.second.call_count, 2)
        self.model.assert_not_called()

    def test_selected_number_answer_preserves_context_and_is_single_use(self):
        self.lab.selected = ["form.tsx"]
        self.question(7, NOTES)
        heard, done = self.say(8, "十六", "十六", NOTES, answer=7)
        self.assertEqual(heard["heard"], "十六")
        self.assertEqual(done["asr_resolved"], TITLE.replace("十五", "十六"))
        self.assertNotIn("asr_question", done)
        self.turn(self.sid, 9, status=409, **(NOTES | {ANSWER: "7"}))
        self.assertEqual(self.decode.call_count, 2)
        self.model.assert_not_called()

    def test_selected_unit_answer_keeps_existing_number_and_tail(self):
        self.lab.selected = ["form.tsx"]
        first = "提醒延迟十秒，保留取消按钮"
        second = first.replace("秒", "分钟")
        self.question(1, NOTES, first, second)
        heard, done = self.say(2, "分钟", "分钟", NOTES, answer=1)
        self.assertEqual(heard["heard"], "分钟")
        self.assertEqual(done["asr_resolved"], second)
        self.model.assert_not_called()

    def test_chat_number_and_unit_go_to_model_as_one_restored_request(self):
        self.question(first="刷新间隔三秒", second="刷新间隔四分钟")
        heard, delta, done = self.say(2, "五秒", "五秒", answer=1)
        self.assertEqual(heard["heard"], "五秒")
        self.assertEqual(delta, {"delta": "好"})
        self.assertEqual(done["asr_resolved"], "刷新间隔五秒")
        self.model.assert_called_once()
        self.assertEqual(self.model.call_args.kwargs["text"], "刷新间隔五秒")
        self.assertEqual(self.room.history, [("刷新间隔五秒", "好")])

    def test_repeated_disagreement_rotates_turn_and_old_cancel_is_harmless(self):
        self.question()
        self.question(2, first="十六", second="十八", answer=1)
        self.cancel(1)
        self.turn(self.sid, 3, status=409, **(CHAT | {ANSWER: "1"}))
        done = self.say(4, "十六", "十六", answer=2)[-1]
        self.assertEqual(done["asr_resolved"], TITLE.replace("十五", "十六"))
        self.model.assert_called_once()

    def test_spelling_differences_need_no_answer_but_changed_objects_do(self):
        self.lab.selected = ["form.tsx"]
        done = self.say(1, "标题最多十五个字符", "标题最多15个字", NOTES)[-1]
        self.assertFalse(done["asr_match"])
        self.assertNotIn("asr_notice", done)
        self.assertNotIn("asr_question", done)
        self.assertNotIn("relisten", done)
        for i, other in enumerate(("备注十五个字", "备注十个字"), 2):
            done = self.say(i, "标题十五个字", other, NOTES)[-1]
            self.assertEqual(done["asr_notice"], "conflict")

    def test_one_neutral_difference_keeps_first_reading_in_chat_and_notes(self):
        compact = "标题最多十个字符不改后端提示就放在输入框下方"
        cases = (
            (LIMIT, "嗯，" + LIMIT),
            (LIMIT, "呃，" + LIMIT),
            (LIMIT, LIMIT.replace("提示放", "提示就放")),
            (LIMIT, LIMIT.replace("十", "10")),
            (compact, "呃" + compact),
            ("备注最多十个字符", "呃备注最多十个字符"),
        )
        number = 0
        for headers in (CHAT, NOTES):
            self.lab.selected = [] if headers == CHAT else ["form.tsx"]
            for a, b in cases:
                for first, second in ((a, b), (b, a)):
                    with self.subTest(headers=headers, first=first, second=second):
                        number += 1
                        self.model.reset_mock()
                        heard, *reply, done = self.say(number, first, second, headers)
                        self.assertEqual(heard["heard"], first)
                        expected = {"done": True, "tokens": None, "asr_match": False}
                        if headers == CHAT:
                            expected["asr_check"] = second
                            self.assertEqual(reply, [{"delta": "好"}])
                            self.model.assert_called_once()
                            self.assertEqual(self.model.call_args.kwargs["text"], first)
                            self.assertEqual(self.room.history[-1], (first, "好"))
                        else:
                            self.model.assert_not_called()
                            self.assertFalse(reply)
                        self.assertEqual(done, expected)
                        self.assertIsNone(self.room.pending)
                        self.assertIsNone(self.room.approval)

    def test_real_conflicts_still_block_and_exact_disputes_need_short_answers(self):
        number = 0
        for headers in (CHAT, NOTES):
            self.lab.selected = [] if headers == CHAT else ["form.tsx"]
            for other, question in (
                (LIMIT.replace("不改", "改"), None),
                (LIMIT.replace("标题", "备注"), None),
                (LIMIT.replace("下方", "上方"), None),
                ("呃，" + LIMIT.replace("提示放", "提示就放"), None),
                (LIMIT.replace("十", "十五"), "数字"),
                (LIMIT.replace("字符", "字节"), "单位"),
            ):
                for first, second in ((LIMIT, other), (other, LIMIT)):
                    with self.subTest(headers=headers, first=first, second=second):
                        number += 1
                        heard, done = self.say(number, first, second, headers)
                        self.assertEqual(heard["heard"], first)
                        if question:
                            self.assertEqual(
                                done["asr_question"], f"请只补充{question}。"
                            )
                            self.cancel(number)
                        else:
                            self.assertEqual(done["asr_notice"], "conflict")
                        self.assertIsNone(self.room.approval)
        self.model.assert_not_called()
        self.assertFalse(self.room.history)

    def test_neutrality_does_not_apply_to_manual_notes_or_pending_answers(self):
        self.lab.selected = ["form.tsx"]
        other = LIMIT.replace("提示放", "提示就放")
        manual = {"X-Lab-Notes": "1"}
        done = self.say(1, LIMIT, other, manual)[-1]
        self.assertEqual(done["relisten"]["decision"], "repeat")
        self.question(2, NOTES)
        self.question(3, NOTES, LIMIT, other, answer=2)

    def test_short_answer_without_binding_never_reaches_dialogue(self):
        self.question()
        self.turn(self.sid, 2, status=409, **CHAT)
        self.assertEqual(self.decode.call_count, 1)
        self.model.assert_not_called()

    def test_cancel_close_and_expiry_forbid_short_answer_reuse(self):
        self.question()
        self.cancel(1)
        self.turn(self.sid, 2, status=409, **(CHAT | {ANSWER: "1"}))
        self.question(3)
        self.room.close(self.sid)
        self.sid = self.grant()
        self.turn(self.sid, 4, status=409, **(CHAT | {ANSWER: "3"}))
        self.question(5)
        self.room.deadline = 0
        self.turn(self.sid, 6, status=409, **(CHAT | {ANSWER: "5"}))
        self.assertEqual(self.decode.call_count, 3)
        self.model.assert_not_called()

    def test_pending_answer_is_bound_to_project_revision_and_selection(self):
        self.lab.selected = ["form.tsx"]
        self.question(1, NOTES)
        self.lab.selected = ["other.tsx"]
        self.turn(self.sid, 2, status=409, **(NOTES | {ANSWER: "1"}))
        self.cancel(1)
        self.question(3, NOTES)
        self.lab.revision += 1
        self.turn(self.sid, 4, status=409, **(NOTES | {ANSWER: "3"}))
        self.assertEqual(self.decode.call_count, 2)
        self.model.assert_not_called()

    def test_unsafe_answer_or_conflicting_subject_never_reaches_model(self):
        events = self.say(1, TITLE, OTHER.replace("标题", "备注"))
        self.assertEqual(events[-1]["asr_notice"], "conflict")
        self.question(2)
        done = self.say(3, "十六", "", answer=2)[-1]
        self.assertNotIn("asr_resolved", done)
        self.turn(self.sid, 4, status=409, **(CHAT | {ANSWER: "2"}))
        self.model.assert_not_called()
        self.assertFalse(self.room.history)

    def test_spoken_withdrawal_and_topic_change_clear_only_the_question(self):
        for i, (text, notice) in enumerate(
            (("算了", "cancelled"), ("换个话题", "changed"))
        ):
            number = 3 * i + 1
            self.question(number)
            events = self.say(number + 1, text, text, answer=number)
            self.assertEqual(events[-1]["asr_notice"], notice)
            self.assertNotIn("asr_resolved", events[-1])
            self.turn(
                self.sid, number + 2, status=409, **(CHAT | {ANSWER: str(number)})
            )
        self.model.assert_not_called()
        self.assertFalse(self.room.history)

    def test_selection_change_during_second_reading_discards_the_answer(self):
        self.lab.selected = ["form.tsx"]
        self.question(1, NOTES)

        def change_file(_):
            self.lab.selected = ["other.tsx"]
            return "十六"

        self.second.side_effect = change_file
        events = self.say(2, "十六", "十六", NOTES, answer=1)
        self.assertEqual(events[-1], {"error": True})
        self.assertFalse(any("asr_resolved" in e for e in events))
        self.lab.selected = ["form.tsx"]
        self.turn(self.sid, 3, status=409, **(NOTES | {ANSWER: "1"}))
        self.model.assert_not_called()

    def open_for_approval(self):
        self.room.close(self.sid)
        self.lab.hands_free = True
        self.lab.selected = ["form.tsx"]
        self.lab.phase = "AWAITING_APPROVAL"
        self.lab.spec = {"question": ""}
        self.lab._actions = lambda: ["approve"]
        self.sid = self.grant(hands_free=True)
        self.question(1, NOTES)

    def test_pending_question_blocks_voice_challenge_until_cancelled(self):
        self.open_for_approval()
        approve = {"X-Lab-Notes": "1", "X-Lab-Voice": "1"}
        self.decode.return_value = "确认编码"
        self.turn(self.sid, 2, status=409, **approve)
        self.assertIsNone(self.room.approval)
        self.assertEqual(self.decode.call_count, 1)
        self.cancel(1)
        (event,) = self.turn(self.sid, 3, **approve)
        self.assertEqual(event["control"], "challenge")
        self.assertEqual(event["action"], "approve")
        self.model.assert_not_called()

    def test_approval_words_cannot_fill_a_gap_or_start_a_challenge(self):
        self.open_for_approval()
        events = self.say(2, "确认编码", "十六", NOTES, answer=1)
        self.assertFalse(
            any(
                {"code", "proof", "asr_resolved", "relisten", "delta"} & e.keys()
                for e in events
            )
        )
        self.assertIsNone(self.room.approval)
        self.assertEqual(self.second.call_count, 1)
        self.model.assert_not_called()

    def test_tail_delivery_across_boundaries_and_rejected_second(self):
        for headers in (CHAT, NOTES):
            for a, b, valid in [("备注最多二", "十个字符", True), ("标题最多十个", "字符", True),
                                ("保留提示，不", "改后端", True), ("改搜索", "框", True),
                                ("十个字", "十个字", True), ("", "标题", False),
                                ("标题", "", False), ("请确", "认编码", False), ("一二", "三四", False)]:
                with self.subTest(path=headers, parts=(a, b)):
                    self.room.close(self.sid)
                    self.lab.selected = [] if headers == CHAT else ["form.tsx"]
                    self.sid = self.grant()
                    self.model.reset_mock()
                    first = a + b if valid else "把标题改成红色"
                    self.decode.return_value = first
                    self.second.side_effect = [a, b]
                    heard, *_, done = self.turn(self.sid, audio=bytes(acoustic.MAX_AUDIO + 2), **headers)
                    self.assertEqual(heard["heard"], first)
                    self.assertIsNone(self.room.approval)
                    self.assertIsNone(self.room.pending)
                    self.assertIsNone(self.lab.task)
                    if headers == CHAT:
                        self.assertEqual(self.model.call_args.kwargs["text"], first)
                    else:
                        self.model.assert_not_called()
                    if valid:
                        self.assertTrue(done["asr_match"])
                        self.assertEqual(done["asr_segments"], 2)
                        if headers == CHAT:
                            self.assertEqual(done["asr_check"], first)
                    else:
                        self.assertEqual(done, {"done": True, "tokens": None})

    def test_failed_answer_neither_delivers_bare_value_nor_allows_replay(self):
        for headers in (CHAT, NOTES):
            self.fresh_reading(headers, TITLE, OTHER)
            done = self.say(2, "十六", "", headers, answer=1)[-1]
            self.assertEqual(done, {"done": True, "tokens": None, "asr_notice": "unavailable"})
            self.assertIsNone(self.room.pending)
            self.assertFalse(self.room.history)
            self.assertIsNone(self.room.approval)
            self.model.assert_not_called()
            self.turn(self.sid, 3, status=409, **(headers | {ANSWER: "1"}))
