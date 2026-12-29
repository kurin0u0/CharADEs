"""Selected final utterances only. No cloud, CLI, weights or real microphone."""
import json
import threading
import unittest
from unittest.mock import Mock

import test_voice_session as voice
from local_spec import KEYS, DraftTurn, card_result, generate
from test_project_http import ProjectHTTPFixture

HEADER = {"X-Lab-Notes": "1"}
VALUES = ["改色", "按钮改成绿色", "不改文字", "按钮显示绿色", ""]
CONTENT = json.dumps(dict(zip(KEYS, VALUES, strict=True)))


class NoteTurns(unittest.TestCase):
    grant = voice.VoiceSessions.grant
    request = voice.VoiceSessions.request
    turn = voice.VoiceSessions.turn

    def setUp(self):
        voice.VoiceSessions.setUp(self)
        self.room.captions = Mock()

    def test_final_notes_without_dialogue_or_history(self):
        sid = self.grant()
        self.assertEqual(self.turn(sid, **HEADER), [
            {"heard": "你好", "phase": "IDLE", "iteration": 0}, {"done": True, "tokens": None}
        ])
        self.decode.return_value = "整理一下方案。"
        self.assertEqual(self.turn(sid, 2, **HEADER)[-1]["control"], "organize")
        self.assertEqual(self.turn(sid, 3, audio=bytes(256002), **HEADER), [{"control": "unclear"}])
        self.decode.return_value = "整理以下方案"
        self.assertEqual(self.turn(sid, 6, **HEADER)[-1]["control"], "organize")
        self.decode.return_value = "帮我整理一下方案"
        self.assertTrue(self.turn(sid, 7, **HEADER)[-1]["done"])
        self.decode.return_value = "批准执行"
        self.assertEqual(self.turn(sid, 8, **HEADER)[-1]["control"], "ignored")
        self.decode.return_value = "先停下"
        self.assertEqual(self.turn(sid, 9, **HEADER)[-1]["control"], "stop")
        self.model.assert_not_called()
        self.assertFalse(self.room.history)

    def test_mode_and_final_only(self):
        sid = self.grant()
        self.turn(sid, frame=True, status=400, **HEADER)
        self.turn(sid, status=400, **HEADER, **{"X-Lab-Partial": "1"})
        self.turn(sid, status=400, **{"X-Lab-Notes": "0"})
        self.room.captions = None
        self.turn(sid, status=400, **HEADER)
        self.decode.assert_not_called()


class LocalSpec(ProjectHTTPFixture):
    def setUp(self):
        super().setUp()
        self.action("select", file="app.py")
        self.action("local_spec", notes=["需求"], status=409)
        self.lab.realtime = "local"
        self.lab.stream_notes = True
        self.stream = Mock(return_value=[CONTENT])
        self.lab.local_draft = lambda *args: generate(self.stream, *args)

    def finish(self):
        self.lab.worker.join(3)
        self.assertFalse(self.lab.worker.is_alive())
        self.assertIsNone(self.lab.task)
        self.draft.assert_not_called()
        self.edit.assert_not_called()
        return self.lab.state()

    def test_only_selected_words_and_previous_validated_card(self):
        words = ["改成蓝色", "保留文字", "改成绿色"]
        revision = self.lab.revision
        self.action("local_spec", notes=words)
        state = self.finish()
        self.assertEqual(state["phase"], "AWAITING_APPROVAL")
        self.assertIn("approve", state["actions"])
        self.assertEqual(state["spec"]["scope"], "app.py")
        self.assertEqual(state["transcript"], "\n".join(words))
        payload = json.loads(self.stream.call_args.args[1])
        self.assertIn(state["transcript"], payload["messages"][1]["content"])
        self.assertNotIn("app.py", str(payload))
        self.assertNotIn("n = 0", str(payload))
        self.action("local_spec", notes=words, revision=revision, status=409)
        self.action("local_spec", notes=["改成红色"])
        updated = self.finish()
        self.assertEqual(updated["previous"], state["spec"])
        self.assertTrue(updated["spec"]["question"])  # model ignored revision
        self.assertNotIn("approve", updated["actions"])
        self.action("approve", status=409)
        payload = json.loads(self.stream.call_args.args[1])
        self.assertIn("绿色", payload["messages"][1]["content"])

    def test_shape_limits_scope_and_controls(self):
        for notes in (None, 2, "a", [], [1], ["  "], ["a\nb"], ["x"]*13,
                      ["先停下"], ["整理一下方案。"], ["提交"], ["现在什么进度？"],
                      ["改"]*2 + ["改"*1501], ["a"*1201]*2):
            self.action("local_spec", notes=notes, status=409)
        self.request("/action", b"["*15000, status=400)
        self.action("local_spec", notes=["x"], approve=True, status=409)
        self.action("local_spec", notes=["x"], scope="x", status=409)
        self.stream.assert_not_called()
        self.action("local_spec", notes=["改"*1500, "蓝"*900])
        self.assertEqual(self.finish()["phase"], "AWAITING_APPROVAL")
        self.action("reset")
        self.lab.selected = []
        self.action("local_spec", notes=["x"], status=409)

    def test_invalid_model_response_cannot_replace_card_or_scope(self):
        self.action("local_spec", notes=["改色"])
        saved = self.finish()
        for bad in ("{}", CONTENT[:-1], CONTENT[:-1]+', "scope": "x"}',
                    CONTENT[:-1]+', "追问":"x"}', CONTENT.replace('""', 'true')):
            self.stream.return_value = [bad]
            self.action("local_spec", notes=["改字"])
            state = self.finish()
            self.assertEqual(state["spec"], saved["spec"])
            self.assertTrue(state["error"])
            self.assertIn("local_spec", state["actions"])

    def test_stop_interrupts_and_discards_late_result(self):
        started, stopped = threading.Event(), threading.Event()

        def block(turn, payload):
            self.assertIsInstance(turn, DraftTurn)
            turn.interrupt(stopped.set)
            started.set()
            stopped.wait(3)
            return [CONTENT]

        self.stream.side_effect = block
        self.action("local_spec", notes=["改颜色"])
        self.assertTrue(started.wait(2))
        self.action("local_spec", notes=["重复"], status=409)
        self.action("stop")
        self.assertTrue(stopped.is_set())
        state = self.finish()
        self.assertEqual(state["phase"], "IDLE")
        self.assertIsNone(state["spec"])
        self.assertNotIn("approve", state["actions"])
        self.assertIn("local_spec", state["actions"])
        self.assertEqual(card_result(CONTENT, "app.py")["scope"], "app.py")
