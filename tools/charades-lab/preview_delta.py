"""One isolated, expiring preview suggestion. No routes in the ordinary ProjectServer."""

import secrets
import threading
import time
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, replace
from math import inf, isfinite

import delta_project
import preview_recall
from delta_intent import parse_request
from realtime import Turn


class Expired(Exception):
    pass


class Unavailable(Exception):
    pass


@dataclass(repr=False)
class ClockInterval:
    """The next trusted read closes this interval for all observers. No request registry."""
    end: float = inf


@dataclass(frozen=True, repr=False)
class Arrival:
    """Slow unverified senders never retain a Grant or project."""
    received: float | None
    interval: ClockInterval
    deadline: float = inf
    slot: object | None = None
    session: str | None = None
    revision: int | None = None
    stage: str | None = None
    loaded: bool = False
    ref: str | None = None
    checked: float | None = None


ACTIVE = {"open", "uploading", "recognizing", "target", "proposing", "draft", "adopting"}


@dataclass(frozen=True, repr=False)
class Receipt:
    """Bind a one-time reference to the exact original choice and displayed strings."""
    session: str
    context: delta_project.Context
    ref: str
    target: str
    color: str
    fields: tuple = ()


@dataclass(repr=False)
class Grant:
    context: delta_project.Context
    session: str
    mount: str
    started: float
    stage: str = "prepared"
    loaded: bool = False
    live_until: float = inf
    until: float = inf
    deliver_by: float = inf
    receipt: Receipt | None = None
    draft: dict | None = None
    turn: Turn | None = None

    def identity(self):
        return dict(revision=self.context.revision, iteration=self.context.iteration)

    def deadline(self):
        return min(self.started + 300, self.until, self.live_until, self.deliver_by)


class Session:
    """Lock order: project, then gate. No Git/model/wait inside gate."""

    def __init__(self, lab, decode, model, clock=time.monotonic):
        self.lab, self.decode, self.model = lab, decode, model
        self.clock = clock
        self.gate = threading.Lock()
        self.delivery = threading.Condition(self.gate)  # Only the local measurement driver waits.
        self.current = self.worker = None
        self.slot = object()  # New identity after every prepare attempt, even a failed one.
        self.retired = []
        self.last = -inf
        self.interval = ClockInterval()
        self.clock_fault = False  # Sticky observation for the offline probe.
        self.observe = lambda stage: None  # Controlled fault barrier, outside gate.
        self.times = {}

    def _forget(self, g):
        if g is not None and g is self.current:
            self.current = None
            g.receipt = g.draft = None
            self.delivery.notify_all()
            if g.turn:
                g.turn.cancelled.set()
                self.retired.append(g.turn)

    def invalidate(self, session=None):
        with self.gate:
            g = self.current
            if not g or (session is not None and session != g.session):
                return
            self._forget(g)
            retired, self.retired = self.retired, []
        for turn in retired:
            turn.cancel()

    def _sample(self):
        # Always under gate. A passive observation has no authority to advance
        # the clock, expire a grant or poison the probe.
        try:
            now = self.clock()
            if type(now) in (int, float) and isfinite(now) and now >= self.last:
                return now
        except Exception:
            pass
        return None

    def _clock_error(self):
        self.clock_fault = True
        self._forget(self.current)
        raise Expired

    def _now(self):
        now = self._sample()
        if now is None:
            self._clock_error()
        self.interval.end = now
        self.interval = ClockInterval()
        self.last = now
        return now

    def _fresh(self):
        g = self.current
        now = self._now()
        if g and now >= g.deadline():
            self._forget(g)
        return now

    def expire(self):
        # Any request can discover expiry. Drain callbacks outside the gate even if
        # that request has already unbound the grant, or the clock stepped back.
        with self.gate:
            try:
                self._fresh()
            except Expired:
                pass
            retired, self.retired = self.retired, []
        for turn in retired:
            turn.cancel()

    def _check(self, g, stage=None):
        if not g or g is not self.current:
            raise Expired
        now = self._fresh()
        if g is not self.current or (stage and g.stage != stage):
            raise Expired
        return now

    def _find(self, session, revision):
        g = self.current
        if not g or g.session != session or g.context.revision != revision:
            raise Expired
        self._check(g)
        return g

    def _bound(self, g):
        # Called inside both locks. Full Git checks run separately.
        self._check(g)
        try:
            delta_project.check_binding(self.lab, g.context)
        except delta_project.DeltaConflict:
            self._forget(g)
            raise Expired from None

    def state(self):
        with self.lab.lock:
            state = self.lab.state()
            state["preview_delta"] = True
            with self.gate:
                g = self.current
                if not g:
                    return state
                try:
                    self._bound(g)
                except Expired:
                    # Project state remains readable after losing a grant.
                    return state
                if g.stage == "draft" and g.deliver_by == inf:
                    state["actions"] = [*state["actions"], "adopt_delta"]
            return state

    def _vacancy(self):
        if self.current or (self.worker and self.worker.is_alive()):
            return None
        return self.slot

    def prepare(self, revision, arrival=None):
        with self.gate:
            slot = self._vacancy()
            if slot is None or (arrival and arrival.slot is not slot):
                raise Expired
            if arrival:
                self._confirm(arrival)
            self.slot = None
        try:
            with self.lab.lock:
                if self.lab.revision != revision:
                    raise Expired
                self.observe("prepare")
                ctx = delta_project.snapshot(self.lab)
                with self.gate:
                    g = Grant(ctx, secrets.token_hex(24), secrets.token_hex(16), self._now())
                    g.until = g.started + 5
                    self.current = g
                    return dict(session=g.session, mount=g.mount, **g.identity())
        finally:
            with self.gate:
                self.slot = object()

    def loaded(self, mount, runtime, fault):
        # Trusted publication double. The listener exposes no route to this method.
        with self.gate:
            g = self.current
            # Another load on our runtime invalidates this binding. Only an
            # event unrelated by both publication and mount is safely stale.
            if not g or (runtime is not g.context.runtime and mount != g.mount):
                return
            if mount != g.mount or fault or runtime is not g.context.runtime or g.stage != "prepared" or g.loaded:
                self._forget(g)
                return
        # An invalidation above cannot queue behind Git. Only a possible first
        # load needs the project lock. Recheck after releasing the gate.
        with self.lab.lock, self.gate:
            if g is not self.current:
                return
            try:
                self._bound(g)
            except Expired:
                return
            if g.loaded or g.stage != "prepared":
                self._forget(g)
                return
            g.loaded = True

    def mounted(self, session, revision, mount):
        with self.lab.lock, self.gate:
            g = self._find(session, revision)
            self._bound(g)
            self._check(g, "prepared")
            if g.mount != mount or not g.loaded:
                self._forget(g)
                raise Expired
            g.stage, g.until = "bound", g.started + 60
            return {"bound": True}

    def _verify(self, g, stage):
        self.observe(stage)
        with self.gate:
            self._check(g)

        def revoke():
            # Invalidate under the short gate. The reaper owns cancellation
            # callbacks, so neither lock must wait for model/socket cleanup.
            with self.gate:
                self._forget(g)

        try:
            delta_project.snapshot(self.lab, g.context, revoke=revoke, final=stage == "adopting")
        except Exception:
            self.invalidate(g.session)
            raise

    def open(self, session, revision, mount):
        with self.lab.lock:
            with self.gate:
                g = self._find(session, revision)
                self._check(g, "bound")
                if mount != g.mount:
                    self._forget(g)
                    raise Expired
            self._verify(g, "open")
            with self.gate:
                self._bound(g)
                g.live_until = self._check(g, "bound") + 3
                g.stage, g.until = "open", inf
                return dict(session=g.session, **g.identity())

    def live(self, session, revision):
        with self.gate:
            g = self._find(session, revision)
            if g.stage not in ACTIVE:
                raise Expired
            g.live_until = self._check(g) + 3
            self.delivery.notify_all()
            return {"active": True}

    def close(self, session):
        self.invalidate(session)
        return {"closed": True}

    def _recognize(self, g, pcm, region, frame):
        def check():
            with self.lab.lock, self.gate:
                self._bound(g)

        with self.lab.lock:
            self._verify(g, "before_decode")
        check()
        heard = self.decode(pcm)
        with self.lab.lock:
            self._verify(g, "decoded")
        check()
        choice = parse_request(heard)
        if choice in ("deep_green", "deep_blue", "red"):
            if frame is None:
                choice = "ambiguous" if region == "multiple" else "unseen"
            else:
                text = preview_recall.read_hint(self.model, g.turn, frame, g.context.iteration, check)
                target = {"任务名称过长": "length", "任务名称已存在": "duplicate"}.get(text)
                if not target:
                    choice = "unseen"
                elif choice == "red":
                    choice = "unchanged"
                else:
                    return dict(kind="target", target=target, color=choice, heard=heard, region=region)
        return {"kind": choice}

    def turn(self, session, revision, pcm, region, frame, received):
        result = []

        def run():
            try:
                result.append(self._recognize(g, pcm, region, frame))
            except Exception:
                # Never include decoder output or native errors in a response.
                pass

        with self.gate:
            g = self._find(session, revision)
            self._check(g, "uploading")
            g.stage = "recognizing"  # Keep the deadline fixed before the first body read.
            g.turn = Turn(1)
            self.worker = worker = threading.Thread(target=run)
            try:
                worker.start()
            except RuntimeError:
                self.worker = None
                self._forget(g)
                raise Unavailable from None
        # Closing a session never releases a decoder still in native code.
        while worker.is_alive():
            worker.join(.02)
            # A new grant may already own the slot after the old worker exits.
            # Only the independent reaper should poll an arbitrary current grant.
            with self.gate:
                self._check(g)
        with self.lab.lock:
            self._verify(g, "recognized")
            return self._issue_target(g, result)

    def _issue_target(self, g, result):
        with self.gate:
            self._bound(g)
            if not result:
                self._forget(g)
                raise Unavailable
            out = result[0] | g.identity()
            if out["kind"] == "target":
                out["target_ref"] = secrets.token_hex(24)
                g.receipt = Receipt(g.session, g.context, out["target_ref"], out["target"], out["color"])
                g.deliver_by = g.until
                g.until = self._check(g, "recognizing") + 30
                g.stage = "target"
            else:
                g.stage = "terminal"  # No renewal, no reference. Keep all deadlines until write.
            return out

    def _writer(self, session, ref):
        g = self.current
        if not g or g.session != session or not g.receipt or g.receipt.ref != ref:
            raise Expired
        return g

    def returning(self, session, ref, received):
        """Check the same grant at the last point before writing, even without a reference."""
        if ref is None:
            with self.lab.lock, self.gate:
                g = self.current
                if not g or g.session != session or g.stage != "terminal":
                    raise Expired
                try:
                    self._bound(g)
                    self._check(g)
                finally:
                    self._forget(g)
            return
        with self.gate:
            g = self._writer(session, ref)
            now = self._check(g)
            if g.stage == "draft":
                self.times["returning"] = now

    def delivered(self, session, ref):
        """Only the writer of this exact response may release its reference."""
        try:
            with self.gate:
                g = self._writer(session, ref)
                now = self._check(g)
            with self.lab.lock, self.gate:
                self._writer(session, ref)  # A stale callback must not sample a new grant.
                self._bound(g)
                if g.stage == "draft":
                    self.times["returned"] = now
                g.deliver_by = inf
                self.delivery.notify_all()
        except Expired:
            return  # Already sent. Never write another HTTP response.

    def _ready_ref(self):
        g = self.current
        if g and g.deliver_by == inf and g.receipt:
            return g.receipt.ref
        return None

    def ready_ref(self):
        with self.gate:
            return self._ready_ref()

    def receiving(self):
        # Earliest handler point, before even valid_write. Strictly read-only.
        with self.gate:
            start, g = self._sample(), self.current
            if not g:
                return Arrival(start, self.interval, slot=self._vacancy())
            return Arrival(start, self.interval, g.deadline(), session=g.session, revision=g.context.revision,
                           stage=g.stage, loaded=g.loaded, ref=self._ready_ref())

    def after_headers(self, arrival):
        # Observe a transient spike before a slow JSON read can mask it.
        # Only a valid request belonging to this same grant can commit a fault.
        with self.gate:
            checked = self._sample()
            if arrival.received is None or arrival.received > arrival.interval.end:
                checked = None
            return replace(arrival, checked=checked, interval=self.interval)

    def _confirm(self, arrival):
        self._now()  # Closes the interval unless a concurrent trusted read already did.
        if (arrival.received is None or arrival.checked is None
                or not arrival.received <= arrival.checked <= arrival.interval.end):
            self._clock_error()
        if arrival.received >= arrival.deadline:
            self._forget(self.current)
            raise Expired

    def admit(self, arrival, op, data):
        """Revalidate the original eligibility. A turn also reserves the sole upload."""
        # Only media requires a publication check here. Never queue live or
        # close behind the project lock. No body read while either lock is held.
        with (self.lab.lock if op == "turn" else nullcontext()), self.gate:
            g = self.current
            if (not g or g.session != arrival.session or data["session"] != g.session
                    or data["revision"] != arrival.revision or data["revision"] != g.context.revision):
                raise Expired
            if op == "live":
                if arrival.stage not in ACTIVE or g.stage not in ACTIVE:
                    raise Expired
            else:
                stage = {"mounted": "prepared", "open": "bound", "turn": "open",
                         "target": "target", "adopt": "draft"}[op]
                if arrival.stage != stage or g.stage != stage:
                    raise Expired
                if op == "mounted" and not arrival.loaded:
                    if not g.loaded:
                        self._forget(g)
                    raise Expired
                if op in ("target", "adopt"):
                    ref = data["target_ref" if op == "target" else "draft_ref"]
                    if not arrival.ref or not secrets.compare_digest(arrival.ref, ref):
                        raise Expired
            self._confirm(arrival)
            self._check(g)
            if op == "turn":
                self._bound(g)
                g.stage, g.until = "uploading", arrival.received + 25
                self._check(g)

    def may_discard(self, arrival, info):
        # Bounded transport drain for oversized requests only. No grant changes.
        with self.lab.lock, self.gate:
            g, now = self.current, self._sample()
            if (not g or not g.session == arrival.session == info["session"]
                    or not g.context.revision == arrival.revision == info["revision"]
                    or not g.stage == arrival.stage == "open" or now is None
                    or arrival.received is None or arrival.received > arrival.interval.end
                    or arrival.received >= arrival.deadline or not arrival.received <= now < g.deadline()):
                return False
            try:
                delta_project.check_binding(self.lab, g.context)
            except delta_project.DeltaConflict:
                return False
            return True

    def _consume(self, session, revision, stage, ref):
        g = self._find(session, revision)
        self._check(g, stage)
        receipt = g.receipt
        if (g.deliver_by != inf or not receipt or receipt.session != session
                or receipt.context is not g.context
                or not secrets.compare_digest(receipt.ref, ref)):
            raise Expired
        g.receipt = None
        return g, receipt

    def target(self, session, revision, target_ref, received, timings):
        with self.gate:
            g, choice = self._consume(session, revision, "target", target_ref)
            g.stage, g.until = "proposing", received + 5
            timings.update(received=received, queued=self._check(g))
            self.times = timings
        with self.lab.lock:
            try:
                with self.gate:
                    timings["started"] = self._check(g, "proposing")
                self._verify(g, "proposing")
                draft = delta_project.propose(choice.context, choice.target, choice.color)
                self._verify(g, "returning")
                with self.gate:
                    self._bound(g)
                    ref = secrets.token_hex(24)
                    g.deliver_by = g.until
                    g.until = self._check(g, "proposing") + 30
                    g.receipt = replace(choice, ref=ref, fields=tuple(draft.items()))
                    g.stage, g.draft = "draft", draft.copy()
                    return dict(kind="draft", target=choice.target, color=choice.color, spec=draft,
                                draft_ref=ref, **g.identity())
            except Exception:
                self.invalidate(session)
                raise

    def adopt(self, session, revision, draft_ref):
        with self.lab.lock:
            with self.gate:
                g, shown = self._consume(session, revision, "draft", draft_ref)
                g.stage = "adopting"
            expected = dict(shown.fields)

            @contextmanager
            def admit():
                # Last decision after all validation. Close/live remain free to
                # proceed until this short, project-then-session critical section.
                with self.gate:
                    self._bound(g)
                    if (g.context is not shown.context or g.session != shown.session
                            or g.draft != expected):
                        raise Expired
                    self._check(g, "adopting")
                    yield

            try:
                delta_project.adopt(self.lab, shown.context, expected, shown.target, shown.color,
                                    admit, verify=lambda: self._verify(g, "adopting"))
            finally:
                with self.gate:
                    self._forget(g)
            return self.lab.state()
