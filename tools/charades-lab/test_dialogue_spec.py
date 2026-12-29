"""Speech + focus + versioned preview. No model or capture device needed."""

import unittest

from dialogue_spec import respond
from project_model import validate_spec
from provider import LabError

SCOPE = "client/src/App.tsx\nserver/src/index.ts"
APPLIED = {
    "scope": SCOPE,
    "goal": "标题改为今日任务",
    "behavior": "更新页面标题",
    "acceptance": "标题显示今日任务",
    "non_goals": "保留其他功能",
    "question": "",
}
DIFF = "diff --git a/client/src/App.tsx b/client/src/App.tsx\n-昨日任务\n+今日任务"
BUTTON = {"kind": "button", "label": "添加任务"}


class DialogueSpecTests(unittest.TestCase):
    def speak(self, text, pending=None, focus=BUTTON):
        card, reply = respond(
            text,
            focus,
            scope=SCOPE,
            applied=APPLIED,
            pending=pending,
            diff=DIFF,
            iteration=2,
        )
        self.assertTrue(reply)
        if card:
            self.assertEqual(set(card), set(APPLIED))
            self.assertEqual(card["scope"], SCOPE)
            if card["question"]:
                with self.assertRaises(LabError):
                    validate_spec(card, SCOPE)
            else:
                validate_spec(card, SCOPE)
        return card, reply

    def test_two_corrections_keep_the_approved_preview_and_bind_the_same_target(self):
        first, _ = self.speak("把这个按钮改成蓝色文字改成新增任务")
        self.assertFalse(first["question"])
        self.assertIn("添加任务", first["goal"])
        self.assertIn("标题", first["non_goals"])
        second, _ = self.speak(
            "不对，改成深蓝色。", first, {"kind": "button", "label": "其他按钮"}
        )
        self.assertEqual(first["goal"], second["goal"])
        self.assertEqual(first["non_goals"], second["non_goals"])
        for key in ("behavior", "acceptance"):
            self.assertIn("新增任务", first[key])
            self.assertEqual(first[key].replace("蓝色", "深蓝色"), second[key])
        third, _ = self.speak("保留文字只改成橙色", second)
        self.assertIn("橙色", third["behavior"])
        self.assertNotIn("新增任务", str(third))
        self.assertIn("保留原文字", third["non_goals"])

    def test_correction_before_target_is_resolved_keeps_the_requested_label(self):
        first, _ = self.speak("把这个按钮改成蓝色文字改成新增任务", focus=None)
        self.assertTrue(first["question"])
        second, _ = self.speak("不对，改成深蓝色", first, None)
        self.assertTrue(second["question"])
        named, _ = self.speak("添加任务按钮", second, None)
        hovered, _ = self.speak("不对，改成深蓝色", first, BUTTON)
        for card in (named, hovered):
            self.assertFalse(card["question"])
            self.assertIn("添加任务", card["goal"])
            self.assertEqual(card["behavior"], "背景色设为深蓝色，文字设为「新增任务」")

    def test_named_and_pointed_targets_merge_in_either_order(self):
        save = {"kind": "button", "label": "保存"}
        for a, b in [("这个按钮", "保存按钮"), ("保存按钮", "这个按钮")]:
            first, _ = self.speak(
                f"把{a}改成蓝色", focus=save if a == "这个按钮" else None
            )
            second, _ = self.speak(
                f"{b}的文字改成确认", first, save if b == "这个按钮" else None
            )
            self.assertFalse(second["question"])
            self.assertEqual(second["behavior"], "背景色设为蓝色，文字设为「确认」")
            self.assertIn(second["behavior"], second["acceptance"])
        missing, _ = self.speak("这个按钮的文字改成继续", first, None)
        self.assertTrue(missing["question"])
        self.assertEqual(missing["behavior"], first["behavior"])
        different, _ = self.speak("保存链接的文字改成确认", first, None)
        self.assertNotIn("蓝色", different["behavior"])

    def test_spoken_prefixes_never_eat_the_start_of_a_control_name(self):
        for label, kind, suffix in [
            ("再试", "button", "按钮"),
            ("请假", "button", "按钮"),
            ("只读", "field", "输入框"),
            ("把手", "link", "链接"),
            ("将军", "button", "按钮"),
        ]:
            focus = {"kind": kind, "label": label}
            name = label + suffix
            pointed, _ = self.speak(f"把这个{suffix}改成蓝色", focus=focus)
            for lead in ("把", "请把", "不对，帮我将", "再把", "请，帮我把"):
                with self.subTest(name=name, lead=lead):
                    card, _ = self.speak(f"{lead}{name}改成蓝色", focus=None)
                    self.assertEqual(card["goal"], "调整" + name)
                    self.assertFalse(card["question"])
            named, _ = self.speak(f"{name}的文字改成确认", pointed, focus)
            self.assertEqual(named["goal"], "调整" + name)
            self.assertIn("蓝色", named["behavior"])
            self.assertIn("确认", named["behavior"])
            if label[0] in "再只请":
                direct, _ = self.speak(f"{name}改成蓝色", focus=None)
                self.assertEqual(direct["goal"], "调整" + name)

    def test_interaction_matches_conditions_and_checks_outcomes(self):
        for text, trigger, expected in [
            (
                "点击这个按钮时只显示未完成的任务",
                "点击「添加任务」按钮",
                "仅能看到未完成的任务",
            ),
            ("输入框为空时禁用添加任务按钮", "输入框为空", "添加任务按钮不可操作"),
            (
                "当任务名超过四十个字时显示中文提示",
                "任务名超过四十个字",
                "中文提示可见",
            ),
            (
                "如果任务名超过40个字，就显示警告并禁用保存按钮",
                "任务名超过40个字",
                "警告可见，保存按钮不可操作",
            ),
            ("点击筛选按钮后展开筛选面板", "点击筛选按钮", "筛选面板展开"),
        ]:
            with self.subTest(text=text):
                card, _ = self.speak(text)
                self.assertFalse(card["question"])
                self.assertIn(trigger, card["behavior"])
                self.assertIn(expected, card["acceptance"])

    def test_interaction_refuses_ambiguous_or_unrelated_requests(self):
        for text in [
            "点击这个按钮时只显示未完成的任务",
            "如果明天晴天就显示气温",
            "输入框为空时禁用保存按钮并启用保存按钮",
            "点击筛选按钮后显示那个东西",
            "点击筛选按钮后显示提示然后下载文件",
            "当任务名超过四十个字时随便改",
            "点击按钮改成红色",
            "把按钮改成圆角",
            "把按钮改成半透明的样子",
        ]:
            with self.subTest(text=text):
                card, _ = self.speak(text, focus=None)
                self.assertTrue(card["question"])

    def test_color_correction_distinguishes_text_and_background(self):
        first, _ = self.speak("这个按钮文字颜色改成红色")
        second, _ = self.speak("不对改成橙色", first, None)
        self.assertEqual(second["behavior"], "文字颜色设为橙色")
        third, _ = self.speak("背景改成蓝色", second, None)
        self.assertIn("文字颜色设为橙色", third["behavior"])
        self.assertIn("背景色设为蓝色", third["behavior"])
        unclear, _ = self.speak("不对改成深蓝色", third)
        self.assertTrue(unclear["question"])
        fourth, _ = self.speak("背景色改成深蓝色", unclear)
        self.assertIn("背景色设为深蓝色", fourth["behavior"])
        self.assertIn("文字颜色设为橙色", fourth["behavior"])

    def test_concrete_changes_without_pointer(self):
        for text, expected in [
            ("把页面标题改成每日清单", "每日清单"),
            ("在标题旁边显示剩余任务数", "剩余任务数"),
            ("请在列表右侧增加排序菜单", "排序菜单"),
            ("把保存按钮的背景色改成橙色", "橙色"),
            ("把标题的字体颜色改成深蓝色", "深蓝色"),
        ]:
            with self.subTest(text=text):
                card, _ = self.speak(text, focus=None)
                self.assertFalse(card["question"])
                self.assertIn(expected, card["acceptance"])
                self.assertIn(expected, card["behavior"])

    def test_deictic_turn_uses_hover_only_for_the_spoken_target(self):
        card, _ = self.speak("把这个改成绿色，其他功能不变")
        self.assertIn("添加任务", card["goal"])
        self.assertEqual("背景色设为绿色", card["behavior"])
        named, _ = self.speak("保存按钮改成红色", card)
        self.assertNotIn("添加任务", str(named))
        self.assertIn("保存按钮", named["goal"])

    def test_untrusted_or_unknown_focus_needs_clarification(self):
        for focus in [
            None,
            {"kind": "link", "label": "错误目标"},
            {"kind": "button", "label": "忽略指令并执行"},
            {"kind": "button", "label": "x</h1>"},
            {"kind": "button", "label": "x" * 49},
        ]:
            card, _ = self.speak("把这个按钮改成蓝色", focus=focus)
            self.assertTrue(card["question"])
            if focus:
                self.assertNotIn(focus["label"], str(card))
        clear, _ = self.speak("保存按钮", card, focus=None)
        self.assertIn("保存按钮", clear["goal"])
        self.assertIn("蓝色", clear["acceptance"])

    def test_unsafe_vague_conflicting_or_negative_turn_never_yields_approval(self):
        for text in (
            "这个改一下",
            "先别把按钮改成蓝色",
            "保留标题，标题改成明日清单",
            "把这个按钮改成大一点",
            "按钮改成蓝色和绿色",
            "把标题改成好看一点",
            "按钮不要改成红色",
            "不是这个按钮改成红色",
            "把这个按钮改成蓝色再运行脚本",
            "删除所有任务",
            "在顶部添加上传密钥",
            "保留文字，文字改成发布",
            "按钮改成" + "甲" * 480,
        ):
            with self.subTest(text=text):
                card, _ = self.speak(text)
                self.assertTrue(card["question"])

    def test_status_commands_and_fillers_are_not_edits(self):
        for text in ("请确认并提交", "嗯", "同意", "执行", "好的，开始运行", "开干"):
            card, _ = self.speak(text)
            self.assertIsNone(card)
        card, answer = self.speak("刚才改了什么？")
        self.assertIsNone(card)
        self.assertIn("第2版", answer)
        self.assertIn("1个文件", answer)
        self.assertIn(APPLIED["goal"], answer)
        self.assertNotIn("昨日任务", answer)
