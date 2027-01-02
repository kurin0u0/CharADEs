"""One isolated, expiring preview suggestion. No routes in the ordinary ProjectServer."""

import secrets
import threading
import time
from contextlib import contextmanager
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
        self.current = self.worker = None
        self.retired = []
        self.last = -inf
        self.clock_fault = False  # Sticky observation for the offline probe.
        self.observe = lambda stage: None  # Controlled fault barrier, outside gate.
        self.times = {}

    def _forget(self, g):
        if g is not None and g is self.current:
            self.current = None
            g.receipt = g.draft = None
            if g.turn:
                g.turn.cancelled.set()
                self.retired.append(g.turn)

    def invalidate(self, session=None):
        with self.gate:
            g = self.current
            if not g or (session is not None and session != g.session):
                return
            self._forget(g)
        self.expire()

    def _now(self):
        # Called only under gate. Do not compare a timestamp taken outside
        # this lock with a later reading from a concurrent heartbeat.
        try:
            now = self.clock()
            valid = type(now) in (int, float) and isfinite(now) and now >= self.last
        except Exception:
            valid = False
        if not valid:
            self.clock_fault = True
            self._forget(self.current)
            raise Expired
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
        now = self._fresh()
        if not g or g is not self.current or (stage and g.stage != stage):
            raise Expired
        return now

    def _find(self, session, revision):
        g = self.current
        self._check(g)
        if g.session != session or g.context.revision != revision:
            raise Expired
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

    def _vacant(self):
        self._fresh()
        if self.current or (self.worker and self.worker.is_alive()):
            raise Expired

    def prepare(self, revision):
        with self.lab.lock:
            with self.gate:
                self._vacant()
            if self.lab.revision != revision:
                raise Expired
            self.observe("prepare")
            ctx = delta_project.snapshot(self.lab)
            with self.gate:
                self._vacant()
                g = Grant(ctx, secrets.token_hex(24), secrets.token_hex(16), self._now())
                g.until = g.started + 5
                self.current = g
                return dict(session=g.session, mount=g.mount, **g.identity())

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
            if g.stage in ("prepared", "bound"):
                raise Expired
            g.live_until = self._check(g) + 3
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
            self._check(g, "open")
            g.stage, g.until = "recognizing", received + 25
            self._check(g)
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
            self.expire()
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
                self._forget(g)
            return out

    def _writer(self, session, ref):
        g = self.current
        if not g or g.session != session or not g.receipt or g.receipt.ref != ref:
            raise Expired
        return g

    def returning(self, session, ref, received):
        """Final clock check before writing, including results without a grant."""
        with self.gate:
            if ref is None:  # Terminal turn. It already relinquished the grant.
                if self.current or self._now() >= received + 25:
                    raise Expired
                return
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
                if g.stage == "draft":
                    self.times["returned"] = now
            with self.lab.lock, self.gate:
                self._writer(session, ref)  # A stale callback must not sample a new grant.
                self._bound(g)
                g.deliver_by = inf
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
        # Capture time and eligibility together, before reading the body.
        # A slow sender holds neither the project lock nor the grant.
        with self.gate:
            return self._fresh(), self._ready_ref()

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
