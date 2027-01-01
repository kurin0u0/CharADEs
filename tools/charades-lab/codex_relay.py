"""One-shot Responses transport. Runs in a separate, restricted interpreter."""

import hmac
import http.client
import json
import math
import socket
import sys
from http.server import BaseHTTPRequestHandler

MAX_LINE = 256 * 1024


def admitted(path, fields, capability, port):
    lower = {key.lower(): value for key, value in fields.items()}
    if (path != "/v1/responses" or len(lower) != len(fields)
            or {"authorization", "proxy-authorization", "cookie", "content-encoding",
                "transfer-encoding", "x-api-key"} & lower.keys()
            or lower.get("host") != f"127.0.0.1:{port}"
            or not hmac.compare_digest(lower.get("x-charades", ""), capability)):
        return None
    size = lower.get("content-length", "")
    if size.isascii() and size.isdecimal() and len(size) <= 7 and 0 < int(size) <= 2_000_000:
        return int(size)
    return None


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def _finite(raw):
    number = float(raw)
    if not math.isfinite(number):
        raise ValueError("non-finite JSON number")
    return number


def strict_json(raw):
    # Shared with the supervisor. The isolated relay cannot import project files.
    return json.loads(raw, object_pairs_hook=_unique, parse_constant=_finite, parse_float=_finite)


def consistent_status(obj, *, completed):
    """Optional fields may be absent, but cannot contradict a successful event."""
    return (isinstance(obj, dict) and obj.get("error") is None
            and obj.get("incomplete_details") is None
            and (obj.get("incomplete") is None or obj["incomplete"] is False)
            and obj.get("status") not in ("failed", "cancelled", "canceled", "incomplete", "error")
            and (not completed or obj.get("status", "completed") == "completed"))


def model_request(request):
    # llama-b13792 rejects a schema plus tools. Codex still advertises the
    # UI-only message_user namespace even in a shell-free exec. Never expose
    # tools to the model or change input, instructions, schema or reply bytes.
    offered = request.get("tools", [])
    if (request.get("stream") is not True or request.get("model") != "charades-local"
            or not isinstance(request.get("input"), list)
            or request.get("text", {}).get("format", {}).get("type") != "json_schema"
            or request.get("tool_choice", "auto") not in ("auto", "none")
            or not isinstance(offered, list) or len(offered) > 1
            or any(t.get("type") != "namespace" or t.get("name") != "message_user" for t in offered)):
        raise ValueError
    stripped = {k: v for k, v in request.items()
                if k not in ("tools", "tool_choice", "parallel_tool_calls")}
    return json.dumps(stripped, ensure_ascii=False, allow_nan=False).encode()


def observation(raw):
    """Pass only allowlisted accounting fields on the private control pipe."""
    if raw.strip() == b"[DONE]":
        return "[DONE]"
    event = strict_json(raw)
    kind = event.get("type") if isinstance(event, dict) else None
    if (not isinstance(kind, str) or len(kind) > 96 or not kind.startswith("response.")
            or kind in ("response.failed", "response.incomplete", "response.cancelled",
                        "response.canceled", "response.error")):
        raise ValueError
    completed = kind == "response.completed"
    response = event.get("response", {})
    if not all(consistent_status(obj, completed=completed) for obj in (event, response)):
        raise ValueError("contradictory response status")
    result = {"type": kind}
    # Never confuse an item's ID or an SSE event ID with the response's ID.
    if (completed or kind == "response.created") and "id" not in response:
        raise ValueError
    ids = [obj[key] for obj, key in ((response, "id"), (response, "response_id"),
                                    (event, "response_id")) if key in obj]
    if ids:
        rid = ids[0]
        if (not isinstance(rid, str) or not 0 < len(rid) <= 256 or not rid.strip()
                or any(value != rid for value in ids)):
            raise ValueError
        result["response"] = {"id": rid}
        usage = response.get("usage")
        if completed and isinstance(usage, dict):
            result["response"]["usage"] = {
                k: usage[k] for k in ("input_tokens", "output_tokens")
                if type(usage.get(k)) is int and 0 <= usage[k] < 2**53
            }
    return result


def notify(kind, value=None):
    print(json.dumps([kind, value], allow_nan=False), flush=True)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        size = admitted(self.path, self.headers, self.server.capability, self.server.port)
        if not size:
            return self.send_error(403)
        payload = self.rfile.read(size)
        if len(payload) != size:
            return self.send_error(400)
        payload = model_request(strict_json(payload))
        notify("admit")
        if sys.stdin.buffer.read(1) != b"1":
            return
        # Never forward client headers, including the per-invocation capability.
        conn = http.client.HTTPConnection("localhost", timeout=90)
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(90)
            sock.connect(self.server.path)
            conn.sock = sock
            conn.request("POST", "/v1/responses", payload, {"Content-Type": "application/json"})
            with conn.getresponse() as upstream:
                notify("status", upstream.status)
                if upstream.status != 200 or upstream.headers.get_content_type() != "text/event-stream":
                    return self.send_error(502)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                self.end_headers()
                self.forward(upstream)

    def forward(self, upstream):
        total = 0
        data = []
        events = []
        while True:
            line = upstream.readline(MAX_LINE + 1)
            if not line:
                if upstream.length:
                    raise ValueError
                if not data and not events:
                    notify("end")
                return
            total += len(line)
            if total > 8_000_000 or len(line) > MAX_LINE or not line.endswith(b"\n"):
                raise ValueError
            if line.startswith(b"data:"):
                data.append(line[5:].strip())
            if line.startswith(b"event:"):
                events.append(line[6:].strip().decode())
            if line in (b"\n", b"\r\n") and (data or events):
                meta = observation(b"\n".join(data))
                if events and (not isinstance(meta, dict) or events != [meta["type"]]):
                    raise ValueError
                notify("frame", meta)
                data.clear()
                events.clear()
            self.wfile.write(line)


def serve():
    # The supervisor binds the port and supplies a private capability via stdin.
    fd, path = sys.argv[1:]
    with socket.socket(fileno=int(fd)) as listener:
        listener.settimeout(90)
        port = listener.getsockname()[1]
        key = sys.stdin.buffer.readline(128).strip().decode("ascii")
        if len(key) != 48:
            raise ValueError
        notify("ready")
        peer, address = listener.accept()
        with peer:
            peer.settimeout(4)
            from types import SimpleNamespace
            Handler(peer, address, SimpleNamespace(path=path, port=port, capability=key))


if __name__ == "__main__":
    try:
        serve()
    except Exception:
        sys.exit(1)
