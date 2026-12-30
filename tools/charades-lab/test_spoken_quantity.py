"""Synthetic text only. No model, microphone, project or voice grant."""

import unittest

import acoustic
from spoken_quantity import dispute, neutral_difference


class SpokenQuantity(unittest.TestCase):
    def test_one_marker_in_a_complete_limit_request(self):
        base = "标题最多十个字符，不改后端，提示放在输入框下方"
        compact = "标题最多十个字符不改后端提示就放在输入框下方"
        for text, other in (
            (base, "嗯，" + base),
            (base, "呃，" + base),
            (base, base.replace("提示放", "提示就放")),
            (compact, "呃" + compact),
            (compact, compact.replace("就", "")),
            ("备注最多十个字符", "呃备注最多十个字符"),
            ("任务名称最多15个字。", "嗯,任务名称最多15个字。"),
        ):
            for first, second in ((text, other), (other, text)):
                with self.subTest(first=first, second=second):
                    self.assertTrue(neutral_difference(first, second))

    def test_no_exemption_for_changed_scope_or_another_edit(self):
        base = "标题最多十个字符，不改后端，提示放在输入框下方"
        positioned = base.replace("提示放", "提示就放")
        for other in (
            base,
            "嗯，" + positioned,
            "嗯，嗯，" + base,
            "嗯" + base.replace("十", "10"),
            "呃" + base.replace("字符", "字"),
            positioned.replace("十", "十五"),
            positioned.replace("字符", "字节"),
            positioned.replace("不改", "改"),
            positioned.replace("标题", "备注"),
            positioned.replace("下方", "上方"),
            positioned.replace("，", ""),
            positioned + "。",
            base.replace("最多", "就最多"),
        ):
            with self.subTest(other=other):
                self.assertFalse(neutral_difference(base, other))
                self.assertFalse(neutral_difference(other, base))
        self.assertFalse(neutral_difference("嗯" + base, "呃" + base))

    def test_never_exempt_unbounded_or_ambiguous_input(self):
        for text in (
            "最多十个字符",
            "标题至少十个字符",
            "标题最多零个字符",
            "标题最多十二三个字符",
            "标题最多10到20个字符",
            "标题最多十个字服",
            "标题最多十个字符，备注最多五个字符",
            "标题最多十个字符，超限就提示",
            "标题最多十个字符，提示放在输入框下方吗",
            "标题最多十个字符，不改后端，提示放在输入框下方，确认运行",
            "标题最多十个字符，停止编码",
            "标题最多1234个字符",
            "“标题最多十个字符”",
        ):
            with self.subTest(text=text):
                self.assertFalse(neutral_difference(text, "呃" + text))
        for prefix in (
            "标题最多十个字符，超限时",
            "标题最多十个字符，文案改成",
            "如果不改后端，",
        ):
            text = prefix + "提示放在输入框下方"
            self.assertFalse(neutral_difference(text, text.replace("放", "就放")))

    def test_frozen_focused_questions_and_original_context(self):
        for before, other, field, reply, expected in (
            (
                "标题最多十五个字符，超限显示红字",
                "标题最多五十个字符，超限显示红字",
                "数字",
                "十六",
                "标题最多十六个字符，超限显示红字",
            ),
            (
                "提醒延迟十秒，保留取消按钮",
                "提醒延迟十分钟，保留取消按钮",
                "单位",
                "分钟",
                "提醒延迟十分钟，保留取消按钮",
            ),
            ("刷新间隔三秒", "刷新间隔四分钟", "数字和单位", "五秒", "刷新间隔五秒"),
            ("十个字节", "十个字", "单位", "个字符", "十个字符"),
            ("五十", "十五", "数字", "二十二", "二十二"),
        ):
            for first, second in ((before, other), (other, before)):
                with self.subTest(first=first):
                    self.assertEqual(
                        acoustic.decide(first, second)["decision"], "repeat"
                    )
                    gap = dispute(first, second)
                    self.assertEqual(gap.question, "请只补充" + field + "。")
                    self.assertEqual(gap.complete(reply, reply), ("resolved", expected))

    def test_misheard_unit_and_number_require_both_in_a_short_answer(self):
        for a, b in (
            ("十个字服", "五十个字符"),
            ("十二个字符", "十五个字福"),
            ("十二紫符", "十五个字符"),
        ):
            gap = dispute("标题最多" + a + "，超限标红", "标题最多" + b + "，超限标红")
            self.assertEqual(gap.question, "请只补充数字和单位。")
            for short in ("十六", "个字符", "十六个字服", "十六分钟"):
                self.assertEqual(gap.complete(short, short), ("retry", ""))
            self.assertEqual(
                gap.complete("十六个字符", "16个字"),
                ("resolved", "标题最多十六个字符，超限标红"),
            )
        self.assertIsNone(dispute("十个字服", "十五秒"))
        self.assertIsNone(dispute("十个字服", "十五个字福"))

    def test_fillers_local_units_and_multiple_spellings(self):
        before = "帮我加一个提醒，设置一下延迟十秒，不要动标题。"
        gap = dispute(before, before.replace("十秒", "10分钟"))
        self.assertEqual(gap.question, "请只补充单位。")
        self.assertEqual(
            gap.complete("嗯，用秒钟吧。", "秒"),
            ("resolved", before.replace("十秒", "十秒钟")),
        )
        self.assertEqual(
            gap.complete("单位是分钟", "十分钟"),
            ("resolved", before.replace("十秒", "十分钟")),
        )
        gap = dispute("标题最多十二个字符。", "标题最多十个字")
        self.assertEqual(gap.question, "请只补充数字。")
        self.assertEqual(
            gap.complete("嗯，我说的是十六个字就行。", "16"),
            ("resolved", "标题最多十六个字符。"),
        )
        gap = dispute("最多两行", "最多十二行")
        self.assertEqual(gap.complete("就两行", "2行"), ("resolved", "最多两行"))
        gap = dispute("最多一百零三个字", "最多210个字符")
        self.assertEqual(
            gap.complete("两百零三", "203"), ("resolved", "最多两百零三个字")
        )

    def test_natural_prose_preserves_comparison_and_every_other_word(self):
        before = "加一个长度限制，标题至多十个字，多了就给一个红色提示。"
        gap = dispute(before, before.replace("十个字", "12个字符"))
        self.assertEqual(gap.question, "请只补充数字。")
        self.assertEqual(
            gap.complete("那就十六个吧", "16"),
            ("resolved", before.replace("十", "十六")),
        )
        gap = dispute("每隔10 秒钟更新", "每隔十分钟更新")
        self.assertEqual(gap.complete("秒", "秒钟"), ("resolved", "每隔10 秒更新"))
        self.assertIsNone(dispute("最多十五个字", "最多15个字符"))
        for text in (
            "给标题加一个上限，最多三个字符",
            "我觉得加一个超长提示，超过三个字以后变红",
            "上限是三个字多了就提示",
            "设置一下延迟，三秒到期",
        ):
            with self.subTest(text=text):
                gap = dispute(text, text.replace("三", "十"))
                self.assertEqual(
                    gap.complete("我刚才说的是四", "就是4吧"),
                    ("resolved", text.replace("三", "四")),
                )

    def test_no_alignment_when_object_or_qualifier_or_scope_is_unsafe(self):
        for first, second in (
            ("十一字", "十一日"),
            ("先别改成十秒", "先改成五秒"),
            ("十个字，不改标题", "十个字，改标题"),
            ("标题十个字", "备注十二个字"),
            ("最多十个字", "至少二十个字"),
            ("标题十个字，备注五个", "标题十个字，备注八个"),
            ("十到二十秒", "十到三十秒"),
            ("十还是二十秒", "十还是三十秒"),
            ("十二三秒", "三十秒"),
            ("不确定十秒还是五秒", "不确定十秒还是六秒"),
            ("三点五秒", "三点六秒"),
            ("1.5秒", "1.3秒"),
            ("-3秒", "-4秒"),
            ("负三秒", "负四秒"),
            ("少于-5", "少于-7"),
            ("+3秒", "+5秒"),
            ("标题十个字吗", "标题五个字吗"),
            ("大概五秒", "大概六秒"),
            ("约十秒", "约十二秒"),
            ("时长约为十秒", "时长约为十二秒"),
            ("十秒多", "五秒多"),
            ("十秒至", "十五秒至"),
            ("十秒—", "十五秒—"),
            ("十个字，备注一个字", "十五个字，备注一个字"),
            ("只显示一个提醒，延迟三秒", "只显示一个提醒，延迟十秒"),
            ("两个半小时", "三个半小时"),
            ("十万秒", "十五秒"),
            ("十几秒", "十二秒"),
            ("１２３４秒", "１２３６秒"),
            ("确认提交十秒", "确认提交十五秒"),
            ("请停止编码，延迟三秒", "请停止编码，延迟十秒"),
            ("延迟三秒，回滚", "延迟十秒，回滚"),
            ("", "十秒"),
            ("十秒", "十秒"),
        ):
            with self.subTest(first=first, second=second):
                self.assertIsNone(dispute(first, second))

    def test_no_guess_from_incomplete_disagreeing_or_protected_answers(self):
        gap = dispute("刷新间隔三秒", "刷新间隔四分钟")
        for answer in (
            "三",
            "秒",
            "三分钟还是五秒",
            "十二三秒",
            "三到四秒",
            "3.5秒",
            "三秒半",
            "负五秒",
            "别改成四秒",
            "四秒？",
            "等一下",
            "好的",
            "还没想好",
            "三秒，顺便改标题",
            "确认编码",
            "确认提交1234",
            "回滚",
            "停止编码",
            "五个字",
            "１２３４秒",
            "三个秒",
            "三个个月",
            "三个个",
            "单位是五",
            "把标题改成五秒",
        ):
            with self.subTest(answer=answer):
                self.assertEqual(gap.complete(answer, answer), ("retry", ""))
        for first, second in (("五秒", "六秒"), ("五秒", "五分钟"), ("五秒", None)):
            self.assertEqual(gap.complete(first, second), ("retry", ""))
        number = dispute("标题最多十个字", "标题最多十五个字")
        self.assertEqual(number.complete("十六秒", "十六秒"), ("retry", ""))
        self.assertEqual(number.complete("单位是六", "六"), ("retry", ""))
        unit = dispute("十秒", "十分钟")
        self.assertEqual(unit.complete("十五分钟", "十五分钟"), ("retry", ""))
        self.assertEqual(unit.complete("数字是分钟", "分钟"), ("retry", ""))

    def test_cancellation_and_changed_topic_are_not_replacements(self):
        gap = dispute("十秒", "十分钟")
        for text in ("取消", "算了", "不用改了", "取消这次补充"):
            self.assertEqual(gap.complete(text, text), ("cancelled", ""))
        for text in ("换个话题", "另外一个需求，帮我改按钮", "聊点别的", "换个需求"):
            self.assertEqual(gap.complete(text, text), ("changed", ""))
        self.assertEqual(gap.complete("算了", "分钟"), ("retry", ""))
