"""Cooperative admission for one local synthetic batch. Never imported by a product route."""

import os
import stat
import struct
import threading
import time
from collections import Counter
from contextlib import contextmanager, nullcontext

FRAME = struct.Struct("!QQ")
GAP = 3_000_000_000


class Halt(Exception):
    """The batch is sealed. This exception is not the source of truth."""


class Monitor:
    """One local writer. Check both clocks because sleep can suspend a monotonic clock."""

    def __init__(self, fd):
        self.fd = fd
        self.last = None
        if not stat.S_ISFIFO(os.fstat(fd).st_mode):
            raise ValueError
        os.set_blocking(fd, False)

    def __call__(self):
        # Drain first, including EOF behind a queued pulse. Never wait for a writer.
        for _ in range(8):
            try:
                data = os.read(self.fd, FRAME.size)
            except BlockingIOError:
                break
            if len(data) != FRAME.size:
                return "monitor_lost"
            pulse = FRAME.unpack(data)
            if pulse == (0, 0):
                return "requested"
            if self.last and not all(0 < a-b < GAP for a, b in zip(pulse, self.last)):
                return "monitor_gap"
            self.last = pulse
        else:
            return "monitor_gap"  # Cannot prove a current, complete stream.
        now = time.monotonic_ns(), time.time_ns()
        if not self.last or not all(0 <= a-b < GAP for a, b in zip(now, self.last)):
            return "monitor_gap"
        return None


def work(batch, name):
    # Existing single-case unit tests have no launcher. The CLI always supplies a batch.
    return batch.work(name) if batch is not None else nullcontext()


class Batch:
    def __init__(self, monitor, emit):
        self.monitor, self.emit = monitor, emit
        self.lock = threading.Lock()
        self.output = threading.Lock()
        self.done = threading.Event()
        self.signalled = False
        self.reason = None
        self.admitted, self.active = Counter(), Counter()
        self.frozen = None
        self.completed = 0
        self.delta = None
        self.model_exit = "not_started"
        self.socket_cleanup = "not_started"
        self.cleanup_unknown = False
        self.watcher = threading.Thread(target=self._watch, daemon=True)

    def signal(self, *_):
        # In particular, don't reacquire a lock from a Python signal handler.
        self.signalled = True

    def record(self, **event):
        with self.output:
            self.emit(event)

    def check(self, name=None, *, fault=None):
        with self.lock:
            if self.reason:
                raise Halt
            try:
                reason = self.monitor()
            except Exception:
                reason = "monitor_lost"
            if self.signalled:
                reason = "signal"
            reason = reason or fault
            if not reason:
                if name:
                    self.admitted[name] += 1
                    self.active[name] += 1
                return
            self.reason = reason
            self.frozen = dict(self.admitted)
            active = dict(+self.active)
            delta = self.delta

        # Only this trial owns the listener. Cancel under its short gate, not
        # the batch lock. The existing reaper runs potentially slow callbacks.
        if delta is not None:
            with delta.gate:
                delta._forget(delta.current)
                delta.delivery.notify_all()
        self.record(stage="stop_requested", reason=reason, active=active)
        self.record(stage="stop_confirmed", admitted=self.frozen)
        raise Halt

    @contextmanager
    def work(self, name):
        self.check(name)
        try:
            yield
        finally:
            with self.lock:
                self.active[name] -= 1

    @contextmanager
    def bind(self, delta):
        with self.lock:
            if self.reason:
                raise Halt
            self.delta = delta
        try:
            yield
        finally:
            with self.lock:
                self.delta = None

    def _watch(self):
        try:
            while not self.done.wait(.05):
                self.check()
        except Halt:
            return
        except Exception:
            self.cleanup_unknown = True
            self.signalled = True

    def finish(self, failed):
        self.done.set()
        self.watcher.join(1)
        try:
            self.check()  # Stop during the last case or model shutdown still wins.
        except Halt:
            pass
        with self.lock:
            active = dict(+self.active)
            admitted = dict(self.admitted)
        watcher = not self.watcher.is_alive()
        clean = (watcher and not self.cleanup_unknown and not active and
                 (self.model_exit, self.socket_cleanup) in (("exited", "removed"), ("not_started", "not_started")))
        if self.reason:
            extra = sum(admitted.values()) - sum(self.frozen.values())
            self.record(stage="drain", active=active, new_admissions=extra)
            clean = clean and extra == 0
        self.record(stage="resources", watcher_joined=watcher, model=self.model_exit, socket=self.socket_cleanup,
                    cleanup="confirmed" if clean else "unknown", admitted=admitted, completed=self.completed)
        if failed or not clean or self.reason == "callback":
            self.record(stage="abnormal")
            return 1
        if self.reason:
            self.record(stage="stopped")
            return 2
        if self.completed != 61 or admitted.get("case") != 61 or self.model_exit != "exited":
            self.record(stage="abnormal")
            return 1
        self.record(stage="ready")  # Only the parent can attest that this process exited.
        return 0
