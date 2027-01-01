"""No model required. Caption bytes are not final audio."""

import unittest

from acoustic import MAX_AUDIO
from acoustic_tail_probe import confirmed_cuts, replay


def cuts(final, *chunks):
    return confirmed_cuts(enumerate(chunks), final, lambda: False)


class TailTests(unittest.TestCase):
    def test_only_completed_prefixes_are_equal_at_the_boundary(self):
        audio = bytes(MAX_AUDIO)
        self.assertEqual(cuts(audio, audio), [])
        self.assertEqual(cuts(audio, audio, bytes(2)), [])
        self.assertEqual(cuts(audio + bytes(2), audio), [])
        self.assertEqual(cuts(audio + bytes(2), audio, bytes(2)), [MAX_AUDIO + 2])
        self.assertEqual(cuts(audio + bytes(2), audio, bytes(2), bytes(64000)), [MAX_AUDIO + 2])

    def test_no_reuse_on_corruption_cancellation_or_gap(self):
        audio = bytes(MAX_AUDIO+2)
        self.assertEqual(cuts(audio, b"xx"+audio[2:]), [])
        self.assertEqual(cuts(audio, audio, b"x"), [])
        missing = [(0, audio), (2, bytes(2))]
        self.assertEqual(confirmed_cuts(missing, audio, lambda: False), [])
        cancelled = iter([False, False, True])
        self.assertEqual(confirmed_cuts([(0,audio)], audio, lambda: next(cancelled)), [])

    def test_keep_failed_turns_visible(self):
        with self.assertRaises(ValueError):
            replay({"turns":[]}, lambda _: None)


def load_tests(loader, tests, pattern):
    # The existing offline CI target also exercises the A16–A20 harness.
    if pattern is None:
        tests.addTests(loader.loadTestsFromNames(["test_tail_screen", "test_tail_overlap"]))
    return tests
