"""Per-approval cancellation, group exit evidence and token accounting. Memory only."""

import copy
import os
import threading
import time

from codex_relay import consistent_status, observation, strict_json

KEYS = ("input_tokens", "output_tokens")
MAX_SAFE_INTEGER = 2**53 - 1


def valid_tokens(raw):
    if isinstance(raw, dict) and all(
        type(raw.get(k)) is int and 0 <= raw[k] <= MAX_SAFE_INTEGER for k in KEYS
    ):
        return {k: raw[k] for k in KEYS}
    return None


def parse_event(raw):
    event = strict_json(raw)
    if not isinstance(event, dict) or not isinstance(event.get("type"), str):
        raise ValueError("invalid event")
    return event


def failed_item(item):
    """Apply the same error and command checks to delivery and turn accounting."""
    if item["type"] == "error":
        return item.get("severity") != "warning"
    if item["type"] == "command_execution":
        return (item.get("status") != "completed"
                or not consistent_status(item, completed=True)
                or type(item.get("exit_code")) is not int or item["exit_code"] != 0)
    return False


class _Usage:
    """Duplicate evidence can be reported once, but never amounts to a complete turn."""

    def __init__(self):
        self.tokens = None
        self.seen = 0
        self.error = None

    def record(self, raw):
        tokens = valid_tokens(raw)
        self.seen += 1
        if self.seen == 1:
            self.tokens = tokens
            if tokens is None:
                self.error = "invalid_usage"
        elif tokens is not None and tokens == self.tokens:
            self.error = "duplicate_terminal"
        else:
            self.error = "conflicting_terminals"
            self.tokens = None

    @property
    def complete(self):
        return self.seen == 1 and self.error is None


def _observe_item(pending, kind, body):
    if not isinstance(body, dict) or not isinstance(body.get("type"), str) or not body["type"]:
        raise ValueError("invalid item")
    # A standalone completion is legal. Once started, an item needs a matching
    # completion. At most one anonymous item can be outstanding at a time.
    key = body.get("id")
    if "id" in body and (not isinstance(key, str) or not key.strip()):
        raise ValueError("invalid item id")
    if kind == "item.started":
        if key in pending:
            raise ValueError("duplicate start")
        pending[key] = body["type"]
    elif kind == "item.updated" or key in pending:
        if pending.get(key) != body["type"]:
            raise ValueError("unmatched item")
        if kind == "item.completed":
            del pending[key]
    if kind == "item.completed" and body["type"] == "agent_message":
        if not consistent_status(body, completed=True):
            raise ValueError("contradictory message status")
    return kind == "item.completed" and body["type"] in ("command_execution", "agent_message")


def _events(data):
    """One JSONL grammar. Only accounting can retain a repeated terminal."""
    started = item = ended = False
    ids = {}
    pending = {}
    for index, line in enumerate(data.removesuffix(b"\n").split(b"\n")):
        event = parse_event(line.decode("utf-8"))
        kind = event["type"]
        turn = event.get("turn", {})
        if not all(consistent_status(obj, completed=kind == "turn.completed") for obj in (event, turn)):
            raise ValueError("contradictory turn status")
        for obj, key, scope in ((event, "thread_id", "thread"), (turn, "thread_id", "thread"),
                                (event, "turn_id", "turn"), (turn, "id", "turn")):
            if key in obj:
                value = obj[key]
                if (not isinstance(value, str) or not value.strip()
                        or ids.setdefault(scope, value) != value):
                    raise ValueError("ambiguous turn identity")
        if not index and kind == "thread.started":
            continue
        if not started and kind == "turn.started":
            started = True
        elif started and item and not pending and kind == "turn.completed":
            ended = True
        elif not started or ended or kind not in ("item.started", "item.updated", "item.completed"):
            raise ValueError("unexpected turn event")
        else:
            item |= _observe_item(pending, kind, event.get("item"))
        yield event


def successful_turn(stdout):
    events = list(_events(stdout.encode("utf-8")))
    if sum(event["type"] == "turn.completed" for event in events) != 1:
        raise ValueError("expected one completed turn")
    return events


def _turn(data, natural):
    """Observe stdout independently of permission to deliver its result."""
    usage = _Usage()
    try:
        for event in _events(data):
            if event["type"] == "turn.completed":
                usage.record(event.get("usage"))
            elif event["type"] == "item.completed" and failed_item(event["item"]):
                # Preserve a later usage frame as a partial observation only.
                usage.error = "failed_item"
    except (ValueError, RecursionError):
        usage.error = "invalid_turn"
    if data and not natural and not usage.error:
        usage.error = "incomplete_exit"
    return usage


class _Request(_Usage):
    """Incremental SSE accounting for one admitted Responses request."""

    def __init__(self, execution):
        super().__init__()
        self.owner = execution
        self.started_ns = execution.clock()
        self.ended_ns = self.rid = None
        self.buffer = bytearray()
        self.done = False

    @property
    def successful(self):
        """A valid response may still lack trustworthy counts."""
        return self.ended_ns is not None and self.seen == 1 and self.error in (None, "invalid_usage")

    def feed(self, chunk):
        with self.owner.guard:
            if self.owner.sealed or self.ended_ns is not None or self.error == "invalid_stream":
                return
            try:
                if len(chunk) + len(self.buffer) > 256 * 1024:
                    raise ValueError
                self.buffer.extend(chunk)
                while True:
                    end = self.buffer.find(b"\n\n")
                    windows = self.buffer.find(b"\r\n\r\n")
                    if windows >= 0 and (end < 0 or windows < end):
                        end, size = windows, 4
                    elif end >= 0:
                        size = 2
                    else:
                        return
                    self._frame(bytes(self.buffer[:end]))
                    del self.buffer[:end + size]
            except (TypeError, KeyError, ValueError, RecursionError):
                self.error = "invalid_stream"
                self.buffer.clear()

    def _frame(self, frame):
        lines = frame.decode("utf-8").splitlines()
        data = "\n".join(line[5:].lstrip(" ") for line in lines if line.startswith("data:"))
        kinds = [line[6:].strip() for line in lines if line.startswith("event:")]
        if all(line.startswith(":") for line in lines):
            return
        if self.done:
            raise ValueError
        if data == "[DONE]" and self.seen and not kinds:
            self.done = True
            return
        event = observation(data.encode("utf-8"))
        if not isinstance(event, dict):
            raise ValueError
        kind = event["type"]
        if kinds and kinds != [kind]:
            raise ValueError
        if kind == "response.created":
            rid = event["response"]["id"]
            if self.rid is not None or rid in self.owner.response_ids:
                raise ValueError
            self.owner.response_ids.add(rid)
            self.rid = rid
        elif self.rid is None or ("response" in event and event["response"]["id"] != self.rid):
            raise ValueError
        elif kind == "response.completed":
            self.record(event["response"].get("usage"))
        elif self.seen:
            raise ValueError

    def close(self, complete=True):
        with self.owner.guard:
            if self.owner.sealed or self.ended_ns is not None:
                return
            self.ended_ns = self.owner.clock()
            if (not complete or self.buffer) and self.error != "invalid_stream":
                self.error = "truncated_request"
            self.buffer.clear()
            self.rid = None


class Execution(threading.Event):
    """One-shot Event. Admission and nonblocking writes serialize with Stop, never Popen/wait."""

    def __init__(self, local=False, clock=time.monotonic_ns):
        super().__init__()
        self.local = local
        self.clock = clock
        self.guard = threading.RLock()
        self.t0 = self.sealed_ns = None
        self.resources = {}
        self._settled = set()
        self.requests = []
        self.response_ids = set()
        self.cli = _Usage()
        self.tokens = self.reason = None

    @property
    def sealed(self):
        return self.sealed_ns is not None

    def set(self):
        with self.guard:
            if not self.sealed and not self.is_set():
                self.t0 = self.clock()
                super().set()

    def cancel_without_stop(self):
        """Service loss or shutdown closes admission without starting a Stop timer."""
        with self.guard:
            if not self.sealed:
                super().set()

    def clear(self):
        raise RuntimeError("An execution cannot be restarted")

    def write(self, fd, chunk):
        with self.guard:
            if self.is_set() or self.sealed:
                return None
            return os.write(fd, chunk)

    def begin(self, name):
        with self.guard:
            if self.sealed or self.is_set() or name in self.resources:
                return False
            admitted = self.clock()
            self.resources[name] = dict(
                admitted_ns=admitted, started_ns=admitted, term_ns=None, kill_ns=None, exited_ns=None,
                confirmed=False, forced=False, timed_out=False,
            )
            return True

    def not_started(self, name):
        """Use only for a proven launch failure. Keep the admission and cleanup times."""
        with self.guard:
            if not self.sealed and name not in self._settled:
                self.resources[name]["started_ns"] = None
                self.finish(name)

    def pending(self, name):
        with self.guard:
            return not self.sealed and name in self.resources and name not in self._settled

    def signal(self, name, *, forced):
        with self.guard:
            if not self.sealed and name not in self._settled:
                resource = self.resources[name]
                resource["kill_ns" if forced else "term_ns"] = self.clock()
                resource["forced"] |= forced

    def finish(self, name, *, confirmed=True, forced=False, timed_out=False):
        """Settle once. Recovery by a test harness is not proof at the deadline."""
        with self.guard:
            if self.sealed or name in self._settled:
                return
            resource = self.resources[name]
            self._settled.add(name)
            resource["confirmed"] = confirmed and not timed_out
            resource["forced"] |= forced
            resource["timed_out"] = timed_out
            if resource["confirmed"]:
                resource["exited_ns"] = self.clock()

    @property
    def uncertain(self):
        with self.guard:
            return any(not item["confirmed"] for item in self.resources.values())

    @property
    def can_publish(self):
        """Only a first preview server can stay live through publication."""
        with self.guard:
            return (
                not self.sealed and not self.is_set()
                and "vite_serve" not in self._settled
                and {key for key, item in self.resources.items() if not item["confirmed"]} == {"vite_serve"}
                and self.resources["vite_serve"]["term_ns"] is None
            )

    def transfer_preview(self):
        with self.guard:
            if not self.can_publish:
                raise RuntimeError("Preview ownership changed")
            del self.resources["vite_serve"]

    def request(self):
        with self.guard:
            if not self.local or self.is_set() or self.sealed or len(self.requests) >= 128:
                return None
            req = _Request(self)
            self.requests.append(req)
            return req

    def observe_cli(self, data, *, natural):
        turn = _turn(data, natural)
        with self.guard:
            if not self.sealed:
                self.cli = turn

    def _total(self, fallback):
        if self.uncertain:
            return None, "unconfirmed_exit"
        if "cli" not in self.resources and not self.local:
            return valid_tokens(fallback), "no_cli"
        if not self.cli.complete:
            return None, self.cli.error or "missing_cli_usage"
        if self.local:
            if not self.requests:
                return None, "no_requests"
            for req in self.requests:
                if req.ended_ns is None or not req.complete:
                    return None, req.error or "incomplete_request"
            total = valid_tokens({k: sum(req.tokens[k] for req in self.requests) for k in KEYS})
            if total is None:
                return None, "request_overflow"
            if total != self.cli.tokens:
                return None, "usage_mismatch"
        return self.cli.tokens, None

    def seal(self, fallback=None):
        with self.guard:
            if not self.sealed:
                self.tokens, self.reason = self._total(fallback)
                self.sealed_ns = self.clock()
                self.response_ids.clear()
                for req in self.requests:
                    req.rid = None
                    req.buffer.clear()
            return copy.copy(self.tokens)

    def report(self):
        """Only anonymous counters and monotonic timestamps, never CLI or SSE bodies."""
        with self.guard:
            pending = {
                name: r for name, r in self.resources.items() if self.t0 is not None
                and (r["exited_ns"] is None or r["exited_ns"] >= self.t0)
            }
            active = {name: r for name, r in pending.items() if r["started_ns"] is not None}
            cli_ns = active.get("cli", {}).get("exited_ns")
            elapsed = on_time = None
            if active and not self.uncertain:
                # Include all preparation cleanup, but never count a failed launch alone.
                elapsed = max(r["exited_ns"] for r in pending.values()) - self.t0
                on_time = elapsed <= 2_000_000_000 and not any(
                    r["forced"] or r["timed_out"] for r in pending.values()
                )
            return copy.deepcopy(dict(
                t0_ns=self.t0, sealed_ns=self.sealed_ns, resources=self.resources,
                cli_ms=(cli_ns - self.t0) / 1e6 if cli_ns is not None else None,
                total_ms=elapsed / 1e6 if elapsed is not None else None,
                on_time=on_time, uncertain=self.uncertain, cli_tokens=self.cli.tokens,
                request_tokens=[r.tokens for r in self.requests] if self.local else None,
                request_times_ns=[(r.started_ns, r.ended_ns) for r in self.requests],
                requests_complete=sum(r.complete and r.ended_ns is not None for r in self.requests)
                if self.local else None,
                tokens=self.tokens, reason=self.reason,
            ))
