"""Offline, deterministic A19 boundary and discard cases. No inference."""

import unittest
from dataclasses import replace
from unittest.mock import Mock

from streaming_asr import WINDOW
from tail_overlap import Binding, Prefix, plan

LOUD = b"\x00\x20" * (WINDOW // 2)
QUIET = bytes(WINDOW)
AUDIO = LOUD * 60 + QUIET * 31 + LOUD * 20
OWNER = Binding("s", 1, "scope", 1, "IDLE", ("sample",), "Notes")


class Offline(unittest.TestCase):
    def test_decide_only_on_arrival_and_once(self):
        p = Prefix()
        self.assertIsNone(p.push(0, AUDIO[:105*WINDOW]))  # 14 windows after pause
        self.assertEqual(p.push(1, AUDIO[105*WINDOW:]), 75*WINDOW)
        self.assertIsNone(p.push(2, AUDIO))
        for source in (LOUD * 55 + QUIET * 29 + LOUD * 30, LOUD * 600 + QUIET * 30 + LOUD * 16,
                       QUIET * 40 + LOUD * 40, LOUD * 40 + QUIET * 30):
            self.assertIsNone(Prefix().push(0, source))

    def test_tail_reuses_original_budget_and_exact_bytes(self):
        for source in (AUDIO, AUDIO + LOUD * 680, AUDIO + LOUD * 1450):
            p = Prefix()
            offset = p.push(0, source)
            parts, budget = plan(p, source, source, OWNER, OWNER, True)
            self.assertEqual(b"".join(parts), source)
            self.assertEqual(len(parts[0]), offset)
            self.assertTrue(all(0 < len(b) <= 384000 for b in parts))
            self.assertEqual(budget, {111: 2, 791: 4, 1561: 8}[len(source)//WINDOW])

    def test_identical_prefix_or_duration_does_not_authorize(self):
        p = Prefix()
        p.push(0, AUDIO)
        for wrong in (AUDIO[:-2]+b"12", AUDIO[WINDOW:], AUDIO[:-WINDOW], AUDIO+b"12", None):
            self.assertIsNone(plan(p, AUDIO, wrong, OWNER, OWNER, True))
        for changed in (dict(session="x"), dict(turn=2), dict(scope="y"), dict(revision=2),
                        dict(phase="READY"), dict(files=()), dict(path="Chat")):
            self.assertIsNone(plan(p, AUDIO, AUDIO, OWNER, replace(OWNER, **changed), True))
        self.assertIsNone(plan(p, AUDIO, AUDIO, None, None, True))
        self.assertIsNone(plan(p, AUDIO, AUDIO, OWNER, OWNER, False))
        with self.assertRaises(ValueError):
            p.push(2, LOUD)
        self.assertIsNone(plan(p, AUDIO, AUDIO, OWNER, OWNER, True))

    def test_fake_prefix_completes_but_cannot_resume_or_publish(self):
        from tail_overlap import observe
        # A real VAD emits the silent tail, not the entire final caption.
        source = AUDIO + QUIET * 128
        for invalid in (True, False):
            decoder = Mock(side_effect=["先不要", "确认编码"])
            out = observe(source, decoder, revoked=invalid, paced=False)
            self.assertTrue(out["drained"])
            self.assertTrue(out["discarded"])
            self.assertEqual(decoder.call_count, 1 if invalid else 2)
            self.assertNotIn("确认编码", str(out))
