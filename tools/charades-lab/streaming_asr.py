"""Online partials and independent, non-overlapping final recognition."""
from array import array
from sys import byteorder

from setup_captions import FILES, ROOT, verify

WINDOW = 640  # 20 ms mono, 16 kHz PCM16LE
MAX_PCM = (180 * 50 + 60 + 8) * WINDOW


def load_captions():
    import numpy as np
    import sherpa_onnx

    verify(ROOT)
    paths = {name.split("-")[0].split(".")[0]: str(ROOT / name) for name in FILES}
    recognizer = sherpa_onnx.OnlineRecognizer.from_transducer(**paths, num_threads=2)

    def create():
        stream = recognizer.create_stream()

        def feed(pcm):
            stream.accept_waveform(16000, np.frombuffer(pcm, dtype="<i2").astype("float32") / 32768)
            while recognizer.is_ready(stream):
                recognizer.decode_stream(stream)
            return recognizer.get_result(stream).strip()

        return feed

    return create


def _split(pcm):
    """Prefer a quiet 60 ms valley inside 16–21 s, retaining at least 3 s."""
    offset = 800 * WINDOW
    samples = array("h", pcm[offset:1052 * WINDOW])
    if byteorder != "little":
        samples.byteswap()
    power = [
        sum(x*x for x in samples[i:i+320])
        for i in range(0, len(samples), 320)
    ]
    index = min(range(1, len(power)-1), key=lambda i: sum(power[i-1:i+2]))
    return offset + index * WINDOW


def finalize(pcm, decode, check):
    parts = []
    while pcm:
        check()
        end = _split(pcm) if len(pcm) > 24 * 32000 else len(pcm)
        segment = pcm[:end]
        pcm = pcm[end:]
        text = decode(segment).strip()
        if not text or not text.isprintable():
            return ""  # Never issue commands or create a note from a surviving fragment.
        parts.append(text)
    return "".join(parts)
