"""Explicit spoken entry point. Neither downloads models nor falls back to cloud ASR."""

import time
from pathlib import Path
from typing import ClassVar

from lab import LabError
from serve import Handler, LocalServer, serve
from setup_speech import verify_models
from spoken import SpokenLab


class SpeechHandler(Handler):
    files: ClassVar = {
        "/": ("spoken.html", "text/html"),
        "/spoken.js": ("spoken.js", "text/javascript"),
        "/recorder.js": ("recorder.js", "text/javascript"),
        "/mic.js": ("mic.js", "text/javascript"),
        "/style.css": ("style.css", "text/css"),
        "/spoken.css": ("spoken.css", "text/css"),
    }
    private_state = True
    permissions = "camera=(), microphone=(self), display-capture=()"

    def do_POST(self):
        if self.path != "/speech":
            return super().do_POST()
        if not self.valid_write("application/octet-stream"):
            return self.reply(403, {"error": "请求来源或音频类型无效。"})
        try:
            (revision,) = self.headers.get_all("X-Lab-Revision", [])
            if not revision.isascii() or not revision.isdecimal() or len(revision) > 16:
                raise ValueError
            audio = self.body(256000)
            if len(audio) % 2:
                raise ValueError
            self.server.touched = time.monotonic()
            state = self.server.lab.recognize(int(revision), audio, self.server.decode)
        except (ValueError, TimeoutError):
            return self.reply(400, {"error": "音频格式、长度或版本无效。"})
        except LabError as exc:
            return self.reply(409, {"error": str(exc)})
        self.reply(200, state)


class SpeechServer(LocalServer):
    def __init__(self, lab, decode):
        super().__init__(lab, SpeechHandler)
        self.decode = decode


def load_decoder():
    import numpy as np
    import sherpa_onnx

    root = Path.home() / "Library/Application Support/CharADEs/sensevoice-20250909"
    verify_models(root)
    model = sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=str(root / "model.int8.onnx"),
        tokens=str(root / "tokens.txt"),
        language="zh",
        use_itn=True,
        num_threads=3,
    )

    def decode(pcm):
        stream = model.create_stream()
        stream.accept_waveform(16000, np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768)
        model.decode_stream(stream)
        return stream.result.text

    return decode


if __name__ == "__main__":
    serve(SpokenLab, lambda lab: SpeechServer(lab, load_decoder()), "本机听写 · 确认后使用 Codex 订阅")
