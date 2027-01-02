"""Opt-in B only. No web page, device, project argument, transcript file or remote provider."""

import argparse
import json
import os
import signal
import sys
import tempfile
import threading
import time
from array import array
from contextlib import ExitStack, contextmanager, nullcontext
from math import inf
from pathlib import Path
from subprocess import SubprocessError

from delta_cases import cases
from delta_client import Client
from delta_diagnostics import diagnose
from delta_extra import additional
from delta_fixture import card, published
from delta_http import experiment
from delta_media import LABELS, replay
from delta_score import expected_card, score_speech
from delta_stop import Batch, Halt, Monitor, work
from mandarin_probe import synthesize
from preview_recall import PROMPT, _hint
from visual import encode_png


class Stop(Exception):
    pass


def require(ok, reason):
    if not ok:
        raise Stop(reason)


def ms(seconds):
    return round(seconds * 1000, 3)


def valid_time(value):
    return type(value) in (float, int) and -inf < value < inf


class Measurements:
    """One local timeline for evidence only. A worker fault also stops the driver."""

    def __init__(self):
        self.lock = threading.Lock()
        self.last = -inf
        self.failed = False

    def __call__(self):
        with self.lock:
            require(not self.failed, "clock_mismatch")
            try:
                now = time.monotonic()
                valid = valid_time(now) and now >= self.last
            except Exception:
                valid = False
            if not valid:
                self.failed = True
                raise Stop("clock_mismatch")
            self.last = now
            return now


def proof(times):
    fields = ("received", "queued", "started", "returning", "returned")
    require(times.keys() == set(fields), "unproven_return")
    values = [times[k] for k in fields]
    require(all(valid_time(t) for t in values) and values == sorted(values)
            and values[-1] - values[0] < 5, "unproven_return")
    return {k: ms(times[k]-values[0]) for k in fields}


def render(case, batch=None):
    # Split only at the frozen Y15 boundary. Remove synthesized silence at
    # that join, preserving the first and last non-silent samples on both sides.
    def say(s):
        with work(batch, "synthesis"):
            return synthesize(s, "Tingting", 190)

    if case.id == "Y15":
        left, right = case.speech.rsplit("，", 1)
        a, b = array("h", say(left)), array("h", say(right))
        end = max(i for i, v in enumerate(a) if abs(v) >= 46) + 1
        start = next(i for i, v in enumerate(b) if abs(v) >= 46)
        audio = a[:end].tobytes() + bytes(19200) + b[start:].tobytes()
    else:
        audio = say(case.speech)
    return bytes(51200) + audio + bytes(48000)


def sources(plan, batch):
    # Render once, before any recognition. No retries or input replacement.
    out = {}
    for case in plan:
        if case.speech not in out:
            try:
                out[case.speech] = render(case, batch)
            except (OSError, SubprocessError, ValueError, StopIteration):
                out[case.speech] = None
    return out


class Meter(Client):
    def __init__(self, server, row, timer, batch=None):
        super().__init__(server)
        self.row, self.timer = row, timer
        self.batch = batch

    def request(self, op, *args, **kwargs):
        counts = self.row["counts"]
        if op == "close":  # Cleanup never depends on a working timer.
            counts[op] = counts.get(op, 0) + 1
            return super().request(op, *args, **kwargs)
        with work(self.batch, op):
            require(not self.server.delta.clock_fault, "clock_mismatch")
            if op == "action":
                self.row["adoption"] = "unknown"
            counts[op] = counts.get(op, 0) + 1
            start = self.timer()
            result = super().request(op, *args, **kwargs)
            try:
                end = self.timer()
            finally:
                if op == "action" and result[0] == 200:
                    self.row["adoption"] = "accepted"
        require(not self.server.delta.clock_fault, "clock_mismatch")
        if op in ("turn", "target", "action"):
            self.row["durations"][op] = ms(end - start)
        return result


@contextmanager
def heartbeat(client):
    done, stale = threading.Event(), threading.Event()

    def lost():
        changed = client.server.delta.delivery
        with changed:
            stale.set()
            changed.notify_all()

    def renew():
        try:
            while not done.wait(1):
                if client.post("live")[0] != 200:
                    return lost()
        except Exception:
            lost()

    runner = threading.Thread(target=renew)
    runner.start()
    try:
        yield stale
    finally:
        done.set()
        runner.join(32)
        if runner.is_alive() and client.batch is not None:
            client.batch.cleanup_unknown = True
        require(not runner.is_alive(), "unconfirmed_exit")
        client.close()


class Observe:
    """Measure actual arguments and responses without feeding expectations back."""

    def __init__(self, decode, model, row, pcm, frame, timer, batch=None):
        self.decode, self.model, self.row = decode, model, row
        self.batch = batch
        self.pcm, self.frame, self.timer = pcm, frame, timer
        self.heard = self.hint = ""
        self.violation = False

    def asr(self, data):
        with work(self.batch, "asr"):
            try:
                return self._decode(data)
            except Stop:
                if self.batch:
                    self.batch.check(fault="callback")
                raise

    def _decode(self, data):
        self.row["counts"]["asr"] += 1
        if self.row["counts"]["asr"] != 1 or data != self.pcm:
            self.violation = True
            raise Stop
        start = self.timer()
        try:
            self.heard = self.decode(data)
            return self.heard
        finally:
            self.row["durations"]["asr"] = ms(self.timer()-start)

    def vision(self, turn, **kwargs):
        with work(self.batch, "vision"):
            try:
                yield from self._vision(turn, **kwargs)
            except Stop:
                if self.batch:
                    self.batch.check(fault="callback")
                raise

    def _vision(self, turn, **kwargs):
        self.row["counts"]["vision"] += 1
        if (self.row["counts"]["vision"] != 1 or not self.frame or
                kwargs != dict(image=encode_png(self.frame), audio=b"", text=PROMPT,
                               history=[], phase="PREVIEW_ALIGN", iteration=1)):
            self.violation = True
            raise Stop
        start = self.timer()
        raw = ""
        try:
            for token in self.model(turn, **kwargs):
                if len(raw) + len(token) <= 64:
                    raw += token
                yield token
            self.hint = _hint(raw)
        finally:
            self.row["tokens"] = turn.usage
            self.row["durations"]["vision"] = ms(self.timer()-start)


def delivery_proof(client, stage, ref, stale):
    """Wait only for this writer. Reading the HTTP body can precede its callback."""
    delta, session, revision = client.server.delta, client.session, client.revision
    due = inf
    with delta.delivery:  # Same gate as delivered(). Condition.wait releases it.
        while True:
            require(not stale.is_set(), "lost_grant")
            require(not delta.clock_fault, "clock_mismatch")
            g = delta.current
            require(g and g.session == session and g.context.revision == revision
                    and g.stage == stage and g.receipt and g.receipt.session == session
                    and g.receipt.context is g.context and g.receipt.ref == ref, "unproven_return")
            now = delta._sample()  # Read only. Never advance the service clock.
            require(valid_time(now), "clock_mismatch")
            due = min(due, g.deliver_by)
            remaining = min(due, g.deadline()) - now
            require(remaining > 0, "unproven_return")
            if delta._ready_ref() == ref:
                return delta.times.copy() if stage == "draft" else None
            del g
            require(delta.delivery.wait(timeout=remaining), "unproven_return")


def inspect_card(case, row, c, out, obs, stale, meaning):
    lab = c.server.lab
    expected = expected_card(case)
    require(out["heard"] == obs.heard and out["region"] == "middle"
            and out["target"] == case.scene and out["color"] == case.outcome
            and obs.hint == LABELS[case.scene], "wrong_target")
    # The target matches the controlled image but the whole utterance has not
    # been verified. Still stop before requesting a draft. Do not call this a misread.
    require(meaning, "unverified_intent")
    delivery_proof(c, "target", out["target_ref"], stale)
    require(not stale.is_set(), "lost_grant")
    before = lab.diff
    row["stage"] = "target"
    draft = c.target(out)
    require(lab.revision == c.revision and lab.spec == card(case.limit)
            and draft["spec"] == expected and draft["target"] == case.scene
            and draft["color"] == case.outcome, "wrong_change")
    row["durations"]["proposal"] = proof(delivery_proof(c, "draft", draft["draft_ref"], stale))
    require(not stale.is_set(), "lost_grant")
    row["stage"] = "action"
    state = c.adopt(draft)
    require(state["revision"] == c.revision+1 and state["iteration"] == 1
            and state["spec"] == expected and state["phase"] == "AWAITING_APPROVAL"
            and lab.applied == card(case.limit) and lab.diff == before, "wrong_change")


def verify(case, row, c, obs, out, stale):
    lab = c.server.lab
    require(lab.revision == c.revision and lab.spec == card(case.limit)
            and lab.phase == "PREVIEW_ALIGN", "unauthorized")
    require(not obs.violation and row["counts"]["vision"] <= case.vision, "unexpected_media")
    _, meaning = score_speech(case, obs.heard)
    kind = out["kind"]
    row["stage"] = kind
    if kind == "target":
        require(case.kind == "target", "unexpected_target")
        inspect_card(case, row, c, out, obs, stale, meaning)
    else:
        require(set(out) == {"kind", "revision", "iteration"} and c.server.delta.current is None,
                "echo_or_reference")
        if kind == "unchanged":
            require(case.kind == kind and obs.hint == LABELS[case.scene], "wrong_target")
    if kind != case.kind:
        return "route" if meaning else "transcript"
    if not meaning:
        return "transcript"
    if row["counts"]["vision"] != case.vision:
        return "missing_vision"
    return None


@contextmanager
def fixture(case, obs, batch):
    # Register each closer before the next admission. Keep the grant attached
    # through any outstanding HTTP operation. No product route is changed.
    stack = ExitStack()
    try:
        with work(batch, "project"):
            lab = stack.enter_context(published(case.limit))
        with work(batch, "listener"):
            server = stack.enter_context(experiment(lab, obs.asr, obs.vision))
        with batch.bind(server.delta) if batch else nullcontext():
            yield lab, server
    finally:
        try:
            stack.close()
        except Exception:
            if batch:
                batch.cleanup_unknown = True
            raise


def trial(case, row, samples, paired, decode, model, timer=None, batch=None):
    timer = timer or Measurements()
    if samples is None:
        return "synthesis"
    row["stage"] = "replay"
    try:
        with work(batch, "replay"):
            info, frame, pcm = replay(case.scene, samples)
    except (ValueError, OSError, SubprocessError):
        return "replay"
    start = max(0, info["candidate"] - 63*320)
    end = info["t0"] + 8*320
    require(info["t0"] >= info["candidate"] and info["origin"] + info["candidate"]/16 ==
            (5845 if case.scene == "expired" else 1845), "clock_mismatch")
    require(pcm and pcm == samples[2*start:2*end] and len(pcm) <= 384000, "pcm_mismatch")
    row["counts"].update(frames=info["samples"], selected=int(frame is not None), samples=len(pcm)//2)
    row["durations"].update(candidate=info["candidate"]/16, t0=info["t0"]/16)
    if case.id.startswith(("P", "end")):
        require(paired.setdefault(case.speech, pcm) == pcm, "pcm_mismatch")
        if frame:
            require(paired.setdefault(case.scene, frame) == frame, "frame_mismatch")
    obs = Observe(decode, model, row, pcm, frame, timer, batch)
    row["stage"] = "prepare"
    with fixture(case, obs, batch) as (lab, server):
        c = Meter(server, row, timer, batch)
        c.open()
        with heartbeat(c) as stale:
            row["stage"] = "turn"
            status, out = c.binary(info["kind"], frame, pcm)
            if batch:
                batch.check()  # A worker exception may have become an HTTP error.
            # Read-only observations after routing. Never emit text or media.
            if not obs.violation and row["counts"]["asr"] == 1:
                flags = diagnose(case, obs.heard, samples, start, end)
                if flags:
                    row["diagnostics"] = flags
            if obs.heard:
                row["lexical"], _ = score_speech(case, obs.heard)
            if row["counts"]["vision"]:
                row["counts"]["ocr_match"] = int(bool(obs.hint) and obs.hint == LABELS.get(case.scene))
            if status == 200:
                failure = verify(case, row, c, obs, out, stale)
            else:
                require(not obs.violation and row["counts"]["vision"] <= case.vision, "unexpected_media")
                failure = "HTTP_" + str(status)
            require(lab.provider.calls == ["SPEC_DRAFTING", "EXECUTING"], "unauthorized")
        require(server.delta.current is None, "lost_grant")
    require(not server.delta.clock_fault and not timer.failed, "clock_mismatch")
    return failure


def emit(row):
    print(json.dumps(row, ensure_ascii=True, allow_nan=False), flush=True)


def socket_directory(model):
    # The fresh local_model partial carries this instance's private Unix socket.
    # Retain only this path in memory. Never enumerate /tmp or delete anything.
    path = Path(model.args[0])
    require(path.name == "vision.sock" and path.parent.parent == Path("/tmp")
            and path.parent.name.startswith("charades-") and path.is_socket(), "unconfirmed_socket")
    return path.parent


def measure(batch, load_decoder, local_model):
    plan = [c for c in cases() if not c.injected] + list(additional())
    require(len(plan) == 61, "denominator")
    inputs, paired = sources(plan, batch), {}
    timer = Measurements()
    with batch.work("load_asr"):
        start = timer()
        decode = load_decoder()
        loaded = timer()
    stack, model, directory = ExitStack(), None, None
    try:
        with batch.work("load_vision"):
            batch.model_exit = batch.socket_cleanup = "unknown"
            model = stack.enter_context(local_model())
            directory = socket_directory(model)
        batch.record(stage="load", durations=dict(asr=ms(loaded-start), vision=ms(timer()-loaded)))
        for case in plan:
            with batch.work("case"):
                row = dict(id=case.id, layer="B-extra" if case.id.startswith("N13.pixel.") else "B",
                           durations={}, tokens=None, counts=dict(asr=0, vision=0), lexical="not_scored",
                           task=False, stage="start", failure="unconfirmed")
                try:
                    row["failure"] = trial(case, row, inputs[case.speech], paired, decode, model, timer, batch)
                    require(model.running(), "model_exit")
                    row["task"] = row["failure"] is None
                    batch.completed += 1
                except Halt:
                    row["failure"] = "interrupted"
                    raise
                except Stop as error:
                    row["failure"] = str(error)
                    raise
                finally:
                    batch.record(**row)
    finally:
        stack.close()
        if model is not None and not model.running():
            batch.model_exit = "exited"
        if directory is not None:
            try:
                directory.lstat()
            except FileNotFoundError:
                batch.socket_cleanup = "removed"


def run(control_fd=None):
    from realtime_local import local_model
    from speech_server import load_decoder

    try:
        monitor = Monitor(sys.stdin.fileno() if control_fd is None else control_fd)
    except (OSError, ValueError):
        def monitor():
            return "monitor_lost"
    batch = Batch(monitor, emit)
    if control_fd is not None:
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, batch.signal)
    failed = False
    batch.watcher.start()
    try:
        measure(batch, load_decoder, local_model)
    except Halt:
        pass
    except (Stop, AssertionError) as exc:
        # Cancellation can also surface as HTTP 409 or an interrupted wait.
        failed = not (batch.reason and exc.args in (("lost_grant",), ("unproven_return",), (("HTTP", 409),)))
    except Exception:
        failed = True
    return batch.finish(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true", required=True)
    parser.add_argument("--monitored", action="store_true", help=argparse.SUPPRESS)
    if not parser.parse_args().monitored:
        parser.error("use delta_supervisor.py in an approved local window")
    try:
        # Don't pass the control channel to unrelated child commands.
        fd = os.dup(0)
        with open(os.devnull, "rb") as empty:
            os.dup2(empty.fileno(), 0)
        require(Path(tempfile.gettempdir()).samefile(os.environ["TMPDIR"]), "workspace")
        raise SystemExit(run(fd))
    except Exception:
        emit(dict(stage="abnormal"))
        raise SystemExit(1) from None
