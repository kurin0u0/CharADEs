"""Paired local relistening with synthetic PCM and no model or microphone."""

import threading
import unittest
from unittest.mock import Mock, patch

import acoustic
from streaming_asr import MAX_PCM, WINDOW

SECOND = 32000


class Segments(unittest.TestCase):
    def test_byte_exact_cover_at_limits_and_without_silence(self):
        # Stamp each 20 ms frame with its own index.
        source = b"".join(
            (index + 1).to_bytes(2, "little") * 320
            for index in range(MAX_PCM // WINDOW)
        )
        for n in (2, 12 * SECOND, 12 * SECOND + 2, 25 * SECOND, MAX_PCM):
            with self.subTest(n=n):
                parts = list(acoustic.segments(source[:n]))
                self.assertEqual(b"".join(parts), source[:n])
                self.assertTrue(all(0 < len(p) <= 12 * SECOND for p in parts))
                self.assertEqual(len(parts) == 1, n <= 12 * SECOND)
                for p in parts[:-1]:
                    self.assertEqual(len(p) % WINDOW, 0)
                    self.assertTrue(8 * SECOND <= len(p) <= 10 * SECOND)
                if len(parts) > 1:
                    self.assertGreaterEqual(len(parts[-1]), 2 * SECOND)

    def test_prefers_quiet_valleys_and_keeps_repetitions(self):
        pcm = bytearray(b"\x00\x10" * (25 * SECOND // 2))
        for cut in (9 * SECOND, 18 * SECOND):
            pcm[cut - WINDOW : cut + 2 * WINDOW] = bytes(3 * WINDOW)
        parts = list(acoustic.segments(bytes(pcm)))
        self.assertEqual([len(p) for p in parts], [9 * SECOND, 9 * SECOND, 7 * SECOND])
        decode = Mock(side_effect=["请显示", "十个字", "十个字"])
        result = acoustic.Listener(decode).read(
            bytes(pcm), "请显示十个字十个字", threading.Event(), long=True
        )
        self.assertEqual(result, "请显示十个字十个字")
        self.assertEqual([c.args[0] for c in decode.call_args_list], parts)

    def test_invalid_and_not_opted_in_never_decode(self):
        decode = Mock()
        listener = acoustic.Listener(decode)
        for pcm in (b"", b"1", bytes(MAX_PCM + 2)):
            self.assertIsNone(listener.read(pcm, "标题", threading.Event(), long=True))
        self.assertIsNone(listener.read(bytes(MAX_PCM), "标题", threading.Event()))
        decode.assert_not_called()

    def test_long_text_segment_and_join_limits(self):
        text = "标题" * 250
        self.assertFalse(acoustic.excluded(text * 3))
        self.assertTrue(acoustic.excluded(text * 3 + "字"))
        self.assertEqual(
            acoustic.decide(text * 2 + "十五秒", text * 2 + "五十秒")["decision"],
            "repeat",
        )
        for seconds, chunk, expected in (
            (25, text, text * 3),
            (25, text + "字", None),
            (39, text, None),
        ):
            listener = acoustic.Listener(Mock(return_value=chunk))
            self.assertEqual(
                listener.read(
                    bytes(seconds * SECOND), text * 3, threading.Event(), long=True
                ),
                expected,
            )

    def test_incomplete_unsafe_and_cross_boundary_results_are_not_adopted(self):
        for parts in (
            ["标题", "", "使用红字"],
            ["标题", RuntimeError("failure"), "使用红字"],
            ["标题", "回滚", "使用红字"],
            ["请先", "停", "下"],
            ["请确", "认编", "码"],
            ["订单", "一、2", "３四"],
        ):
            with self.subTest(parts=parts):
                decode = Mock(side_effect=parts)
                self.assertIsNone(
                    acoustic.Listener(decode).read(
                        bytes(25 * SECOND), "看看标题", threading.Event(), long=True
                    )
                )

    def test_cancellation_during_decode_stops_before_next_segment(self):
        cancelled = threading.Event()

        def abandon(_):
            cancelled.set()
            return "标题"

        decode = Mock(side_effect=abandon)
        self.assertIsNone(
            acoustic.Listener(decode).read(bytes(MAX_PCM), "标题", cancelled, long=True)
        )
        self.assertEqual(decode.call_count, 1)

    def test_budget_is_for_the_whole_turn_and_capped(self):
        for size, elapsed, expected in (
            (12 * SECOND, 2.1, None),
            (12 * SECOND + 2, 3.9, "标题标题"),
            (12 * SECOND + 2, 4.1, None),
            (MAX_PCM, 45.1, None),
        ):
            with (
                self.subTest(size=size, elapsed=elapsed),
                patch.object(acoustic, "time") as clock,
            ):
                clock.monotonic.return_value = 0

                def advance(_, duration=elapsed):
                    clock.monotonic.return_value = duration
                    return "标题"

                decode = Mock(side_effect=advance)
                self.assertEqual(
                    acoustic.Listener(decode).read(
                        bytes(size), "标题", threading.Event(), long=True
                    ),
                    expected,
                )
                self.assertEqual(decode.call_count, 1 if expected is None else 2)

    def test_busy_slot_does_not_queue_or_continue_timed_out_work(self):
        arrived, release = threading.Event(), threading.Event()

        def block(_):
            arrived.set()
            release.wait(4)
            return "标题"

        decode = Mock(side_effect=block)
        listener = acoustic.Listener(decode)
        try:
            with patch.object(acoustic, "WAIT", 0.05):
                self.assertIsNone(
                    listener.read(
                        bytes(13 * SECOND), "标题", threading.Event(), long=True
                    )
                )
            self.assertTrue(arrived.wait(1))
            self.assertIsNone(listener.read(b"00", "新句子", threading.Event()))
        finally:
            release.set()
        self.assertTrue(listener.slot.acquire(timeout=1))
        listener.slot.release()
        self.assertEqual(decode.call_count, 1)
