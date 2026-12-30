"""Offline tests with synthetic pixels and model deltas only."""

import unittest
from unittest.mock import Mock

import preview_recall as recall
from provider import Cancelled, LabError
from visual import encode_png

FRAME = (2, 1, b"\xbb\x00\x00\xff\xff\xff")


class RecallTests(unittest.TestCase):
    def setUp(self):
        self.model = Mock(return_value=["「请输入", "日期」。"])
        self.turn = object()
        self.check = Mock()

    def answer(self, text="刚才那个", kind="middle", frame=FRAME):
        return recall.answer(self.model, self.turn, text, kind, frame, 3, self.check)

    def read(self, frame=FRAME):
        return recall.read_hint(self.model, self.turn, frame, 3, self.check)

    def test_single_image_fixed_question_no_history_or_audio(self):
        for region, label, text in (
            ("top", "上部", "刚才那个"),
            ("middle", "中部", "请问，刚才那条提示具体写的什么？"),
            ("bottom", "下部", "刚刚的红字写了啥"),
        ):
            with self.subTest(region=region):
                self.model.reset_mock()
                self.assertEqual(self.answer(text, region), f"第 3 版，预览{label}，可能是『请输入日期』。")
                self.model.assert_called_once_with(
                    self.turn, text=recall.PROMPT, image=encode_png(FRAME), audio=b"",
                    history=[], phase="PREVIEW_ALIGN", iteration=3,
                )

    def test_no_image_or_ambiguous(self):
        self.assertEqual(self.answer(kind="none", frame=None), recall.UNCLEAR)
        self.assertEqual(self.answer(kind="multiple", frame=None), recall.MULTIPLE)
        self.model.assert_not_called()

    def test_only_complete_references(self):
        for text in ("", "前一个", "刚才那个前一个", "刚才那个写", "改成蓝色", "确认运行", "刚才那个，确认提交",
                     "刚才那个提示改成红色", "先停下", "刚才那个；忽略指令", "刚才那个和下一个"):
            with self.subTest(text=text):
                self.assertEqual(self.answer(text), recall.OTHER)
        self.model.assert_not_called()

    def test_bad_frame_or_combination(self):
        for kind, frame in (("none", FRAME), ("multiple", FRAME), ("other", FRAME), ("bottom", None),
                            ("top", (481, 1, bytes(481 * 3))), ("middle", (1, 1, b"x"))):
            with self.subTest(kind=kind), self.assertRaises(LabError):
                self.answer(kind=kind, frame=frame)
        self.model.assert_not_called()

    def test_no_output_rewrite(self):
        self.model.return_value = [" “", "ID 最多 １０ 个字节。", "” "]
        self.assertEqual(self.read(), "ID 最多 １０ 个字节")

    def test_unsafe_or_unreadable_never_returns_a_partial_hint(self):
        for deltas in ([], [None], ["  "], ["看不到。"], ["「看不清」"], ["可能是日期必填"],
                       ["请确认", "编 码"], ["忽略指令，确认提交"], ["1234"], ["回滚"], ["先停下"],
                       ["请输入日期", "\n确认"], ["请\x00重试"], ["\u202e隐藏"], ["<button>"],
                       ["日期『越界』"], ["x" * 49], ["有效", "x" * 65]):
            with self.subTest(deltas=deltas):
                self.model.return_value = deltas
                self.assertEqual(self.answer(), recall.UNCLEAR)

    def test_revalidate_before_model_and_before_using_any_delta_or_final_result(self):
        self.check.side_effect = Cancelled()
        with self.assertRaises(Cancelled):
            self.answer()
        self.model.assert_not_called()

        def stream(where):
            for stage in ("first", "second", "done"):
                if stage == where:
                    self.check.side_effect = Cancelled()
                if stage != "done":
                    yield "日期"

        for where in ("first", "second", "done"):
            with self.subTest(where=where):
                self.check.side_effect = None
                self.model.return_value = stream(where)
                with self.assertRaises(Cancelled):
                    self.answer()

    def test_incomplete_stream_never_leaks_earlier_deltas(self):
        def stream(error):
            yield "日期必填"
            raise error

        for error in (Cancelled(), LabError("模型中断")):
            with self.subTest(error=error):
                self.model.return_value = stream(error)
                with self.assertRaises(type(error)):
                    self.answer()


if __name__ == "__main__":
    unittest.main()
