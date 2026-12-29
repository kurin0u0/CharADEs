"""Conversation gate over authenticated loopback, with no subscription or live devices."""

import json
import threading
import unittest
from unittest.mock import Mock

from clarify import ASK_LIMIT, LABELS, clarify, dialogue_payload, resolve, upper_bound
from local_spec import DraftTurn
from realtime import Room
from test_project_http import ProjectHTTPFixture

CARD = {
    "goal": "新增任务", "behavior": "最多十个字符", "acceptance": "超长有提示",
    "non_goals": "不改布局", "scope": "app.py", "question": "",
}


class Conversation(ProjectHTTPFixture):
    def setUp(self):
        super().setUp()
        self.action("select", file="app.py")
        self.action("clarify", notes=["增加限制"], status=409)
        self.lab.realtime = "local"
        self.lab.stream_notes = True
        self.ask = self.lab.clarifier = Mock()

    def finish(self):
        self.lab.worker.join(3)
        self.assertFalse(self.lab.worker.is_alive())
        self.assertIsNone(self.lab.task)
        self.draft.assert_not_called()
        self.edit.assert_not_called()
        self.assertFalse((self.home / "worktrees").exists())
        return self.lab.state()

    def say(self, words, result, answer):
        self.ask.return_value = result, answer, None
        reply = self.action("clarify", notes=[words])
        self.assertEqual(reply["actions"], ["stop"])
        state = self.finish()
        self.assertEqual(state["clarification"], answer)
        return state

    def test_question_answer_and_revision(self):
        q = "上限是多少？"
        ask = dict(CARD, behavior="", question=q)
        original = self.say("限制任务名称长度", ask, q)
        self.assertNotIn("approve", original["actions"])
        self.action("approve", status=409)
        first = self.say("十个字符", CARD, "请核对")
        self.assertEqual(first["previous"], ask)
        self.assertEqual(self.ask.call_args.args[:3], (["十个字符"], ask, "app.py"))
        self.assertIn("approve", first["actions"])
        updated = self.say("改成十二", dict(CARD, behavior="最多十二个字符"), "已更新")
        self.assertEqual(updated["previous"], CARD)
        self.action("approve", revision=first["revision"], status=409)
        self.assertEqual(updated["spec"]["non_goals"], CARD["non_goals"])
        chat = self.say("你觉得呢", None, "建议保留提示")
        for key in ("spec", "previous", "transcript", "phase"):
            self.assertEqual(chat[key], updated[key])
        self.assertEqual(self.action("reset")["clarification"], "")

    def test_chat_alone_cannot_start_work(self):
        state = self.say("你好", None, "你好，想改哪里？")
        self.assertIsNone(state["spec"])
        self.assertNotIn("approve", state["actions"])
        self.assertEqual(state["phase"], "IDLE")
        for text in ("提交", "批准", "确认", "开干", "停止任务", "", "坏\n句子"):
            self.action("clarify", notes=[text], status=409)
        self.action("clarify", notes=["新需求"], scope="other.py", status=409)
        self.action("clarify", notes=["新需求"], approve=True, status=409)
        self.assertEqual(self.ask.call_count, 1)

    def test_reply_expires_with_grant_but_accepted_card_survives(self):
        room = Room(self.lab, self.decode, Mock(), captions=Mock())
        self.addCleanup(room.close)
        first = room.open(self.lab.revision, "local", audio_only=True)
        self.say("最多十个字符", CARD, "请核对")
        room.close(first)
        self.assertEqual(self.lab.state()["clarification"], "")
        self.assertEqual(self.lab.state()["spec"], CARD)

        second = room.open(self.lab.revision, "local", audio_only=True)
        entered, release = threading.Event(), threading.Event()

        def delayed(*args):
            entered.set()
            release.wait(3)
            return dict(CARD, behavior="最多十二个字符"), "旧会话答复", None

        self.ask.side_effect = delayed
        self.action("clarify", notes=["十二个字符"])
        try:
            self.assertTrue(entered.wait(2))
            room.close(second)
            third = room.open(self.lab.revision, "local", audio_only=True)
        finally:
            release.set()
        result = self.finish()
        self.assertEqual(result["spec"]["behavior"], "最多十二个字符")
        self.assertEqual(result["clarification"], "")
        self.ask.side_effect = None
        self.say("你觉得呢", None, "新答复")
        room.close(second)
        self.assertEqual(self.lab.state()["clarification"], "新答复")
        room.close(third)
        self.assertEqual(self.lab.state()["clarification"], "")

    def test_cancel_failure_and_wrong_scope_preserve_card(self):
        first = self.say("限制为十个字符", CARD, "核对上限")
        entered, stopped = threading.Event(), threading.Event()

        def delayed(notes, previous, scope, turn):
            turn.interrupt(stopped.set)
            entered.set()
            stopped.wait(3)
            return dict(previous, goal="迟到"), "过时答复", None

        self.ask.side_effect = delayed
        self.action("clarify", notes=["改成二十"])
        self.assertTrue(entered.wait(2))
        self.action("approve", status=409)
        self.action("clarify", notes=["不能并发"], status=409)
        self.action("stop")
        self.assertTrue(stopped.wait(1))
        result = self.finish()
        self.assertEqual(result["spec"], first["spec"])
        self.assertFalse(result["clarification"])
        self.ask.side_effect = None
        for bad in (dict(CARD, scope="other.py"), dict(CARD, acceptance="")):
            self.ask.return_value = bad, "伪造的回答", None
            self.action("clarify", notes=["修改"])
            result = self.finish()
            self.assertEqual(result["spec"], first["spec"])
            self.assertTrue(result["error"])
            self.assertFalse(result["clarification"])
            self.assertIn("clarify", result["actions"])


class Intent(unittest.TestCase):
    def test_explicit_limit_reply_and_repetition(self):
        pending, _ = self.patch("给订单加个长度限制")
        for text, value in (("长度限制九字符", "九"), ("长度限制为 9 个字符", "9"),
                            ("最大长度是九个字。", "九"), ("字数上限，9个字", "9")):
            with self.subTest(text=text):
                ready, _ = self.patch(text, pending, "追问", 行为="订单最多三十个字符", 回答="继续说明")
                self.assertEqual(ready["behavior"], "订单最多" + value + "个字符")
                self.assertIn(ready["behavior"], ready["acceptance"])
                self.assertFalse(ready["question"])
                for repeat in (text, value + "个字符"):
                    same, _ = self.patch(repeat, ready, 行为="重新设置限制")
                    self.assertEqual(same or ready, ready)
        for bad in ("长度限制九个字或者十个字", "别改长度限制为九个字", "长度限制为九个字吗"):
            held, _ = self.patch(bad, pending, 行为="猜测", 验收="猜测")
            for key in ("behavior", "acceptance", "question"):
                self.assertEqual((held or pending)[key], pending[key])
        queued, _ = self.patch("再给备注加个长度限制", pending)
        first, _ = self.patch("长度限制为九个字符", queued)
        self.assertEqual(first["question"], "备注" + ASK_LIMIT)
        self.assertNotIn("备注", first["behavior"])

    def test_review_does_not_reopen_or_answer_a_question(self):
        pending, _ = self.patch("给订单加个长度限制")
        ready, _ = self.patch("九个字", pending)
        for prior in (pending, ready, dict(ready, question="怎样验证修改？")):
            for word in ("核对", "我已核对。", "核对了", "确认，确认", "核对 Spec", "喝对了", "对了"):
                changed, reply = self.patch(word, prior, 行为="重新核对资料")
                self.assertIsNone(changed)
                self.assertIn(prior["question"] or "屏幕", reply)
        changed, _ = self.patch("新增核对订单的按钮", ready, "补充", 行为="增加核对按钮")
        self.assertTrue(changed["question"])
        self.assertIn("核对按钮", changed["behavior"])

    def patch(self, raw, previous=None, kind="修改", **delta):
        model = dict.fromkeys(LABELS, "")
        model.update(类型=kind, **delta)
        return resolve(json.dumps(model), [raw], previous, "app.py")

    def test_numbers_are_not_invented_or_left_in_unrelated_fields(self):
        q, text = self.patch("给任务加个长度限制", 行为="限制为20字", 验收="20字", 限制="20字")
        self.assertEqual(text, "任务" + ASK_LIMIT)
        self.assertNotIn("20", str(q))
        self.assertIn(ASK_LIMIT, json.loads(dialogue_payload(["十个字符"], q))["messages"][-1]["content"])
        first, _ = self.patch("十个字符", q)
        repeated = dict(first, goal="任务限十个字符")
        self.assertEqual(upper_bound("改成十二个", repeated)["goal"], "任务限十二个字符")
        second, _ = self.patch("超过上线时返回422，保留输入", first)
        self.assertIn("超过上限", second["behavior"])
        updated, _ = self.patch("改成十二个", second, 行为="最多十个字符", 限制="最多十个字符")
        self.assertNotIn("十个字符", str(updated))
        self.assertIn("十二个字符", updated["acceptance"])
        self.assertIn("422", updated["behavior"])
        self.assertIn("保留输入", updated["behavior"])
        self.assertFalse(updated["question"])
        for raw in ("至少5个字", "1个字或2个字", "不是十二个", "别改成23个字符"):
            self.assertIsNone(upper_bound(raw, q))
            self.assertTrue(self.patch(raw, q, 行为="猜测", 验收="猜测")[0]["question"])

    def test_short_replies_and_ambiguity(self):
        title, _ = self.patch("修改标题", kind="追问", 目标="修改标题", 回答="想改为什么？")
        named, _ = self.patch("项目工作台", title, kind="追问")
        self.assertIn("项目工作台", named["acceptance"])
        self.assertFalse(named["question"])
        old = dict(CARD, goal="改按钮", behavior="按钮改为蓝色", acceptance="蓝色按钮可点击")
        new, _ = self.patch("不对换成绿色", old, kind="修改", 行为="蓝色")
        self.assertNotIn("蓝色", str(new))
        self.assertEqual(new["acceptance"], "绿色按钮可点击")
        self.assertEqual(new["non_goals"], old["non_goals"])
        uncertain, _ = self.patch("换成绿色", dict(old, behavior="蓝色按钮和红色标题"))
        self.assertTrue(uncertain["question"])
        self.assertEqual(self.patch("谢谢", new)[0], None)
        self.assertIsNone(self.patch("你觉得呢", new, "咨询", 目标="覆盖", 回答="我已经提交")[0])

    def test_additions_and_protected_limits(self):
        keep, _ = self.patch("保留输入框", CARD, "限制", 行为="删除输入框")
        self.assertEqual(keep["behavior"], CARD["behavior"])
        self.assertEqual(keep["non_goals"], "不改布局；保留输入框")
        more, _ = self.patch("再加字数提示", keep, "补充", 行为="显示字数", 验收="看见字数")
        self.assertIn("显示字数", more["behavior"])
        self.assertIn(CARD["behavior"], more["behavior"])

    def test_focused_limit_preserves_other_clauses(self):
        old = dict(CARD, behavior="新增任务后显示剩余数", acceptance="新增后剩余数加一")
        question, _ = self.patch("再给任务名称加个长度限制", old, "补充", 行为="限制二十个字")
        self.assertEqual(question["question"], "任务名称" + ASK_LIMIT)
        first, _ = self.patch("十个字符", question)
        self.assertIn("十个字符", first["behavior"])
        second, _ = self.patch("超过时显示错误", first)
        last, _ = self.patch("改成十二个", second)
        for card in (first, second, last):
            self.assertFalse(card["question"])
            for key in ("behavior", "acceptance", "non_goals"):
                self.assertIn(old[key], card[key])
        for key in ("behavior", "acceptance"):
            self.assertIn("十二个字符", last[key])
            self.assertIn("显示错误", last[key])
            self.assertNotIn("十个字符", last[key])

    def test_each_limit_belongs_to_its_own_field(self):
        title = "任务名称最多十个字符"
        original = dict(CARD, behavior=title, acceptance="核对" + title)
        waiting, _ = self.patch("再给备注加个长度限制", original, "追问", 回答="备注的上限是多少？")
        self.assertIn("备注", waiting["question"])
        self.assertEqual(waiting["behavior"], title)
        added, _ = self.patch("二十个字符", waiting, 行为="任务名称最多二十个字符")
        for key in ("behavior", "acceptance"):
            self.assertIn(title, added[key])
            self.assertIn("备注最多二十个字符", added[key])
        self.assertFalse(added["question"])
        ask, _ = self.patch("改成十个字符", added)
        self.assertTrue(ask["question"])
        self.assertEqual(ask["behavior"], added["behavior"])
        same, _ = self.patch("备注改成十个字符", ask)
        self.assertFalse(same["question"])
        revised, _ = self.patch("备注改成十五个字符", same)
        for key in ("behavior", "acceptance"):
            self.assertIn(title, revised[key])
            self.assertIn("备注最多十五个字符", revised[key])
            self.assertNotIn("备注最多十个字符", revised[key])

    def test_partial_field_name_never_creates_an_extra_bound(self):
        rules = "任务名称最多十个字符；备注最多二十个字符"
        old = dict(CARD, behavior=rules, acceptance=rules)
        ask, _ = self.patch("改成十五个字符", old)
        for text in ("名称", "十五个字符", "名称改成十个字符"):
            ask, _ = self.patch(text, ask, 行为="猜测", 验收="猜测")
            self.assertTrue(ask["question"])
            self.assertEqual(ask["behavior"], rules)
        focus, _ = self.patch("任务名称", ask)
        changed, _ = self.patch("十五个字符", focus)
        self.assertEqual(changed["behavior"], "任务名称最多十五个字符；备注最多二十个字符")
        self.assertFalse(changed["question"])

    def test_second_missing_bound_cannot_smuggle_a_guess(self):
        old = dict(CARD, behavior="任务名称最多十个字符", acceptance="核对任务名称最多十个字符")
        first, _ = self.patch("再给备注加个长度限制", old)
        next_card, _ = self.patch("再给标题加个长度限制", first, "补充", 行为="标题最多九十个字符", 验收="检查九十个字符")
        self.assertIn("备注", next_card["question"])
        self.assertNotIn("九十", str(next_card))
        partial, _ = self.patch("二十个字符", next_card)
        self.assertIn("标题", partial["question"])
        self.assertIn("备注最多二十个字符", partial["behavior"])
        final, _ = self.patch("八个字符", partial)
        self.assertFalse(final["question"])
        for key in ("behavior", "acceptance"):
            for item in ("任务名称最多十个字符", "备注最多二十个字符", "标题最多八个字符"):
                self.assertIn(item, final[key])

    def test_shared_colour_and_followup_do_not_clear_approval_gate(self):
        for behavior in ("按钮蓝色；标题蓝色", "按钮蓝色；标题红色", "按钮和标题都是蓝色"):
            old = dict(CARD, goal="样式", behavior=behavior, acceptance=behavior)
            waiting, _ = self.patch("换成绿色", old, 行为="全改绿")
            self.assertTrue(waiting["question"])
            self.assertEqual(waiting["behavior"], behavior)
            extra, _ = self.patch("再显示字数", waiting, "补充", 行为="显示字数", 验收="能看到字数")
            self.assertEqual(extra["question"], waiting["question"])
            self.assertIn("显示字数", extra["behavior"])
            cancelled, _ = self.patch("颜色不改了", extra, "限制")
            self.assertFalse(cancelled["question"])
            self.assertEqual(cancelled["behavior"], extra["behavior"])
            if "；" in behavior:
                named, _ = self.patch("标题", extra)
                self.assertFalse(named["question"])
                self.assertEqual(named["behavior"], "按钮蓝色；标题绿色；显示字数")
                self.assertEqual(named["acceptance"], "按钮蓝色；标题绿色；能看到字数")
        generic = dict(CARD, question="提示要显示在哪里？")
        for kind in ("补充", "修改"):
            extra, _ = self.patch("再显示字数", generic, kind, 行为="显示字数", 验收="能看到字数")
            self.assertEqual(extra["question"], generic["question"])
            self.assertIn(generic["behavior"], extra["behavior"])

    def test_named_corrections_preserve_unrelated_behavior(self):
        for subject, before, after in (("按钮", "蓝色", "绿色"), ("排序", "升序", "降序")):
            card = dict(CARD, goal="任务页", behavior=subject + before + "；新增任务后显示剩余数",
                        acceptance=subject + "显示" + before + "；剩余数加一")
            fixed, _ = self.patch("不对，" + subject + "改为" + after, card, "订正",
                                  行为=subject + "改为" + after, 验收=subject + "显示" + after)
            self.assertIn("新增任务后显示剩余数", fixed["behavior"])
            self.assertIn("剩余数加一", fixed["acceptance"])
            self.assertIn(after, fixed["behavior"])
            self.assertNotIn(before, str(fixed))
            self.assertFalse(fixed["question"])
        unchanged, _ = self.patch("改成绿色", dict(card, behavior="甲排序升序；乙排序降序"), "订正",
                                  行为="显示绿色", 验收="绿色可见")
        self.assertTrue(unchanged["question"])

    def test_named_bound_updates_implicit_acceptance_or_asks(self):
        card = dict(CARD, behavior="任务名称最多十个字符", acceptance="超过十个字符时返回422")
        fixed, _ = self.patch("改成十二个", card)
        self.assertIn("超过十二个字符时返回422", fixed["acceptance"])
        self.assertNotIn("十个字符", str(fixed))
        ambiguous = dict(card, behavior=card["behavior"] + "；备注最多十个字符")
        result, _ = self.patch("备注改为十二个", ambiguous)
        self.assertTrue(result["question"])

    def test_title_answer_is_a_value_not_an_instruction(self):
        title, _ = self.patch("修改标题", kind="追问", 目标="修改标题", 回答="想改为什么？")
        for raw in ("标题叫工作台", "标题就叫工作台", "把标题改成工作台", "工作台"):
            parsed, _ = self.patch(raw, title, 行为="标题改为工作台", 验收="看到工作台")
            self.assertEqual(parsed["behavior"], "标题改为工作台")
            self.assertEqual(parsed["acceptance"], "看到工作台")
            guessed, _ = self.patch(raw, title, kind="追问")
            self.assertEqual(guessed["behavior"], "标题改为工作台")

    def test_mixed_requirements_accumulate_constraints(self):
        old = dict(CARD, behavior="按钮蓝色", acceptance="看到蓝色按钮")
        new, _ = self.patch("按钮改为绿色，保留字号", old, 行为="按钮改为绿色", 验收="看到绿色按钮", 限制="保留字号")
        self.assertEqual(new["non_goals"], "不改布局；保留字号")
        self.assertIn("绿色", new["behavior"])
        implicit, _ = self.patch("按钮改为绿色，保留字号", old, 行为="按钮改为绿色", 验收="看到绿色按钮")
        self.assertEqual(implicit["non_goals"], new["non_goals"])
        more, _ = self.patch("再加搜索框，别动接口", new, "补充", 行为="搜索框", 验收="看见搜索框", 限制="别动接口")
        self.assertEqual(more["non_goals"], "不改布局；保留字号；别动接口")
        self.assertIn("绿色", more["behavior"])
        self.assertIn("搜索框", more["behavior"])

    def test_batch_answers_then_corrects_atomically(self):
        waiting = dict(CARD, behavior="", acceptance="", question="备注" + ASK_LIMIT)
        original = waiting.copy()
        turn, inputs = DraftTurn(1), []

        def run(t, data):
            inputs.append(json.loads(data)["messages"][-1]["content"])
            t.usage = {"input_tokens": 10, "output_tokens": 3}
            result = dict.fromkeys(LABELS, "")
            result["类型"] = "咨询" if inputs[-1].endswith("谢谢") else "修改"
            yield json.dumps(result)

        spec, reply, usage = clarify(run, ["十个字符", "改成十二个", "谢谢"], waiting, "app.py", turn)
        self.assertEqual(spec["behavior"], "备注最多十二个字符")
        self.assertFalse(spec["question"])
        self.assertIn("草稿已更新", reply)
        self.assertEqual(len(inputs), 3)
        self.assertIn("备注最多十个字符", inputs[1])
        self.assertEqual(usage, {"input_tokens": 30, "output_tokens": 9})

        other = dict(waiting, behavior="任务名称最多十个字符", acceptance="核对任务名称最多十个字符")
        changed, _, _ = clarify(run, ["十个字符", "改成十二个"], other, "app.py", turn)
        self.assertEqual(changed["behavior"], "任务名称最多十个字符；备注最多十二个字符")
        self.assertFalse(changed["question"])

        def fail(t, data):
            if "十二" in json.loads(data)["messages"][-1]["content"]:
                yield "null"
            else:
                yield from run(t, data)

        with self.assertRaises(ValueError):
            clarify(fail, ["十个字符", "改成十二个"], waiting, "app.py", turn)
        self.assertEqual(waiting, original)

    def test_immediate_correction_does_not_answer_the_next_question(self):
        def run(t, data):
            yield json.dumps(dict.fromkeys(LABELS, "修改"))

        waiting = dict(CARD, behavior="任务名称最多十个字符", acceptance="核对任务名称最多十个字符",
                       question="备注" + ASK_LIMIT + "随后确认标题的上限。")
        changed, reply, _ = clarify(run, ["十个字符", "改成十二个", "改为十三个", "谢谢"],
                                    waiting, "app.py", DraftTurn(1))
        self.assertEqual(changed["behavior"], "任务名称最多十个字符；备注最多十三个字符")
        self.assertNotIn("标题", changed["acceptance"])
        self.assertEqual(changed["question"], "标题" + ASK_LIMIT)
        self.assertEqual(reply, changed["question"])
        for raw in ("不对，十二个", "不对十二个字符", "最多十二个", "限制为十二个", "十二个字符"):
            changed, _, _ = clarify(run, ["十个字符", raw], waiting, "app.py", DraftTurn(1))
            self.assertEqual(changed["behavior"], "任务名称最多十个字符；备注最多十二个字符")
            self.assertEqual(changed["question"], "标题" + ASK_LIMIT)
        for notes in (["取消刚才的限制", "算了"], ["改成十二个", "取消刚才的限制", "别改了"]):
            result, _, _ = clarify(run, notes, CARD, "app.py", DraftTurn(1))
            self.assertIsNone(result)
        for original in (None, dict(CARD, non_goals="不改无关功能")):
            result, _, _ = clarify(run, ["取消字号限制"], original, "app.py", DraftTurn(1))
            self.assertIsNone(result)

    def test_explicitly_remove_only_the_named_constraint(self):
        old = dict(CARD, non_goals="不改布局；不改字号")
        for extra in ("不改布局", "", "不改布局；不改字号"):
            new, _ = self.patch("取消不改字号的限制，把字号改为十八像素", old,
                                目标="不改字号", 行为="字号改为十八像素", 验收="字号为十八像素", 限制=extra)
            self.assertNotIn("不改字号", str(new))
            self.assertEqual(new["non_goals"], "不改布局")
            self.assertIn("十八像素", new["behavior"])
            self.assertFalse(new["question"])
        unclear, _ = self.patch("取消刚才的限制", old, 行为="随意改动", 验收="都改了")
        self.assertTrue(unclear["question"])
        self.assertEqual(unclear["non_goals"], old["non_goals"])
        for text in ("算了", "不取消了", "保留原限制", "别改了"):
            kept, reply = self.patch(text, unclear, "咨询")
            self.assertEqual(kept, old)
            self.assertIn("保留", reply)
        resolved, _ = self.patch("取消不改布局的限制", unclear, "限制")
        self.assertEqual(resolved["non_goals"], "不改字号")
        self.assertFalse(resolved["question"])

    def test_withdrawal_clears_pending_changes_but_not_the_previous_card(self):
        def run(t, data):
            yield json.dumps(dict.fromkeys(LABELS, "修改"))

        for stop in ("算了", "别改了", "算了吧"):
            card, reply, _ = clarify(run, ["改成十二个", stop], CARD, "app.py", DraftTurn(1))
            self.assertIsNone(card)
            self.assertIn("当前方案不变", reply)
        card, _, _ = clarify(run, ["改成十二个", "算了", "改成八个"], CARD, "app.py", DraftTurn(2))
        self.assertEqual(card["behavior"], "最多八个字符")
        self.assertEqual(CARD["behavior"], "最多十个字符")

    def test_short_answer_inherits_a_unique_question_subject(self):
        old = dict(CARD, goal="任务页", behavior="按钮绿色；新增任务后显示剩余数",
                   acceptance="按钮显示绿色；剩余数加一", question="按钮要放在哪里？")
        card, _ = self.patch("右下角", old, 行为="按钮置于右下角", 验收="按钮在右下角")
        self.assertFalse(card["question"])
        for key in ("behavior", "acceptance"):
            self.assertIn("绿色", card[key])
            self.assertIn("右下角", card[key])
            self.assertIn("剩余数", card[key])
        more, _ = self.patch("列表下方", old, "补充", 行为="按钮放在列表下方", 验收="按钮位于列表下方")
        self.assertIn("列表下方", more["behavior"])
        self.assertFalse(more["question"])
        both = dict(old, behavior="按钮绿色；次要按钮蓝色")
        unsure, _ = self.patch("右下角", both, 行为="按钮置于右下角", 验收="按钮在右下角")
        self.assertTrue(unsure["question"])
        self.assertEqual(unsure["behavior"], both["behavior"])
        more, _ = self.patch("列表下方", both, "补充", 行为="按钮放在列表下方", 验收="按钮位于列表下方")
        self.assertEqual(more, both)
        verbs = dict(old, behavior="按钮蓝色；页面显示字数", acceptance="按钮蓝色；页面显示字数",
                     question="按钮要显示在哪里？")
        for kind in ("修改", "补充"):
            unclear, _ = self.patch("右下角", verbs, kind, 行为="显示在右下角", 验收="显示在右下角")
            self.assertEqual(unclear, verbs)
            named, _ = self.patch("右下角", verbs, kind, 行为="按钮显示在右下角", 验收="按钮显示在右下角")
            self.assertFalse(named["question"])
            self.assertEqual(named["behavior"], "按钮蓝色，按钮显示在右下角；页面显示字数")

    def test_different_subject_keeps_question_and_position_answer_replaces(self):
        title = dict(CARD, goal="任务页", behavior="按钮蓝色；标题显示任务",
                     acceptance="按钮显示蓝色；看到任务标题", question="标题要改成什么？")
        rev, _ = self.patch("按钮改为绿色", title, 行为="按钮改为绿色", 验收="按钮显示绿色")
        self.assertEqual(rev["behavior"], "按钮改为绿色；标题显示任务")
        self.assertEqual(rev["question"], title["question"])
        pos = dict(title, behavior="按钮在左上角；新增任务后显示剩余数",
                   acceptance="按钮位于左上角；剩余数加一", question="按钮要放在哪里？")
        relative, _ = self.patch("列表下方", pos, 行为="按钮放在列表下方", 验收="按钮在列表下方")
        self.assertEqual(relative["behavior"], "按钮在列表下方；新增任务后显示剩余数")
        for kind in ("修改", "补充"):
            new, _ = self.patch("右下角", pos, kind, 行为="按钮置于右下角", 验收="按钮在右下角")
            self.assertFalse(new["question"])
            self.assertNotIn("左上角", str(new))
            for key in ("behavior", "acceptance"):
                self.assertIn("右下角", new[key])
                self.assertIn("剩余数", new[key])

    def test_initial_bound_and_named_change_keep_the_subject(self):
        question, _ = self.patch("给任务名称加个长度限制")
        self.assertEqual(question["question"], "任务名称" + ASK_LIMIT)
        first, _ = self.patch("十个字符", question)
        self.assertEqual(first["behavior"], "任务名称最多十个字符")
        last, _ = self.patch("任务名称改成十二个", first)
        self.assertFalse(last["question"])
        for key in ("behavior", "acceptance"):
            self.assertIn("任务名称最多十二个字符", last[key])
            self.assertNotIn("十个字符", last[key])

    def test_copy_answer_replaces_only_the_old_display_value(self):
        old = dict(CARD, goal="任务页", behavior="标题显示任务；新增任务后显示剩余数",
                   acceptance="标题为任务；剩余数加一", question="标题要改成什么？")
        updated, _ = self.patch("工作台", old, 行为="标题显示工作台", 验收="标题为工作台")
        self.assertEqual(updated["behavior"], "标题显示工作台；新增任务后显示剩余数")
        self.assertEqual(updated["acceptance"], "标题为工作台；剩余数加一")
        self.assertFalse(updated["question"])

    def test_overflow_response_updates_the_independent_check(self):
        rule = "任务名称最多十个字符，超过上限时返回422"
        old = dict(CARD, behavior=rule, acceptance="超过上限时返回422；剩余数不变")
        changed, _ = self.patch("超过上限时返回400", old, "订正", 行为="超过上限时返回400", 验收="返回400")
        self.assertFalse(changed["question"])
        self.assertIn("剩余数不变", changed["acceptance"])
        for key in ("behavior", "acceptance"):
            self.assertIn("返回400", changed[key])
            self.assertNotIn("422", changed[key])
        for check in ("超过上限时返回422；超过上限时返回422", "超长时返回422", "收到 HTTP 422"):
            prior = dict(old, acceptance=check)
            unclear, _ = self.patch("超过上限时返回400", prior)
            self.assertTrue(unclear["question"])
            self.assertEqual(unclear["acceptance"], check)

    def test_pending_overflow_reply_is_atomic_and_cannot_change_other_checks(self):
        old = dict(CARD, behavior="任务名称最多十个字符，超过上限时返回422",
                   acceptance="超长时返回422；剩余数不变")
        pending, _ = self.patch("超过上限时返回400", old)
        changed, _ = self.patch("验收改为超长时返回400", pending, 验收="超长时返回400")
        self.assertFalse(changed["question"])
        self.assertIn("超过上限时返回400", changed["behavior"])
        self.assertEqual(changed["acceptance"], "超长时返回400；剩余数不变")
        self.assertNotIn("422", str(changed))
        self.assertIn("400", pending["question"])
        for reply in ("改标题", "验收改为超长时返回403", "验收改为登录返回400", "验收改为超长时返回400或422"):
            held, _ = self.patch(reply, pending, 行为="换了", 验收="超长时返回400")
            self.assertEqual(held, pending)
        kept, _ = self.patch("取消本次订正", pending)
        self.assertEqual(kept, old)
        for check in ("超长时返回422；超长时返回422", "登录返回422", "收到 HTTP 422；必须返回422"):
            held, _ = self.patch("超过上限时返回400", dict(old, acceptance=check))
            reply, _ = self.patch("验收改为超长时返回400", held, 验收="超长时返回400")
            self.assertTrue(reply["question"])
            self.assertEqual(reply["acceptance"], check)

    def test_natural_answer_keeps_the_question_subject_and_raw_evidence(self):
        q, _ = self.patch("那个，给订单备注加个字数限制吧", 行为="备注最多五个字", 验收="五个字")
        self.assertEqual(q["question"], "订单备注" + ASK_LIMIT)
        self.assertFalse(q["behavior"])
        raw = "嗯，我想的是十二个字就行"
        payload = json.loads(dialogue_payload([raw], q))["messages"][-1]["content"]
        self.assertIn("目标：", payload)
        self.assertIn(raw, payload)
        self.assertNotIn("app.py", payload)
        for text in (raw, "嗯那个十二个字就行", "我说的是十二个字", "我想改成十二个字吧",
                     "订单备注长度限制在十二个字以内", "十二个紫符", "十二个字福", "十二个字服", "就按十二个走",
                     "我觉得啊，就先定在十二个字符吧", "订单备注呢就给它限制在十二个字吧",
                     "最多不要超过十二个字", "十二个字以内", "上限是十二个吧"):
            with self.subTest(text=text):
                spec, _ = self.patch(text, q, "追问", 目标="换目标", 行为="猜", 限制="不超过42个字", 验收="猜")
                self.assertEqual(spec["behavior"], "订单备注最多十二个字符")
                self.assertIn(spec["behavior"], spec["acceptance"])
                self.assertEqual(spec["goal"], q["goal"])
                self.assertNotIn("42", str(spec))
                self.assertFalse(spec["question"])
                self.assertIsNone(self.patch("嗯，还是十二个字吧", spec)[0])
        changed, _ = self.patch("我刚说错了，改成15个吧，字号别动", spec)
        self.assertEqual(changed["behavior"], "订单备注最多15个字符")
        self.assertIn("字号别动", changed["non_goals"])
        self.assertNotIn("十二", str(changed))
        more, _ = self.patch("十个字吧，超过就显示红色提示，保留输入", q)
        self.assertIn("超过就显示红色提示", more["acceptance"])
        self.assertIn("保留输入", str(more))

    def test_no_guess_on_uncertain_speech_even_if_the_model_confidently_edits(self):
        q, _ = self.patch("给订单备注加个长度限制")
        ready, _ = self.patch("十个字", q)
        for raw in ("按十二个字或十五个字吧", "不是十二个字", "十二个岁", "十二个字节",
                    "十到十五个字", "差不多十五个字", "至少十五个", "十二三个字", "十一二个",
                    "先别改成十五个", "先别改纯十五个", "十五个是不是太多了", "十二个字吗？",
                    "我刚说错了该纯实无盾吧", "十五个字，或更多", "不要改为十五个",
                    "先改到15个字还是12个好", "十五个字，超过十二个就截掉", "十五个字左右", "十二个字，或者别改", "十二个字，别改成十个字",
                    "换成三秒", "十二个字，超长时保留收入", "一百零十个字", "先别改了"):
            for old in (q, ready):
                with self.subTest(raw=raw, old=old["question"]):
                    new, _ = self.patch(raw, old, "补充", 行为="订单备注最多15个字符", 验收="验证15个字符")
                    for key in ("goal", "behavior", "acceptance", "non_goals"):
                        self.assertEqual((new or old)[key], old[key])
                    self.assertTrue(new is None or new["question"])
        unknown, _ = self.patch("给订单备注加个长数限制", 行为="强行补五个字", 验收="五个字")
        self.assertTrue(unknown["question"])
        self.assertNotIn("五个字", str(unknown))
        # A similar sound outside the length context has no numeric meaning here.
        title, _ = self.patch("标题改成十二个字福", 行为="标题改成十二个字福", 验收="看到十二个字福")
        self.assertIn("字福", title["behavior"])

    def test_subject_and_value_in_one_sentence_do_not_depend_on_model_guesses(self):
        for raw in ("订单备注长度限制在十二个字以内", "给订单备注加个长度限制，十二个字就行"):
            new, _ = self.patch(raw, 行为="标题最多五个字", 验收="验收五个字")
            self.assertEqual(new["behavior"], "订单备注最多十二个字符")
            self.assertFalse(new["question"])
            self.assertNotIn("五个字", str(new))
            changed, _ = self.patch("改成十五个字吧", new)
            self.assertNotIn("十二", str(changed))
        for raw in ("订单备注长度限制在十二还是十五个字", "给订单备注加个长度限制，差不多十二个字",
                    "订单备注长度限制在十二个字节"):
            pending, _ = self.patch(raw, 行为="标题最多五个字", 验收="验收五个字")
            self.assertTrue(pending["question"])
            self.assertFalse(pending["behavior"])

    def test_oral_answer_in_batch_does_not_fill_the_unseen_second_question(self):
        def stream(_, payload):
            yield json.dumps(dict.fromkeys(LABELS, "补充"))

        waiting = dict(CARD, behavior="", acceptance="", question="备注" + ASK_LIMIT + "随后确认标题的上限。")
        changed, _, _ = clarify(stream, ["嗯十二个字就行", "我说错了，改为十五个吧"],
                                waiting, "app.py", DraftTurn(1))
        self.assertEqual(changed["behavior"], "备注最多十五个字符")
        self.assertEqual(changed["question"], "标题" + ASK_LIMIT)
        self.assertEqual(changed["non_goals"], "不改布局")
        fresh, _ = self.patch("就按九个走", changed)
        self.assertIn("标题最多九个字符", fresh["behavior"])

    def test_oral_context_for_other_elements(self):
        color = dict(CARD, goal="按钮", behavior="按钮红色", acceptance="按钮显示红色")
        blocked, _ = self.patch("按钮别改成绿色", color, 行为="按钮绿色", 验收="按钮绿色")
        self.assertEqual((blocked or color)["behavior"], color["behavior"])
        changed, _ = self.patch("嗯，那还是用蓝色吧", color, 行为="按钮绿色")
        self.assertEqual(changed["behavior"], "按钮蓝色")
        mixed, _ = self.patch("把那个按钮改成蓝色，字号别动", color, 行为="按钮蓝色", 验收="按钮显示蓝色")
        self.assertIn("字号别动", mixed["non_goals"])
        self.assertIn("不改布局", mixed["non_goals"])
        place = dict(color, question="按钮要放在哪里？")
        for raw, proposed, ok in (("我想让它在右上角就好", "右上角", True),
                                  ("放到列表下方吧", "列表下方", True),
                                  ("左上角还是右下角", "右下角", False),
                                  ("右上角吧", "右下角", False),
                                  ("右上角吧", "搜索框右上角", False),
                                  ("别放在右上角", "右上角", False)):
            updated, _ = self.patch(raw, place, "补充", 行为="按钮放在" + proposed, 验收="按钮在" + proposed)
            if ok:
                self.assertFalse(updated["question"])
                self.assertIn(proposed, updated["acceptance"])
                self.assertIn("红色", updated["behavior"])
            else:
                self.assertEqual(updated, place)

    def test_mixed_denial_is_scoped_to_its_own_clause(self):
        old = dict(CARD, goal="按钮", behavior="按钮红色", acceptance="按钮显示红色")
        for text in ("把按钮改成绿色，标题不要改成首页", "标题别改成首页，把按钮改成绿色"):
            spec, _ = self.patch(text, old, 行为="按钮改成绿色", 验收="按钮显示绿色")
            self.assertIn("绿色", spec["behavior"])
            self.assertIn("首页", spec["non_goals"])
            self.assertIn("不改布局", spec["non_goals"])
        refused, _ = self.patch("按钮别改成绿色，保留布局", old, 行为="按钮绿色", 验收="按钮绿色")
        self.assertEqual((refused or old)["behavior"], old["behavior"])

    def test_location_answers_keep_options_open_and_containers_intact(self):
        old = dict(CARD, goal="按钮", behavior="按钮放在左上角", acceptance="按钮在左上角",
                   question="按钮要放在哪里？")
        for raw in ("右上角或者保持原样", "右上角还是原处", "要不放在右上角",
                    "就放在右上角的菜单里吧", "放在右上角第二个菜单旁边吧"):
            kept, _ = self.patch(raw, old, "补充", 行为="按钮放在右上角", 验收="按钮在右上角")
            self.assertEqual(kept, old)
        placed, _ = self.patch("就放在右上角的菜单里吧", old, "补充",
                               行为="按钮放在右上角的菜单里", 验收="按钮在右上角的菜单里")
        self.assertFalse(placed["question"])
        for key in ("behavior", "acceptance"):
            self.assertIn("右上角的菜单里", placed[key])
            self.assertNotIn("左上角", placed[key])

    def test_retracted_speech_never_overrides_a_pending_or_existing_limit(self):
        pending, _ = self.patch("给订单备注加个长度限制")
        ready, _ = self.patch("十个字", pending)
        for prior in (pending, ready):
            for raw in ("算了别改", "改成十五个，先别改", "改成十五个，先不要改", "十五个字，不改了",
                        "先别改", "改成十五个，不想改了", "还是算了", "改成十五个，别改上限"):
                with self.subTest(raw=raw):
                    held, _ = self.patch(raw, prior, 行为="订单备注最多十五个字符", 验收="十五个字")
                    self.assertEqual((held or prior)["behavior"], prior["behavior"])
        old = dict(CARD, goal="按钮", behavior="按钮放在左上角", acceptance="按钮在左上角",
                   question="按钮要放在哪里？")
        for raw in ("不想放在右上角", "不能放在右上角", "不用放在右上角", "别放在右上角"):
            kept, _ = self.patch(raw, old, 行为="按钮在右上角", 验收="按钮在右上角")
            self.assertEqual(kept, old)

    def test_every_clause_can_cancel_or_deny_a_change(self):
        waiting, _ = self.patch("给备注加个长度限制")
        ready, _ = self.patch("十个字", waiting)
        for prior in (waiting, ready):
            for rejection in ("先别改", "我还是不改了", "算了", "不要改", "先别改了吧", "先别动", "暂时不要动了", "就先别调整了"):
                for raw in ("改成十五个，" + rejection + "，布局不变",
                            rejection + "，改成十五个，布局不变"):
                    with self.subTest(raw=raw):
                        result, _ = self.patch(raw, prior, 行为="备注最多十五个字符", 验收="十五个字")
                        self.assertEqual((result or prior)["behavior"], prior["behavior"])
        old = dict(CARD, goal="按钮", behavior="按钮红色", acceptance="按钮显示红色")
        for denial in ("布局不要调整", "不用增加说明", "不要新增任务", "不能添加按钮",
                       "暂时不要把标题设为首页", "现在不想调整", "先别把标题改成首页"):
            blocked, _ = self.patch("按钮别改成绿色，" + denial, old, 行为="按钮绿色", 验收="按钮绿色")
            self.assertEqual((blocked or old)["behavior"], old["behavior"])
        fake, _ = self.patch("按钮别改成绿色，标题改成首页", old, 行为="按钮改成绿色", 验收="看到绿色")
        self.assertEqual((fake or old)["behavior"], old["behavior"])

    def test_constraints_obligations_and_same_value_on_different_elements(self):
        old = dict(CARD, goal="按钮", behavior="按钮红色", acceptance="按钮显示红色")
        for text in ("禁止添加按钮", "布局不要调整"):
            restricted, _ = self.patch(text, old, "限制", 限制=text)
            self.assertEqual(restricted["behavior"], old["behavior"])
            self.assertIn(text, restricted["non_goals"])
            self.assertIn(old["non_goals"], restricted["non_goals"])
        for text in ("不能不把按钮改成绿色", "不得不把按钮改成绿色，字号别动"):
            changed, _ = self.patch(text, old, 行为="按钮改成绿色", 验收="按钮显示绿色")
            self.assertIn("绿色", changed["behavior"])
            self.assertNotIn("绿色", changed["non_goals"])
            if "字号" in text:
                self.assertIn("字号别动", changed["non_goals"])
        for denial in ("标题不要改成绿色", "不要把标题改成绿色"):
            raw = "把按钮改成绿色，" + denial
            changed, _ = self.patch(raw, old, 目标="把标题改成绿色", 行为="按钮改成绿色", 验收="按钮显示绿色", 限制=denial)
            self.assertNotIn("标题", changed["goal"])
            self.assertIn("绿色", changed["behavior"])
            self.assertIn(denial, changed["non_goals"])
            wrong, _ = self.patch(raw, old, 行为="按钮和标题改成绿色", 验收="按钮和标题都显示绿色")
            self.assertEqual((wrong or old)["behavior"], old["behavior"])

    def test_extra_model_edits_are_not_authorized_by_an_unrelated_clause(self):
        question, _ = self.patch("给备注加个长度限制")
        ready, _ = self.patch("十个字", question)
        for old in (question, ready):
            for refusal in ("暂不调整", "我先别动", "无需调整", "我暂时不改了", "我不改", "先不要动"):
                raw = "改成十五个，" + refusal + "，布局不变"
                with self.subTest(raw=raw):
                    changed, _ = self.patch(raw, old, 行为="备注最多十五个字符", 验收="十五个字符")
                    self.assertEqual((changed or old)["behavior"], old["behavior"])
        old = dict(CARD, goal="按钮", behavior="按钮红色", acceptance="按钮显示红色")
        for raw in ("按钮别改成绿色了，标题改成首页", "别改成绿色吧，标题改成首页",
                    "别改成绿也别改成蓝，标题改成首页", "按钮不改成绿色，布局不调整",
                    "布局不要调整，标题改成首页"):
            with self.subTest(raw=raw):
                changed, _ = self.patch(raw, old, 行为="按钮绿色、标题首页、调整布局", 验收="标题首页")
                self.assertEqual((changed or old)["behavior"], old["behavior"])

    def test_every_separate_restriction_blocks_a_spurious_change(self):
        old = dict(CARD, goal="按钮", behavior="按钮红色", acceptance="按钮显示红色")
        for lead in ("不能不把", "不得不把", "把"):
            for keep in ("字号别动", "保留字号", "不要调整字号", "字号不变", "不要改字号"):
                raw = lead + "按钮改成绿色，" + keep
                with self.subTest(raw=raw):
                    wrong, _ = self.patch(raw, old, 行为="按钮改成绿色，字号改成20", 验收="按钮显示绿色，字号为20")
                    self.assertEqual((wrong or old)["behavior"], old["behavior"])
                    true, _ = self.patch(raw, old, 行为="按钮改成绿色", 验收="按钮显示绿色")
                    self.assertEqual(true["behavior"], "按钮改成绿色")
                    self.assertIn(keep, true["non_goals"])

    def test_unidentified_or_overlapping_denials_keep_the_old_behavior(self):
        old = dict(CARD, goal="按钮", behavior="按钮红色", acceptance="按钮显示红色")
        for raw, topic in (("按钮改成绿色，别改成绿色", "按钮"),
                           ("按钮颜色改成绿色，按钮不要改成绿色", "按钮颜色"),
                           ("按钮改成绿色，按钮颜色别改", "按钮"),
                           ("按钮改成绿色，先不要改成绿色", "按钮"),
                           ("不对按钮改成绿色", "按钮"), ("不对布局调整", "布局")):
            with self.subTest(raw=raw):
                result, _ = self.patch(raw, old, 行为=topic + "绿色", 验收="显示绿色")
                self.assertEqual((result or old)["behavior"], old["behavior"])

    def test_restriction_cannot_inject_an_unspoken_model_goal_or_constraint(self):
        old = dict(CARD, goal="按钮", behavior="按钮红色", acceptance="按钮显示红色")
        changed, _ = self.patch("禁止添加按钮", old, "限制", 目标="连带修改", 行为="按钮改成绿色",
                                验收="按钮绿色", 限制="不改布局；删除搜索")
        self.assertEqual(changed, dict(old, non_goals="不改布局；禁止添加按钮"))

    def test_mixed_changes_need_an_explicit_subject_and_independent_protection(self):
        old = dict(CARD, goal="按钮", behavior="按钮红色", acceptance="按钮显示红色")
        for text in ("改成绿色，按钮别改", "按钮别动，改成绿色", "改成绿色，标题别改",
                     "按钮改成绿色，但是别改", "按钮改成绿色，这个别动",
                     "按钮改成绿色，不要改绿色", "按钮改成绿色，原样别动",
                     "按钮改成绿色，颜色别动"):
            for kind in ("修改", "限制"):
                with self.subTest(text=text, kind=kind):
                    result, _ = self.patch(text, old, kind, 行为="按钮改成绿色" if "按钮改成" in text else "改成绿色",
                                           验收="显示绿色")
                    self.assertEqual(result["behavior"], old["behavior"])
                    self.assertTrue(result["question"])
        for text in ("不能不把按钮改成绿色", "把按钮改成绿色，标题不要改成绿色"):
            changed, _ = self.patch(text, old, "限制", 行为="按钮改成绿色", 验收="显示绿色")
            self.assertEqual(changed["behavior"], "按钮改成绿色")
            self.assertNotIn("按钮改成绿色", changed["non_goals"])
        unclear, _ = self.patch("把按钮改成绿色，字号别动", old, "限制", 限制="字号别动")
        self.assertEqual(unclear["behavior"], old["behavior"])
        self.assertTrue(unclear["question"])

    def test_mixed_clause_separator_and_target_are_both_explicit(self):
        old = dict(CARD, goal="按钮", behavior="按钮红色", acceptance="按钮显示红色")
        for raw in ("不要改标题、把按钮改成绿色", "把按钮改成绿色、不要改标题",
                    "不要改标题、按钮改成绿色", "按钮改成绿色、不要改标题"):
            amended, _ = self.patch(raw, old, 行为="按钮改成绿色", 验收="按钮显示绿色")
            self.assertEqual(amended["behavior"], "按钮改成绿色")
            self.assertIn("不要改标题", amended["non_goals"])
            self.assertNotIn("按钮", amended["non_goals"])
        for clause in ("但是改成绿色", "把这里改成绿色", "颜色改成绿色", "这个改成绿色",
                       "添加这个", "把那个颜色改成绿色", "把它改成绿色"):
            with self.subTest(clause=clause):
                blocked, _ = self.patch("按钮别动，" + clause, old, 行为=clause, 验收="显示绿色")
                self.assertEqual(blocked["behavior"], old["behavior"])
                self.assertTrue(blocked["question"])

    def test_enumerations_preserve_the_whole_constraint_and_are_not_withdrawals(self):
        old = dict(CARD, goal="备注", behavior="备注最多10个字符", acceptance="备注最多10个字符",
                   non_goals="不要改标题")
        for keep in ("不要改标题、按钮", "标题、按钮别动", "标题别改、别动", "不要改、不要动标题"):
            with self.subTest(keep=keep):
                changed, _ = self.patch(keep, old, "限制", 限制=keep)
                self.assertEqual(changed["behavior"], old["behavior"])
                self.assertFalse(changed["question"])
                self.assertIn(keep, changed["non_goals"])
        same, _ = self.patch("最多10个字符，不要改标题、按钮", old, "限制")
        self.assertIn("不要改标题、按钮", same["non_goals"])
        self.assertEqual(same["behavior"], old["behavior"])
        for raw in ("改成十五个、先别改", "先别动、改成十五个"):
            held, _ = self.patch(raw, old, 行为="十五个字", 验收="十五个字")
            self.assertEqual((held or old)["behavior"], old["behavior"])

    def test_withdrawal_never_depends_on_where_the_edit_verb_was(self):
        old = dict(CARD, goal="备注", behavior="备注最多10个字符", acceptance="备注最多10个字符")
        for prefix in ("改成十五个字，超过就提示", "十五个字", "改成十五个，保留字号"):
            for stop in ("算了", "先别改", "别动", "还是不改了"):
                with self.subTest(prefix=prefix, stop=stop):
                    result, _ = self.patch(prefix + "、" + stop, old, 行为="十五个字", 验收="十五个字")
                    self.assertIsNone(result)
        for stop in ("保留标题、算了", "先别动、算了", "算了、不改了", "保留标题、还是不改了",
                     "先别改、保留标题", "不要动了、标题别改", "保留标题、那就不修改了吧"):
            with self.subTest(stop=stop):
                self.assertIsNone(self.patch(stop, old, "限制", 限制=stop)[0])

    def test_listed_objects_share_their_negation(self):
        old = dict(CARD, goal="按钮", behavior="按钮红色", acceptance="按钮显示红色")
        for raw in ("不要把标题、按钮改成绿色", "不要将标题、按钮改成绿色", "禁止把标题、列表、按钮改成绿色",
                    "不要改标题、不要把列表、按钮改成绿色", "不要改标题、禁止把列表、按钮改成绿色"):
            for kind in ("修改", "限制"):
                with self.subTest(raw=raw, kind=kind):
                    held, _ = self.patch(raw, old, kind, 行为="按钮改成绿色", 验收="按钮显示绿色")
                    self.assertEqual(held["behavior"], old["behavior"])
                    self.assertTrue(held["question"] or raw in held["non_goals"])

    def test_constraint_identity_is_not_substring_matching(self):
        for prior, keep in (("不要改按钮颜色", "不要改按钮"), ("不要改按钮", "不要改按钮颜色")):
            old = dict(CARD, goal="备注", behavior="备注最多10个字符", acceptance="备注最多10个字符",
                       non_goals=prior)
            for count in ("10", "20"):
                with self.subTest(count=count, prior=prior):
                    raw = f"最多{count}个字符，{keep}"
                    changed, _ = self.patch(raw, old, "限制")
                    self.assertEqual(changed["non_goals"].split("；"), [prior, keep])
                    self.assertIn(count + "个字符", changed["behavior"])
                    self.assertIsNone(self.patch(raw, changed, "限制")[0])

        raw = "不要改按钮颜色，不要改按钮"
        both, _ = self.patch(raw, CARD, "限制", 限制=raw)
        self.assertEqual(both["non_goals"], "不改布局；不要改按钮颜色；不要改按钮")
        kept, _ = self.patch("取消不要改按钮的限制", both, "限制")
        self.assertEqual(kept["non_goals"], "不改布局；不要改按钮颜色")

    def test_schema_and_model_data_boundary(self):
        req = json.loads(dialogue_payload(["短答"], CARD))
        self.assertNotIn("app.py", str(req))
        self.assertTrue(req["response_format"]["json_schema"]["strict"])
        valid = json.dumps(dict.fromkeys(LABELS, "修改"), ensure_ascii=False)
        for bad in ("null", "{}", valid[:-1]+', "scope":"foo"}',
                    valid[:-1]+', "行为":"bad"}', valid.replace("修改", "x"*65),
                    valid.replace("修改", "授权")):
            with self.assertRaises(ValueError):
                resolve(bad, ["改按钮"], CARD, "app.py")
