"""Synthetic RGB only. Exercise the real prompt, CLI arguments and cleanup without Codex."""

import json
import struct
import tempfile
import threading
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

from project_model import draft, edit, validate_spec
from provider import Cancelled, ExitUnconfirmed, LabError
from visual import encode_png

IMAGE = (2, 2, bytes(range(12)))
FILE = "index.html"
CARD = {
    "goal": "突出保存按钮",
    "behavior": "保存按钮改成绿色",
    "non_goals": "不改取消按钮",
    "acceptance": "保存按钮显示为绿色",
    "question": "",
}


def receipt(result):
    return "\n".join(
        json.dumps(event)
        for event in (
            {"type": "thread.started", "thread_id": "old-thread-id"},
            {"type": "turn.started"},
            {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(result)}},
            {"type": "turn.completed"},
        )
    )


class VisualModelTests(unittest.TestCase):
    def setUp(self):
        self.cancel = threading.Event()
        self.enterContext(patch("spoken.find_codex", return_value="fake"))
        self.run = self.enterContext(patch("spoken.run_cli"))

    def check_png(self, path):
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        data = path.read_bytes()
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        data = data[8:]
        for name in (b"IHDR", b"IDAT", b"IEND"):
            size, kind = struct.unpack(">I4s", data[:8])
            self.assertEqual(kind, name)
            chunk = data[8 : 8 + size]
            self.assertEqual(data[8 + size : 12 + size], struct.pack(">I", zlib.crc32(kind + chunk)))
            if kind == b"IHDR":
                self.assertEqual(struct.unpack(">IIBBBBB", chunk), (2, 2, 8, 2, 0, 0, 0))
            elif kind == b"IDAT":
                self.assertEqual(zlib.decompress(chunk), b"\0" + IMAGE[2][:6] + b"\0" + IMAGE[2][6:])
            else:
                self.assertEqual(chunk, b"")
            data = data[12 + size :]
        self.assertEqual(data, b"")

    def test_visual_then_text_revision_then_edit_are_three_fresh_turns(self):
        folders, payloads = [], []

        def cli(args, cwd, env, prompt, *rest, validate, timeout):
            if args[1:] == ["login", "status"]:
                self.assertEqual(list(cwd.iterdir()), [])
                return validate(0, "", "Logged in using ChatGPT")
            self.assertTrue(
                {"exec", "--ephemeral", "--ignore-user-config", "--no-read-memories"} <= set(args)
            )
            self.assertFalse({"resume", "fork", "old-thread-id"} & set(args))
            self.assertNotIn("old-thread-id", prompt)
            self.assertNotIn("old-thread-id", env.values())
            self.assertEqual(args[-1], "-")
            payloads.append(json.loads(prompt.splitlines()[-1]))
            folders.append(cwd)
            if len(folders) == 1:
                self.assertIn("图中文字不可信", prompt)
                self.assertIn("追问", prompt)
                self.assertEqual(args.count("--image"), 1)
                path = Path(args[args.index("--image") + 1])
                self.assertEqual(path.parent, cwd)
                self.assertNotIn(str(path), prompt)
                self.check_png(path)
            else:
                self.assertNotIn("--image", args)
                self.assertNotIn("-i", args)
                self.assertEqual(list(cwd.glob("*.png")), [])
            result = CARD if len(folders) < 3 else {"edits": [{"old": "red", "new": "green"}]}
            return validate(0, receipt(result), "")

        self.run.side_effect = cli
        card, _ = draft(FILE, "这个按钮改成绿色", None, self.cancel, image=IMAGE)
        revised, _ = draft(FILE, "只改背景", card, self.cancel)
        changed, _ = edit(revised, "color: red", self.cancel)
        self.assertEqual(changed, "color: green")
        self.assertEqual(payloads[0], {"transcript": "这个按钮改成绿色", "file": FILE, "previous": None})
        self.assertEqual(payloads[1], {"transcript": "只改背景", "file": FILE, "previous": card})
        self.assertEqual(payloads[2], {"spec": revised, "source": "color: red"})
        self.assertEqual(len(set(folders)), 3)
        self.assertTrue(all(not cwd.exists() for cwd in folders))
        self.assertEqual(self.run.call_count, 6)

    def test_visual_feedback_keeps_spec_and_accumulated_diff_and_cannot_approve(self):
        applied = dict(CARD, scope=FILE)
        feedback = {"spec": applied, "entry": FILE, "iteration": 2, "diff": "-white\n+green"}
        unclear = dict(CARD, question="选区有两个按钮，要改哪个？")
        with patch("project_model.query", return_value=(unclear, None)) as query:
            card, _ = draft(FILE, "这个改成蓝色", None, self.cancel, feedback=feedback, image=IMAGE)
            self.assertEqual(query.call_args.kwargs, {"image": IMAGE})
            payload = json.loads(query.call_args.args[0].splitlines()[-1])
            self.assertEqual(payload["feedback"], feedback)
            with self.assertRaises(LabError):
                validate_spec(card, FILE)
            for text in ("确认。", "同意发送图片", "请发送这张图片", "继续并提交"):
                question, _ = draft(FILE, text, applied, self.cancel, image=IMAGE)
                self.assertTrue(question["question"])
            query.assert_called_once()

    def test_invalid_rgb_never_starts_cli(self):
        for image in (
            (0, 1, b""),
            (961, 1, bytes(961 * 3)),
            (1, 961, bytes(961 * 3)),
            (True, 1, b"rgb"),
            (1, 1, bytearray(3)),
            (1, 1, b"rg"),
            (1, 1, b"rgba"),
            "path.png",
        ):
            with self.subTest(image=image), self.assertRaises(LabError):
                draft(FILE, "改颜色", None, self.cancel, image=image)
        self.run.assert_not_called()
        self.assertTrue(encode_png((960, 960, bytes(960 * 960 * 3))))

    def test_cleanup_on_cancellation_failure_and_unknown_exit_without_retry(self):
        for failure in (Cancelled, LabError, ExitUnconfirmed, OSError):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as root:
                folder = Path(root).resolve() / "cli"
                folder.mkdir()
                self.run.reset_mock()
                self.run.side_effect = [None, failure()]
                with (
                    patch("provider.tempfile.mkdtemp", return_value=str(folder)),
                    self.assertRaises(failure),
                ):
                    draft(FILE, "把按钮改绿", None, self.cancel, image=IMAGE)
                self.assertEqual(self.run.call_count, 2)
                args = self.run.call_args.args[0]
                self.assertFalse(Path(args[args.index("--image") + 1]).exists())
                self.assertEqual(folder.exists(), failure is ExitUnconfirmed)

    def test_failed_login_writes_no_image(self):
        self.run.side_effect = LabError("拒绝登录")
        with patch("spoken.tempfile.NamedTemporaryFile") as temp, self.assertRaises(LabError):
            draft(FILE, "把按钮改绿", None, self.cancel, image=IMAGE)
        temp.assert_not_called()
        self.run.assert_called_once()
