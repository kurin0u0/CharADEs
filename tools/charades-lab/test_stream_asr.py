"""Loopback streaming ASR with synthetic PCM and event-controlled recognition."""

import http.client
import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from unittest.mock import Mock, call, patch

import test_voice_session as voice

LIMIT = 5_803_520


class MandarinProbe(unittest.TestCase):
    def test_raw_cer_keeps_digit_forms_but_values_compare_in_order(self):
        from mandarin_probe import distance, norm, numbers

        self.assertEqual(norm(" ＡPI，限制 １２。"), "api限制12")
        self.assertEqual(distance(norm("十二个字"), norm("12 个字")), 2)
        self.assertEqual(numbers("十个还是１２个"), [10, 12])
        self.assertEqual(numbers("二十，不对，二十一"), [20, 21])
        self.assertNotEqual(numbers("万十二个"), [12])

    def test_missing_and_negation_stay_in_denominators(self):
        from mandarin_probe import score

        row = {"ref": "先别改成十二", "final": "改成12", "ms": 3}
        result = score([row, dict(row, final="", ms=None)], "final")
        self.assertEqual((result["errors"], result["chars"]), (10, 12))
        self.assertEqual((result["numeric_ok"], result["numeric"]), (1, 2))
        self.assertEqual((result["neg_lost"], result["negated"]), (2, 2))
        self.assertEqual((result["missing"], result["timed"]), (1, 1))
        timed = [dict(row, ms=i) for i in range(20, 0, -1)]
        self.assertEqual(score(timed, "final")["p95_ms"], 19)

    def test_synthesis_timeout_keeps_each_planned_pair(self):
        from mandarin_probe import report, samples

        with patch("mandarin_probe.synthesize", side_effect=TimeoutError):
            rows = list(samples(None, None))
        self.assertEqual([r["id"] for r in rows[:48]], [i for i in range(1, 7) for _ in range(8)])
        result = report(rows)
        self.assertEqual(result["turn_fail"], 192)
        self.assertEqual(result["capture_timeout"], 192)
        for stream in ("caption", "final", "padded"):
            self.assertEqual(result["all"][stream]["missing"], 192)
            self.assertIsNone(result["all"][stream]["p95_ms"])

    def test_paired_pcm_and_first_decoder_failure(self):
        from mandarin_probe import samples

        decode = Mock(side_effect=[RuntimeError(), "十"])
        feed = Mock(return_value="字幕")
        with patch("mandarin_probe.capture", return_value=[{"turns": ["YWI="], "chunks": ["YWI="]}]):
            row = next(samples(decode, lambda: feed))
        feed.assert_called_once_with(b"ab")
        self.assertEqual(decode.call_args_list, [call(b"ab"), call(bytes(5120) + b"ab")])
        self.assertEqual((row["caption"], row["final"], row["padded"]), ("字幕", "", "十"))
        self.assertIsNone(row["ms"])


class StreamASR(unittest.TestCase):
    request = voice.VoiceSessions.request
    grant = voice.VoiceSessions.grant
    turn = voice.VoiceSessions.turn
    preview = voice.VoiceSessions.preview

    def setUp(self):
        voice.VoiceSessions.setUp(self)
        self.lab.stream_notes = True
        self.feed = Mock(return_value="先停下")
        self.room.captions = Mock(return_value=self.feed)

    def caption(self, sid, n=1, k=1, pcm=b"00", status=200, **headers):
        # No revision. A background task may advance between two packets.
        fields = {
            "Origin": self.server.origin, "X-Lab-Token": self.server.token,
            "Content-Type": "application/octet-stream", "X-Lab-Session": sid,
            "X-Lab-Turn": str(n), "X-Lab-Chunk": str(k),
        }
        with closing(http.client.HTTPConnection(self.server.host, timeout=5)) as conn:
            conn.request("POST", "/realtime/caption", pcm, fields | headers)
            response = conn.getresponse()
            data = json.loads(response.read())
            self.assertEqual(response.status, status)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertEqual(set(data), {"caption" if status == 200 else "error"})
            return data.get("caption")

    def test_caption_format_identity_and_sequence(self):
        sid = self.grant()
        for fields in ({"Origin": "https://example.invalid"}, {"X-Lab-Token": "bad"}):
            self.caption(sid, status=403, **fields)
        for fields in ({"x-lab-session": sid}, {"x-lab-turn": "1"}, {"x-lab-chunk": "1"},
                       {"Content-Encoding": "gzip"}, {"Transfer-Encoding": "chunked"},
                       {"X-Lab-Turn": "0"}, {"X-Lab-Chunk": "-1"}, {"Content-Length": "64002"}):
            self.caption(sid, status=400, **fields)
        for pcm in (b"", b"x"):
            self.caption(sid, pcm=pcm, status=400)
        self.caption("0" * 48, status=409)
        self.caption(sid, k=2, status=409)
        self.feed.assert_not_called()
        self.caption(sid, 2)
        self.caption(sid, 2, status=409)
        self.caption(sid, 2, 4, status=409)
        self.assertEqual(self.feed.call_count, 1)

    def test_incremental_captions_never_act_or_consume_the_final_turn(self):
        self.preview()
        sid = self.grant(visual=True)
        self.feed.side_effect = ["先停下", "先停下是例子"]
        self.assertEqual(self.caption(sid), "先停下")
        self.lab.revision += 1
        self.assertEqual(self.caption(sid, k=2, pcm=b"11"), "先停下是例子")
        self.room.captions.assert_called_once_with()
        self.assertEqual(self.feed.call_args_list, [call(b"00"), call(b"11")])
        self.decode.assert_not_called()
        self.model.assert_not_called()
        self.assertFalse(self.room.history)
        self.assertTrue(self.turn(sid, frame=True)[-1]["done"])
        self.caption(sid, k=3, status=409)
        self.turn(sid, status=409)

    def test_stream_budget_and_failure_still_allow_final_recognition(self):
        sid = self.grant()
        for i, offset in enumerate(range(0, LIMIT, 64000), 1):
            self.caption(sid, k=i, pcm=bytes(min(LIMIT-offset, 64000)))
        self.caption(sid, k=i+1, status=409)
        self.assertTrue(self.turn(sid)[-1]["done"])
        self.feed.side_effect = RuntimeError("private")
        self.caption(sid, 2, status=409)
        self.assertTrue(self.turn(sid, 2)[-1]["done"])

    def test_late_caption_cannot_survive_cancel_final_close_or_scope_change(self):
        for op in ("cancel", "final", "close", "scope", "expired"):
            sid = self.grant()
            started, resume = threading.Event(), threading.Event()
            self.feed.side_effect = lambda _, a=started, b=resume: (a.set(), b.wait(3), "late")[-1]
            with self.subTest(op=op), ThreadPoolExecutor(1) as pool:
                pending = pool.submit(self.caption, sid, status=409)
                try:
                    self.assertTrue(started.wait(2))
                    if op == "cancel":
                        self.request("/realtime/cancel", json.dumps({"session": sid, "turn": 1}))
                    elif op == "final":
                        self.assertTrue(self.turn(sid)[-1]["done"])
                    elif op == "close":
                        self.room.close(sid)
                        sid = self.grant()
                    elif op == "scope":
                        self.lab.voice_scope = "b" * 24
                    else:
                        self.room.deadline = 0
                finally:
                    resume.set()
                pending.result(timeout=2)
                self.room.close(sid)

    def test_full_pcm_is_partitioned_once_and_control_is_only_for_short_final(self):
        sid = self.grant()
        self.turn(sid, audio=b"", status=400, **{"Content-Length": str(LIMIT+2)})
        pcm = b"".join(i.to_bytes(2, "little")*320 for i in range(LIMIT//640))
        self.decode.side_effect = lambda buf: "开头" if buf.startswith(pcm[:2]) else "先停下"
        reply = self.turn(sid, audio=pcm)
        pieces = [item.args[0] for item in self.decode.call_args_list]
        self.assertGreater(len(pieces), 1)
        self.assertTrue(b"".join(pieces) == pcm)
        self.assertIn("先停下", reply[0]["heard"])
        self.assertTrue(reply[-1]["done"])
        self.model.assert_called_once()
        self.decode.side_effect = None
        self.decode.return_value = "先停下"
        self.assertEqual(self.turn(sid, 2, audio=bytes(256002)), [{"control": "unclear"}])
        self.assertEqual(self.turn(sid, 3)[-1]["control"], "stop")

    def test_disabled_and_cloud_do_not_consume_captions(self):
        sid = self.grant()
        factory = self.room.captions
        self.room.captions = None
        self.caption(sid, status=409)
        self.room.captions = factory
        self.lab.realtime = "openai"
        self.caption(sid, status=409)
        self.feed.assert_not_called()

    def test_lost_middle_segment_cannot_be_a_valid_short_command(self):
        self.decode.side_effect = ["先停", "", "下"]
        result = self.turn(self.grant(), audio=bytes(60*32000))
        self.assertEqual(result, [{"control": "unclear"}])
        self.model.assert_not_called()

    def test_captions_install_refuses_unverified_existing_directory(self):
        import tempfile
        from pathlib import Path

        from setup_captions import install

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / "tokens.txt"
            marker.write_text("not a model")
            with self.assertRaises(ValueError):
                install(root)
            self.assertEqual(marker.read_text(), "not a model")
            from setup_captions import FILES
            link = root / next(iter(FILES))
            link.symlink_to(marker)
            with self.assertRaisesRegex(ValueError, "普通文件"):
                install(root)
            with self.assertRaisesRegex(ValueError, "目录"):
                alias = root / "alias"
                alias.symlink_to(root)
                install(alias)
