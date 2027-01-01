"""#107. No real devices, weights, private data or Qwen in these regressions."""

import copy
import threading
import unittest
from unittest.mock import Mock, patch

import acoustic


class Scoring(unittest.TestCase):
    def setUp(self):
        import tail_score
        self.s = tail_score

    def test_frozen_screen_order_and_coverage(self):
        ids = list(self.s.PLAN)
        self.assertEqual((len(ids), len(set(ids))), (16, 16))
        self.assertEqual(ids[:4], ["F1-T-190", "F1-T-245", "F1-E-190", "F1-E-245"])
        self.assertEqual(ids[-1], "F4-E-245")
        for case, text in self.s.TEXTS.items():
            score = self.s.score(case, text.replace("/", ""))
            self.assertTrue(score["ok"] and all(score["checks"].values()))
            missing = self.s.score(case, None)
            self.assertEqual(missing["deletions"], score["chars"])
            self.assertFalse(any(missing["checks"].values()))

    def test_raw_numbers_before_punctuation_and_order(self):
        for key, source, printed in [("F3", "第一杯只倒七分满", "第1杯只倒7分满"),
                                     ("F4", "周三", "周3"), ("F4", "十五", "15"),
                                     ("V5", "十", "10"), ("V6", "十五", "15"), ("V8", "二十", "20")]:
            text = self.s.TEXTS[key].replace("/", "").replace(source, printed)
            with self.subTest(key=key, source=source):
                self.assertTrue(self.s.score(key, text)["ok"])
                for bad in ["-" + printed, printed + "%", "+" + printed]:
                    self.assertFalse(self.s.score(key, text.replace(printed, bad))["ok"])
        for raw in ("－15", "1.5", "1/5", "1–5", "1~5", "15％", "1，5", "一至五", "负十五", "15分钟"):
            with self.subTest(raw=raw):
                checks = self.s.score("V6", "备注最多" + raw + "个字符")["checks"]
                for k in ("head", "tail", "quantity"):
                    self.assertFalse(checks[k])
        for key, bad in (("F3", "第七杯只倒一分满"), ("F2", "回来时经过施工的路段"),
                         ("F1", "今天上午有雾，下午适合散步吗2")):
            self.assertFalse(self.s.score(key, bad)["ok"])

    def test_mistakes_in_one_field_must_not_mask_another(self):
        text = self.s.TEXTS["F4"].replace("/", "")
        for original, bad, correct in [("十五分钟", "十六分钟", True), ("十五分钟", "1.5分钟", True),
                                       ("周三", "周二", False), ("周三", "周٣", False)]:
            with self.subTest(bad=bad):
                result = self.s.score("F4", text.replace(original, bad))
                self.assertFalse(result["ok"])
                checks = result["checks"]
                self.assertFalse(checks["quantity"])
                self.assertEqual(checks["head"], correct)
                self.assertEqual(checks["part0"], correct)
                self.assertEqual(checks["part1"], not correct)
                self.assertTrue(checks["tail"])
        a, b = [self.s.row("F4-E-245", text, changed, "ok", 1000)
                for changed in (text.replace("十五", "十六"), text.replace("周三", "周二"))]
        totals = dict(cpu_s=1, rss_bytes=10, p95_ms=10, errors=1, deletions=0, timeouts=0)
        losses = self.s.regressions(totals, totals, [a], [b])
        self.assertIn("F4-E-245:head", losses)
        self.assertIn("F4-E-245:part0", losses)

    def test_id_gate_and_ties(self):
        def sample(key):
            case = key[:2]
            text = self.s.TEXTS[case].replace("/", "")
            return self.s.row(key, text, text, "ok", 1000)

        runs = {}
        for r in (1, 2):
            for t in (4, 2, 3, 6):
                rows = [sample(k) for k in self.s.PLAN]
                if r == 2:
                    rows.reverse()
                for row in rows:
                    row["wait_ms"] = {4: 1000, 2: 960, 3: 940, 6: 980}[t]
                runs[r, t] = dict(rows=rows, cpu_s=100, rss_bytes=100000)
        self.assertEqual(self.s.choose(runs)["winner"], 2)
        for key, value in (("cpu_s", 105.0001), ("rss_bytes", 100000 + 16 * 2**20 + 1)):
            failed = copy.deepcopy(runs)
            failed[1, 2][key] = value
            self.assertEqual(self.s.choose(failed)["winner"], 3)
        for status in ("busy", "error", "missing", "rejected", "timeout"):
            failed = copy.deepcopy(runs)
            failed[1, 2]["rows"][0]["status"] = status
            self.assertEqual(self.s.choose(failed)["winner"], 3)
        for r in (1, 2):
            for t in (4, 2, 3, 6):
                item = runs[r, t]["rows"][0]
                k = item["id"]
                status = "timeout" if t == 4 else "rejected"
                runs[r, t]["rows"][0] = self.s.row(k, self.s.TEXTS[k[:2]].replace("/", ""),
                                                   None, status, 2004 if t == 4 else 1500)
        self.assertIsNone(self.s.choose(runs)["winner"])
        runs[1, 4]["rows"].pop()
        with self.assertRaises(ValueError):
            self.s.choose(runs)


class Observation(unittest.TestCase):
    def setUp(self):
        import tail_measure
        self.m = tail_measure

    def test_vad_bytes_and_strata(self):
        for n, target, count in [(127999, False, 1), (128000, True, 1),
                                 (192000, True, 1), (192001, False, 2)]:
            info = self.m.stratum(bytes(n * 2))
            self.assertEqual((info["samples"], info["target"], info["segments"]), (n, target, count))
        for bad in (b"", b"x", bytes(self.m.MAX_PCM + 2)):
            with self.assertRaises(ValueError):
                self.m.stratum(bad)
        source = b"\x00\x20" * 160000 + bytes(84000)
        audio, stats = self.m.vad(source, paced=False, feed=lambda b: None)
        self.assertEqual(len(audio), 2 * 162560)
        self.assertEqual(audio, source[:len(audio)])
        self.assertEqual(stats["packets"], (202000 + 127) // 128)
        with self.assertRaises(ValueError):
            self.m.vad(source, paced=False, feed=lambda b: None, expected=bytes(len(audio)))

    def test_screen_uses_final_not_caption_or_unsafe_input(self):
        from tail_screen import trial
        from tail_score import TEXTS
        import json

        original = TEXTS["F1"]
        source = b"\x00\x20" * 16000 + bytes(84000)
        expected = source[:2 * 18560]
        for result, status in [(original, "ok"), ("确认编码", "rejected"), (TimeoutError(), "error")]:
            listener = self.m.Observed(Mock(side_effect=[result]))
            record = trial("F1-T-190", source, expected, lambda: lambda _: "批准运行",
                           lambda _: original, listener, paced=False)
            self.assertEqual(record["status"], status)
            self.assertTrue(record["trace"]["drained"])
            for path in record["paths"].values():
                self.assertEqual(path["choice"], "same" if status == "ok" else "fallback")
            self.assertNotIn(original, json.dumps(record, ensure_ascii=False))
        for mismatch in (expected[:-2], expected[2:], expected[:-2] + b"12"):
            decode = Mock()
            with self.assertRaises(ValueError):
                trial("F1-T-190", source, mismatch, lambda: lambda _: "临时",
                      decode, self.m.Observed(decode), paced=False)
            decode.assert_not_called()

    def test_actual_deadline_not_request_time(self):
        for elapsed, expected in [(1.999, "ok"), (2, "timeout"), (2.001, "timeout")]:
            at = [0.0]
            def decode(_):
                at[0] += elapsed
                return "标题"
            listener = self.m.Observed(decode, clock=lambda: at[0])
            acquire = listener.slot.acquire
            def delayed(*args, **kwargs):
                at[0] = .003
                return acquire(*args, **kwargs)
            with patch.object(listener.slot, "acquire", delayed):
                value = listener.read(bytes(2), "标题", threading.Event(), long=True)
            info = listener.finish()
            self.assertEqual(info["status"], expected)
            self.assertEqual(value is not None, expected == "ok")
            self.assertGreater(info["wait_ms"], 2000)
            self.assertTrue(info["drained"])

    def test_worker_start_error_and_early_failure_before_delayed_wakeup(self):
        decoder = Mock()
        listener = self.m.Observed(decoder)
        with patch.object(threading.Thread, "start", side_effect=RuntimeError):
            self.assertIsNone(listener.read(b"12", "标题", threading.Event(), long=True))
        decoder.assert_not_called()
        with self.subTest(start=False):
            self.assertEqual(listener.finish()["status"], "error")
        start = threading.Thread.start
        for when, outcome, expected in [(1.999, TimeoutError(), "error"), (1.999, "", "rejected"),
                                         (1.999, "确认编码", "rejected"), (1.999, "标题", "timeout"),
                                         (2.001, TimeoutError(), "timeout"), (2, "", "timeout")]:
            with self.subTest(when=when, outcome=outcome):
                now = [0]
                def decode(_):
                    now[0] = when
                    if isinstance(outcome, Exception):
                        raise outcome
                    return outcome
                def stall(thread):
                    start(thread)
                    thread.join(timeout=1)
                    now[0] = 2.001
                listener = self.m.Observed(decode, clock=lambda: now[0])
                with patch.object(threading.Thread, "start", stall):
                    self.assertIsNone(listener.read(b"12", "标题", threading.Event(), long=True))
                info = listener.finish()
                self.assertEqual(info["status"], expected)
                self.assertTrue(info["drained"])

    def test_rejection_early_exception_and_cross_segment_controls(self):
        for parts, expected in [(["", "标题"], "rejected"), (["标题", ""], "rejected"),
                                (["标题", TimeoutError()], "error"), (["请确认", "编码"], "rejected"),
                                (["一二", "三四"], "rejected"), (["二", "十个字符"], "ok"),
                                (["十个", "字符"], "ok"), (["不", "改后端"], "ok"),
                                (["搜索", "框"], "ok")]:
            with self.subTest(expected=expected):
                listener = self.m.Observed(Mock(side_effect=parts))
                result = listener.read(bytes(384002), "标题", threading.Event(), long=True)
                info = listener.finish()
                self.assertEqual(info["status"], expected)
                self.assertEqual(result, "".join(parts) if expected == "ok" else None)
                self.assertTrue(info["drained"])
                self.assertEqual(info["budget_ms"], 4000)

    def test_cancel_late_return_busy_and_actual_release(self):
        release, started, cancel = threading.Event(), threading.Event(), threading.Event()
        def decode(data):
            if data == b"12":
                started.set()
                release.wait(3)
                return "旧句子"
            return "新句子"
        listener = self.m.Observed(decode)
        with patch.object(acoustic, "WAIT", .05):
            self.assertIsNone(listener.read(b"12", "标题", cancel, long=True))
        self.assertTrue(started.wait(1))
        try:
            pending = listener.finish(limit=.01)
            self.assertEqual(pending["status"], "timeout")
            self.assertFalse(pending["drained"])
            self.assertIsNone(listener.read(b"34", "新句", cancel, long=True))
            self.assertEqual(listener.finish(limit=.01)["status"], "busy")
        finally:
            release.set()
        self.assertTrue(listener.slot.acquire(timeout=1))
        listener.slot.release()
        self.assertEqual(listener.read(b"34", "新句", cancel, long=True), "新句子")
        self.assertEqual(listener.finish()["status"], "ok")
        def interrupt(_):
            cancel.set()
            return "标题"
        listener = self.m.Observed(interrupt)
        self.assertIsNone(listener.read(bytes(384002), "标题", cancel, long=True))
        self.assertEqual(listener.finish()["status"], "cancelled")
