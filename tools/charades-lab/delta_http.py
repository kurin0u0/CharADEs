"""Test-only protocol adapter, bound exclusively to a published() fixture on loopback."""

import json
import re
import secrets
import threading
from contextlib import contextmanager

from delta_fixture import PriorVersion, Runtime
from delta_project import DeltaConflict
from preview_delta import Expired, Session, Unavailable
from serve import Handler, LocalServer, unique_fields

FIELDS = {
    "prepare": {"revision"}, "mounted": {"session", "revision", "mount"},
    "open": {"session", "revision", "mount"}, "live": {"session", "revision"},
    "close": {"session"}, "target": {"session", "revision", "target_ref"},
    "adopt": {"action", "session", "revision", "draft_ref"},
}
TURN_HEADERS = {"x-lab-" + key for key in ("session", "revision", "delta-region", "width", "height")}
ROUTES = {"/preview-delta/" + k: k for k in (*FIELDS, "turn") if k != "adopt"} | {"/action": "adopt"}
REJECT = {"error": "会话、阶段或当前版本已失效。"}
TOO_LONG = "整段录音超过 12 秒，本次未采用"


def check_fields(op, data):
    if type(data) is not dict or data.keys() != FIELDS[op]:
        raise ValueError
    for k, v in data.items():
        if k == "revision":
            if type(v) is not int or not 0 < v < 2**53:
                raise ValueError
        elif k == "action":
            if v != "adopt_delta":
                raise ValueError
        elif type(v) is not str or not re.fullmatch("[a-f0-9]{32}" if k == "mount" else "[a-f0-9]{48}", v):
            raise ValueError
    data.pop("action", None)


class DeltaHandler(Handler):
    permissions = "camera=(), microphone=(), display-capture=()"

    def do_GET(self):
        if (self.path != "/state" or self.headers.get_all("Host") != [self.server.host]
                or self.headers.get_all("Origin") not in (None, [self.server.origin])
                or not self.valid_token()):
            return self.reply(403, REJECT)
        self.reply(200, self.server.delta.state())

    def number(self, key):
        value = self.headers.get(key, "")
        if not re.fullmatch(r"[0-9]{1,16}", value):
            raise ValueError
        return int(value)

    def media(self):
        info = dict(session=self.headers["X-Lab-Session"], revision=self.number("X-Lab-Revision"))
        check_fields("live", info)
        region = self.headers["X-Lab-Delta-Region"]
        w, h = self.number("X-Lab-Width"), self.number("X-Lab-Height")
        if region in ("top", "middle", "bottom"):
            if not (1 <= w <= 480 and 1 <= h <= 480):
                raise ValueError
        elif region not in ("none", "multiple") or w or h:
            raise ValueError
        size = self.number("Content-Length") - w*h*3
        if size > 384000:
            # Let a bounded loopback sender finish writing before we close.
            # Drop at most one extra second, in chunks, never decode or echo.
            if size <= 384000 + 32000:
                remaining = size + w*h*3
                while remaining:
                    chunk = self.rfile.read(min(16384, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
            raise ValueError(TOO_LONG)
        if size <= 0 or size % 2:
            raise ValueError
        body = self.body(384000 + 480*480*3)
        info.update(region=region, pcm=body[:size], frame=(w, h, body[size:]) if w else None)
        return info

    def do_POST(self):
        delta = self.server.delta
        received = delta.clock()
        op = ROUTES.get(self.path)
        mime = "application/octet-stream" if op == "turn" else "application/json"
        if not op or not self.valid_write(mime) or self.headers["Content-Type"] != mime:
            return self.reply(403, REJECT)
        try:
            names = [k.lower() for k in self.headers]
            modes = {k for k in names if k.startswith("x-lab-") and k != "x-lab-token"}
            if (len(set(names)) != len(names) or "content-encoding" in names or "transfer-encoding" in names
                    or modes != (TURN_HEADERS if op == "turn" else set())):
                raise ValueError
            if op in ("target", "adopt"):
                ready = delta.ready_ref()
            if op == "turn":
                data = self.media()
            else:
                data = json.loads(self.body(512).decode("utf-8"), object_pairs_hook=unique_fields)
                check_fields(op, data)
        except (ValueError, TimeoutError, RecursionError) as error:
            message = TOO_LONG if str(error) == TOO_LONG else "无效的预览反馈请求。"
            return self.reply(400, {"error": message})
        try:
            if op in ("target", "adopt"):
                ref = data["target_ref" if op == "target" else "draft_ref"]
                if ready is None or not secrets.compare_digest(ref, ready):
                    raise Expired
            if op in ("turn", "target"):
                data["received"] = received
            if op == "target":
                timings = data["timings"] = {}
            result = getattr(delta, op)(**data)
            if op in ("target", "turn"):
                if delta.clock() >= received + (5 if op == "target" else 25):
                    delta.invalidate(data["session"])
                    raise Expired
                if op == "target":
                    timings["returning"] = delta.clock()
        except Expired:
            return self.reply(409, REJECT)
        except DeltaConflict as exc:
            if str(exc) == "当前项目不符合预览反馈范围":
                return self.reply(409, {"error": str(exc)})
            return self.reply(409, REJECT)
        except Unavailable:
            return self.reply(503, {"error": "本机识别不可用。"})

        # A successful prepare is the only request without an incoming session.
        # Bind cleanup to this writer, even if another grant starts mid-write.
        issued = result["session"] if op == "prepare" else data["session"]
        try:
            self.reply(200, result)
        except OSError:
            self.close_connection = True
            delta.invalidate(issued)
            return  # Some bytes may already have left the socket.
        if op == "target":
            timings["returned"] = delta.clock()
            delta.delivered(issued, result["draft_ref"])
        elif op == "turn" and "target_ref" in result:
            delta.delivered(issued, result["target_ref"])


class _Server(LocalServer):
    def service_actions(self):
        self.delta.expire()


@contextmanager
def experiment(lab, decode, model, **opts):
    # There is no launch flag, external project parameter, static page or generic action route.
    if not (isinstance(lab.provider, PriorVersion) and isinstance(lab.runtime, Runtime)
            and lab.realtime == "local" and lab.stack and lab.iteration == 1):
        raise ValueError("isolated synthetic publication required")
    with _Server(lab, DeltaHandler) as server:
        server.delta = Session(lab, decode, model, **opts)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .02})
        thread.start()
        try:
            yield server
        finally:
            server.delta.invalidate()
            server.shutdown()
            server.delta.expire()
            thread.join()
            worker = server.delta.worker
            if worker:
                worker.join(45)
                if worker.is_alive():
                    raise RuntimeError("recognizer exit unconfirmed")
