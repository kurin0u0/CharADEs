"""Offline #107 instrumentation. Use in a dedicated, single-trial-at-a-time process."""

import base64
import json
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import acoustic
from streaming_asr import MAX_PCM


def is_target(lengths):
    """One original segment, 8–12 seconds inclusive, counted after VAD."""
    return len(lengths) == 1 and 128000 <= lengths[0] <= 192000


def stratum(pcm):
    if not 0 < len(pcm) <= MAX_PCM or len(pcm) % 2:
        raise ValueError("Invalid final PCM")
    count = len(pcm) // 2
    parts = list(acoustic.segments(pcm))
    if b"".join(parts) != pcm or any(not 0 < len(p) <= acoustic.MAX_AUDIO for p in parts):
        raise ValueError("Segment coverage")
    lengths = [len(p) // 2 for p in parts]
    return dict(samples=count, segments=len(parts), target=is_target(lengths), lengths=lengths)


def vad(source, *, paced, feed, expected=None, submit=None):
    """Only source bytes enter Node. Capture each emitted final, never a caption prefix."""
    if not source or len(source) % 2:
        raise ValueError("Invalid input")
    args = ["node", Path(__file__).with_name("tail_vad.cjs"), "paced" if paced else "freeze"]
    audio, stats = None, {}
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        try:
            proc.stdin.write(source)
            proc.stdin.close()
            for line in proc.stdout:
                event = json.loads(line)
                if "chunk" in event:
                    feed(base64.b64decode(event["chunk"], validate=True))
                elif "turn" in event:
                    if audio is not None:
                        raise ValueError("Split VAD")
                    audio = base64.b64decode(event.pop("turn"), validate=True)
                    if not audio or (expected is not None and audio != expected):
                        raise ValueError("Empty or mismatched VAD")
                    stats.update(event)
                    if submit:
                        submit(audio)
                elif "packets" in event:
                    stats.update(event)
                else:
                    raise ValueError("Truncated VAD")
            if proc.wait(timeout=5) or audio is None or stats.get("packets") != (len(source) + 255) // 256:
                raise ValueError("Missing VAD evidence")
        finally:
            if proc.poll() is None:
                proc.kill()
    return audio, stats


@dataclass
class Attempt:
    request: float
    caller: threading.Thread = field(default_factory=threading.current_thread)
    budget: float = 0
    end: float = 0
    status: str = "unknown"
    acquired: float | None = None
    started: float | None = None
    released: float | None = None
    decision: float | None = None
    busy: bool = False
    failure: tuple[str, float] | None = None
    cancelled: float | None = None
    causes: list = field(default_factory=list)
    spans: list = field(default_factory=list)
    worker: threading.Thread | None = None
    returned: threading.Event = field(default_factory=threading.Event)

    def fail(self, reason, at):
        self.causes.append((at, reason))
        self.failure = (reason, at)

    def cancel(self, at):
        if self.cancelled is None:
            self.causes.append((at, "cancelled"))
            self.cancelled = at


class _Slot:
    """Observe the actual acquire/release. A busy read never owns the previous slot."""

    def __init__(self, lock, clock):
        self.lock, self.clock = lock, clock
        self.owner = self.attempt = None

    def acquire(self, *args, **kwargs):
        acquired = self.lock.acquire(*args, **kwargs)
        if self.attempt:
            if acquired:
                self.owner = self.attempt
                self.owner.acquired = self.clock()
            else:
                self.attempt.busy = True
        return acquired

    def release(self):
        owner, self.owner = self.owner, None
        if owner and threading.current_thread() is not owner.caller:
            # Cancellation or expiry can bypass decode entirely. The worker
            # releasing the lock is still alive until after it signals ready.
            owner.worker = threading.current_thread()
        self.lock.release()
        if owner:
            owner.released = self.clock()
            if threading.current_thread() is owner.caller:
                owner.fail("error", owner.released)  # Dispatch failed.
            owner.returned.set()

    def locked(self):
        return self.lock.locked()


class Observed(acoustic.Listener):
    """Delegate to the unmodified Listener, including its non-blocking lock and deadline."""

    def __init__(self, decoder, clock=time.monotonic):
        self.clock = clock

        def measured(piece):
            trial = self.slot.owner
            trial.worker = threading.current_thread()
            start = clock()
            try:
                return decoder(piece)
            except Exception:
                # Even TimeoutError is an early decoder exception, not budget expiry.
                trial.fail("error", clock())
                raise
            finally:
                trial.spans.append((len(piece) // 2, start, clock()))

        super().__init__(measured)
        self.slot = _Slot(self.slot, clock)
        self.trial = None

    def read(self, pcm, first, cancelled, *, long=False):
        trial = self.trial = Attempt(self.clock())

        def stamp():
            now = self.clock()
            if threading.current_thread() is trial.caller and trial.acquired is not None:
                if trial.started is None:
                    trial.started = now
                trial.decision = now
            return now

        excluded = acoustic.excluded
        cancel = cancelled.set

        def signal():
            trial.cancel(self.clock())
            cancel()

        def check(text, **kwargs):
            unsafe = excluded(text, **kwargs)
            if unsafe and threading.current_thread() is trial.worker:
                trial.fail("rejected", self.clock())
            return unsafe

        with patch.object(cancelled, "set", signal):
            self.slot.attempt = trial
            try:
                # Only this isolated process's acoustic lookups. Keep the product checks.
                with (patch.object(acoustic, "time", SimpleNamespace(monotonic=stamp)),
                      patch.object(acoustic, "excluded", check)):
                    result = super().read(pcm, first, cancelled, long=long)
            finally:
                self.slot.attempt = None
                trial.end = self.clock()
            info = stratum(pcm) if trial.started is not None else None
        if cancelled.is_set():
            trial.cancel(self.clock())
        if trial.started is None:
            trial.status = ("busy" if trial.busy else
                            "cancelled" if trial.cancelled is not None else "not_dispatched")
            return None
        trial.budget = min(45, acoustic.WAIT * info["segments"])
        deadline = trial.started + trial.budget
        # Preserve the first terminal event. Cancellation always prevents use,
        # even if the request had already failed or expired. The caller can
        # short-circuit the final clock check after a late cancellation.
        causes = trial.causes.copy()  # Stable order breaks ties on a coarse clock.
        if trial.decision >= deadline or (result is None and trial.end >= deadline):
            causes.insert(0, (deadline, "timeout"))
        if causes:
            trial.status = min(causes, key=lambda cause: cause[0])[1]
        elif result is None:
            trial.status = "rejected"
        elif [n for n, _, _ in trial.spans] != info["lengths"]:
            trial.status = "missing"
        else:
            trial.status = "ok"
        if cancelled.is_set():
            trial.cancel(self.clock())
            if trial.status == "ok":
                trial.status = "cancelled"
            return None
        return result if trial.status == "ok" else None

    def finish(self, limit=45):
        t = self.trial
        limit = min(45, limit)
        before = self.clock()
        observed_release = False
        if t.acquired is not None:
            observed_release = t.returned.wait(limit)
            if observed_release and t.worker:
                t.worker.join(max(0, limit - (self.clock() - before)))
        now = self.clock()
        exited = not t.worker.is_alive() if t.worker else None
        drained = (now <= before + limit and not self.slot.locked() and exited is not False
                   and (t.acquired is None or observed_release))
        occupied_until = now if t.released is None else t.released

        def ms(point):
            return None if point is None else 1000 * (point - t.request)

        return dict(status=t.status, drained=drained, budget_ms=t.budget * 1000,
                    wait_ms=ms(t.end), acquire_ms=ms(t.acquired), start_ms=ms(t.started),
                    released=observed_release, worker_exited=exited,
                    drain_start_ms=ms(before), drain_end_ms=ms(now), cancel_ms=ms(t.cancelled),
                    failure=t.failure[0] if t.failure else None,
                    failure_ms=ms(t.failure[1]) if t.failure else None,
                    check_ms=ms(t.decision), release_ms=ms(t.released), drain_ms=1000 * (now - before),
                    occupancy_ms=None if t.acquired is None else 1000 * (occupied_until - t.acquired),
                    late=t.released is not None and t.released > t.end,
                    spans=[(n, ms(start), ms(end)) for n, start, end in t.spans])
