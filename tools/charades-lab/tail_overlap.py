"""A19 synthetic shadow probe. No Room, product slot, action, delivery or approval path."""

import argparse
import json
import threading
import time
from array import array
from dataclasses import dataclass
from sys import byteorder

import acoustic
from mandarin_probe import VOICES, synthesize
from streaming_asr import MAX_PCM, WINDOW
from tail_measure import vad


@dataclass(frozen=True)
class Binding:
    session: str
    turn: int
    scope: str
    revision: int
    phase: str
    files: tuple
    path: str


class Prefix:
    """Inspect arrived 20 ms windows only. One cut per additional synthetic stream."""

    def __init__(self):
        self.buffer = bytearray()
        self.index = self.frames = self.quiet = self.resumed = 0
        self.cut = self.known = None
        self.started = self.invalid = False

    def push(self, index, pcm):
        if (self.invalid or self.index != index or not pcm or len(pcm) % WINDOW
                or len(self.buffer) + len(pcm) > MAX_PCM):
            self.invalid = True
            raise ValueError("Bad chunk order or length")
        self.buffer.extend(pcm)
        self.index += 1
        if self.cut:
            return None
        for start in range(0, len(pcm), WINDOW):
            wave = array("h", pcm[start:start+WINDOW])
            if byteorder != "little":
                wave.byteswap()
            self.frames += 1
            if sum(n*n for n in wave) < 320 * (.008 * 32768)**2:
                if self.started:
                    if self.resumed:
                        self.quiet = self.resumed = 0
                    self.quiet += 1
                continue
            self.started = True
            if self.quiet < 30:
                self.quiet = 0
                continue
            self.resumed += 1
            if self.resumed == 15:
                middle = self.frames - 15 - self.quiet + self.quiet // 2
                if 0 < middle * WINDOW <= acoustic.MAX_AUDIO:
                    self.cut = middle * WINDOW
                    self.known = len(self.buffer)
                    return self.cut
        return None


def plan(p, final, reference, owner, current, valid):
    """The reference is a separate same-source VAD pass. Consult it only after submit."""
    if (not valid or not isinstance(owner, Binding) or not owner.session or not owner.scope
            or current != owner or p.invalid or not p.cut or not final
            or final != reference or len(final) > MAX_PCM or len(final) % 2 or len(final) < p.known):
        return None
    shared = min(len(final), len(p.buffer))
    if p.buffer[:shared] != final[:shared]:
        return None
    parts = [bytes(p.buffer[:p.cut]), *acoustic.segments(final[p.cut:])]
    if len(parts) < 2 or b"".join(parts) != final:
        return None
    return parts, min(45, 2 * len(list(acoustic.segments(final))))


def observe(source, decode, *, revoked=False, paced=True):
    # Counterfactual estimates only. Capture the reference for post-hoc comparison.
    reference, _ = vad(source, paced=False, feed=lambda _: None)
    owner = Binding("synthetic", 1, "offline", 1, "IDLE", (), "Chat")
    prefix = Prefix()
    times, result = {}, []
    worker = None

    def background(part):
        times["start"] = time.monotonic()
        try:
            result.append(decode(part))
        except Exception:
            times["error"] = time.monotonic()
        finally:
            times["stop"] = time.monotonic()

    def feed(chunk):
        nonlocal worker
        if prefix.push(prefix.index, chunk):
            worker = threading.Thread(target=background, args=(bytes(prefix.buffer[:prefix.cut]),))
            worker.start()
            if revoked:
                times["revoked"] = time.monotonic()

    def submit(_):
        times["submit"] = time.monotonic()

    try:
        final, events = vad(source, paced=paced, feed=feed, submit=submit)
    finally:
        if worker:
            worker.join(45)
            if worker.is_alive():
                raise RuntimeError("Shadow drain unconfirmed")

    baseline = list(acoustic.segments(final))
    output = dict(samples=len(final)//2, original_parts=len(baseline),
                  budget_s=min(45, 2 * len(baseline)), drained=True, discarded=True,
                  final_window_ms=events["submit_ms"] - events["voice_ms"],
                  old_cut_possible=len(final) > acoustic.MAX_AUDIO)
    if not worker:
        return output
    output.update(cut_samples=prefix.cut//2, available_samples=prefix.known//2,
                  prefix_ms=(times["stop"] - times["start"]) * 1000,
                  overlap_ms=max(0, min(times["stop"], times["submit"]) - times["start"]) * 1000,
                  after_submit_ms=max(0, times["stop"] - times["submit"]) * 1000,
                  discard_ms=max(0, times["stop"] - times.get("revoked", times["stop"])) * 1000)
    pieces = plan(prefix, final, reference, owner, owner, not revoked)
    if not pieces or not result or acoustic.excluded(result[0], limit=500):
        return output
    parts, budget = pieces
    output["parts"] = len(parts)
    # A post-hoc diagnostic runs only on synthetic audio. Discard everything on
    # invalidation, unsafe fragments, late completion or unsafe assembly.
    deadline = times["submit"] + budget
    start = time.monotonic()
    for part in parts[1:]:
        if time.monotonic() >= deadline:
            return output
        text = decode(part)
        if acoustic.excluded(text, limit=500):
            return output
        result.append(text)
    output["tail_ms"] = (time.monotonic() - start) * 1000
    output["discarded"] = acoustic.excluded("".join(result)) or time.monotonic() >= deadline
    return output


# Additional samples for a separate observation only. Never used to tune or select.
EXTRA = {
    "E1": ("小河边有棵银杏树", "午后沿着石桥走到对面的花园"),
    "E2": ("傍晚的天空还有几朵白云，南边的山坡上有一条石板路",
           "沿着路走过小溪，左手边有座小亭子，旁边有很多树，回家的时候不要走近水边"),
}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", required=True)
    parser.parse_args()
    decoder = acoustic.load_relistener()
    decoder(bytes(16000))
    for key, texts in EXTRA.items():
        source = bytes(32000).join(synthesize(t, VOICES[0], 190) for t in texts) + bytes(84000)
        for revoked in (False, True):
            print(json.dumps(dict(id=key, revoked=revoked, **observe(source, decoder, revoked=revoked))),
                  flush=True)
