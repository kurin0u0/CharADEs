"""Exercise the two spoken turns and the independent HTTP receipt, without devices."""
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

from project_server import ProjectServer, main
from provider import LabError
from realtime import SHORT_PCM
from test_project_http import ProjectHTTPFixture

CARD = {"goal": "计数", "behavior": "加一", "acceptance": "显示一", "non_goals": "无", "question": "", "scope": "app.py"}


class SpokenGate(ProjectHTTPFixture):
    def setUp(self):
        super().setUp()
        self.lab.vite = "."
        self.lab.realtime = "local"
        self.lab.hands_free = True
        self.server = self.enterContext(ProjectServer(self.lab, self.decode, Mock(), captions=Mock()))
        self.room = self.server.room
        th = threading.Thread(target=self.server.serve_forever, args=(0.01,))
        th.start()
        self.addCleanup(th.join)
        self.addCleanup(self.server.shutdown)
        self.action("select", file="app.py")
        self.lab.spec = CARD.copy()
        self.lab.phase = "AWAITING_APPROVAL"
        self.launch = self.enterContext(patch.object(self.lab, "_launch"))
        self.seq = 0
        self.sid = self.grant()

    def post(self, op, data, status=200, **headers):
        return json.loads(self.request("/realtime/" + op, json.dumps(data), status=status, **headers)[1])

    def grant(self, status=200, **extra):
        data = {"revision": self.lab.revision, "provider": "local", "audio_only": True, "hands_free": True}
        self.seq = 0
        return self.post("open", data | extra, status).get("session")

    def say(self, words, *, voice=True, notes=True, audio=b"00", status=200, **extra):
        self.seq += 1
        self.decode.return_value = words
        headers = {"Content-Type": "application/octet-stream", "X-Lab-Session": self.sid,
                   "X-Lab-Turn": str(self.seq), "X-Lab-Width": "0", "X-Lab-Height": "0"}
        if notes:
            headers["X-Lab-Notes"] = "1"
        if voice:
            headers["X-Lab-Voice"] = "1"
        _, body = self.request("/realtime/turn", audio, status=status, **(headers | extra))
        return [json.loads(line) for line in body.splitlines()]

    def ask(self):
        event, = self.say("确认编码")
        self.assertEqual(event["control"], "challenge")
        self.assertEqual(event["action"], "approve")
        self.assertRegex(event["code"], r"^[0-9]{4}$")
        self.assertNotIn("heard", event)
        return event["code"]

    def proof(self):
        digits = self.ask().translate(str.maketrans("0123456789", "零一二三四五六七八九"))
        event, = self.say("确认编码，" + digits + "。")
        self.assertEqual(event["control"], "confirmed")
        self.assertEqual(event["action"], "approve")
        self.assertNotIn("heard", event)
        self.assertNotIn(event["proof"], str(self.lab.state()))
        self.assertEqual(self.room.history, [])
        self.launch.assert_not_called()
        return {"session": self.sid, "revision": self.lab.revision, "action": "approve",
                    "turn": self.seq, "proof": event["proof"]}

    def test_exact_speech_only_then_one_consumption(self):
        receipt = self.proof()
        self.action("approve", status=409, proof=receipt["proof"])
        self.post("confirm", receipt | {"text": "确认编码"}, 400)
        self.post("confirm", receipt | {"revision": True}, 400)
        self.post("confirm", receipt, 403, Origin="https://example.invalid")
        self.assertEqual(self.post("confirm", receipt)["revision"], receipt["revision"] + 1)
        self.post("confirm", receipt, 409)
        self.launch.assert_called_once_with("EXECUTING")

    def test_review_words_are_neither_requirements_nor_approvals(self):
        revision = self.lab.revision
        for question in ("需要补充哪些细节？", ""):
            self.lab.spec["question"] = question
            for word in ("核对", "核对了。", "确认", "确认确认", "核对 Spec", "我核对完了", "喝对了", "对了"):
                self.assertEqual(self.say(word, voice=not question), [{"control": "ignored"}])
                self.assertIsNone(self.room.approval)
                self.assertEqual(self.lab.spec, dict(CARD, question=question))
        code = self.ask()
        self.assertEqual(self.say("核对好了"), [{"control": "ignored"}])
        self.assertEqual(self.say("确认编码" + code), [{"control": "ignored"}])
        self.assertEqual(self.lab.revision, revision)
        self.assertEqual(self.say("添加核对订单的功能")[0]["heard"], "添加核对订单的功能")
        self.assertEqual(self.say("对了，再显示字数")[0]["heard"], "对了，再显示字数")
        self.launch.assert_not_called()

    def test_ignored_speech_and_wrong_code_burn_challenge(self):
        for raw in ("确认", "确认编码？", "不要确认编码", "确认运行", "确认提交", "确认编码1234", "请确认编码"):
            self.assertEqual(self.say(raw)[-1]["control"], "ignored")
        self.say("确认编码", status=400, **{"X-Lab-Voice": "0"})
        self.say("确认编码", status=400, **{"X-Lab-Partial": "1"})
        self.assertNotIn("code", self.say("确认编码", audio=b"00" + bytes(SHORT_PCM))[-1])
        self.assertNotIn("code", self.say("确认编码", voice=False)[-1])
        for bad in ("错了", "确认编码{code}吗", "确认运行{code}", "确认编码{code}。别动", "确认编码{code}?"):
            code = self.ask()
            self.assertNotIn("proof", self.say(bad.format(code=code))[-1])
            self.assertNotIn("proof", self.say("确认编码" + code)[-1])
        for action in ("clarify", "local_spec"):
            self.action(action, status=409, notes=["确认编码，六零三四"])
        self.launch.assert_not_called()

    def test_reopened_chat_never_sends_reserved_speech_to_the_model(self):
        old_code = self.ask()
        self.post("close", {"session": self.sid})
        revision = self.lab.revision
        self.sid = self.post("open", {"revision": revision, "provider": "local", "audio_only": True})["session"]
        self.seq = 0
        self.room.model.return_value = ["可以讨论按钮颜色。"]
        for words in ("确认编码", "确认编码" + old_code, "确认运行。", "请确认提交", "不要确认编码", "确认编码？"):
            self.assertEqual(self.say(words, voice=False, notes=False), [{"control": "ignored"}])
        self.room.model.assert_not_called()
        self.assertEqual(self.room.history, [])
        self.assertIsNone(self.room.approval)
        self.assertEqual(self.lab.revision, revision)
        self.assertEqual(self.lab.spec, CARD)
        self.launch.assert_not_called()
        self.assertEqual(self.say("把确认编码按钮改成蓝色", voice=False, notes=False)[1],
                         {"delta": "可以讨论按钮颜色。"})
        self.room.model.assert_called_once()

    def test_numeric_replies_never_become_a_note_or_a_voice_command(self):
        for voice in (False, True):
            code = self.ask()
            self.assertEqual(self.say(code, voice=voice), [{"control": "ignored"}])
            self.assertNotIn("proof", self.say("确认编码" + code)[-1])
        code = self.ask()
        self.assertNotIn("proof", self.say("确认编码" + code, audio=bytes(SHORT_PCM + 2))[-1])
        code = self.ask()
        self.assertEqual(self.say("确任编马" + code), [{"control": "ignored"}])
        code = self.ask()
        self.assertEqual(self.say("改成十二个字符")[0]["heard"], "改成十二个字符")
        self.assertNotIn("proof", self.say("确认编码" + code)[-1])
        self.launch.assert_not_called()

    def test_phase_revision_scope_and_expiry_guard_both_turns(self):
        code = self.ask()
        self.lab.revision += 1
        self.assertNotIn("proof", self.say("确认编码" + code)[-1])
        code = self.ask()
        self.seq += 1
        self.assertNotIn("proof", self.say("确认编码" + code)[-1])
        code = self.ask()
        self.post("cancel", {"session": self.sid, "turn": self.seq})
        self.assertNotIn("proof", self.say("确认编码" + code)[-1])
        with patch("realtime.time.monotonic", return_value=self.room.deadline - 100) as clock:
            code = self.ask()
            clock.return_value += 31
            self.assertNotIn("proof", self.say("确认编码" + code)[-1])
            receipt = self.proof()
            clock.return_value += 6
            self.post("confirm", receipt, 409)
        receipt = self.proof()
        self.lab.spec["question"] = "哪个？"
        self.post("confirm", receipt, 409)
        self.assertNotIn("code", self.say("确认编码")[-1])
        self.lab.spec["question"] = ""
        receipt = self.proof()
        self.lab.voice_scope = "changed"
        self.post("confirm", receipt, 409)
        self.launch.assert_not_called()

    def test_receipt_cannot_cross_turn_session_revision_or_action(self):
        receipt = self.proof()
        self.post("confirm", receipt | {"action": "run"}, 409)
        self.post("confirm", receipt, 409)
        receipt = self.proof()
        self.say("改成二十")
        self.post("confirm", receipt, 409)
        receipt = self.proof()
        self.lab.revision += 1
        self.post("confirm", receipt | {"revision": self.lab.revision}, 409)
        receipt = self.proof()
        self.post("close", {"session": self.sid})
        self.sid = self.grant()
        self.post("confirm", receipt | {"session": self.sid}, 409)
        self.launch.assert_not_called()

    def test_new_caption_invalidates_unconsumed_receipt(self):
        receipt = self.proof()
        self.room.captions.return_value.return_value = "确认编码"
        self.assertEqual(self.room.caption(self.sid, self.seq + 1, 1, b"00"), "确认编码")
        self.post("confirm", receipt, 409)
        self.launch.assert_not_called()

    def test_discussed_label_and_api_correction_are_still_requirements(self):
        for words in ("把确认提交按钮改成绿色", "超限时后端返回400"):
            code = self.ask()
            self.assertEqual(self.say(words)[0]["heard"], words)
            self.assertNotIn("proof", self.say("确认编码" + code)[-1])
        self.launch.assert_not_called()

    def test_concurrent_consumption_reaches_lab_only_once(self):
        receipt = self.proof()
        barrier = threading.Barrier(2)

        def confirm():
            barrier.wait(timeout=2)
            try:
                self.room.confirm(**receipt)
                return True
            except LabError:
                return False

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [pool.submit(confirm) for _ in range(2)]
            self.assertCountEqual([result.result(timeout=4) for result in results], [True, False])
        self.launch.assert_called_once_with("EXECUTING")

    def test_revision_changed_during_asr(self):
        started, release = threading.Event(), threading.Event()

        def decode(_):
            started.set()
            release.wait(3)
            return "确认编码"

        self.decode.side_effect = decode
        with ThreadPoolExecutor() as pool:
            future = pool.submit(self.say, "确认编码")
            self.assertTrue(started.wait(2))
            with self.lab.lock:
                self.lab.revision += 1
            release.set()
            self.assertNotIn("code", future.result()[-1])
        self.launch.assert_not_called()

    def test_requires_separate_consent_and_explicit_local_mode(self):
        self.post("close", {"session": self.sid})
        for value in (False, 1, [], None):
            self.grant(400, hands_free=value)
        self.grant(400, audio_only=False)
        self.sid = self.post("open", {"revision": self.lab.revision, "audio_only": True, "provider": "local"})["session"]
        self.say("确认编码", status=409)
        self.post("close", {"session": self.sid})
        self.lab.hands_free = False
        self.grant(409)
        with patch("sys.stderr"), patch("project_server._provider") as provider:
            for args in ([], ["--realtime", "local", "--vite", "."], ["--realtime", "openai", "--stream-notes"]):
                with self.assertRaises(SystemExit):
                    main(["--hands-free", *args])
            provider.assert_not_called()
