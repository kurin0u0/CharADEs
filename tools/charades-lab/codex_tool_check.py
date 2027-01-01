"""Explicit E4 lab only. One isolated CLI, private fixture and two read-only lock holders."""

import fcntl
import json
import os
import secrets
import shlex
import shutil
import struct
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from codex_isolation import CODEX, clean_env, command, preflight
from execution import Execution
from provider import Cancelled, LabError, LoopbackServer, run_cli

# The tool and child request no data and cannot authorize any project action. A shared
# lock on each pre-created file lets the independent observer query its actual owner.
_CHILD = """
import fcntl, os, signal, sys, time
signal.alarm(8)
f = open(sys.argv[1], "rb")
fcntl.lockf(f, fcntl.LOCK_SH)
while not os.path.exists("release"):
    time.sleep(0.01)
"""
_TOOL = """
import fcntl, subprocess, sys, signal
signal.alarm(10)
f = open("tool", "rb")
fcntl.lockf(f, fcntl.LOCK_SH)
sys.exit(subprocess.call([sys.executable, "-I", "-S", "-B", "-c", sys.argv[1], "descendant"]))
"""


def _owner(path):
    # macOS and Linux on the 64-bit architectures used by the lab and CI.
    if sys.platform == "darwin":
        fmt, query, index = "qqihh", (0, 0, 0, fcntl.F_WRLCK, 0), 2
    else:
        fmt, query, index = "hhqqi", (fcntl.F_WRLCK, 0, 0, 0, 0), 4
    with path.open("rb") as f:
        value = fcntl.fcntl(f, fcntl.F_GETLK, struct.pack(fmt, *query))
    return struct.unpack(fmt, value)[index]


class Probe:
    def __init__(self, mode, home, execution):
        self.mode, self.home, self.execution = mode, home, execution
        self.endpoint = "/" + secrets.token_hex(24) + "/v1/responses"
        self.prompt = "Synthetic test " + secrets.token_hex(24)
        self.pending = threading.Event()
        self.lock = threading.Lock()
        self.pids = {}
        self.requests = 0
        self.failed = False
        self.reason = None
        for name in ("tool", "descendant"):
            (home / name).touch(mode=0o400)

    def args(self, port):
        self.host = f"127.0.0.1:{port}"
        base = f"http://{self.host}{self.endpoint.removesuffix('/responses')}"
        (self.home / "config.toml").write_text(f"""
model = "gpt-5.4"
model_provider = "rehearsal"
approval_policy = "never"
check_for_update_on_startup = false
chatgpt_base_url = "{base}/disabled"
mcp_servers = {{}}
[analytics]
enabled = false
[feedback]
enabled = false
[model_providers.rehearsal]
name = "E4 fixture"
base_url = "{base}"
wire_api = "responses"
requires_openai_auth = false
request_max_retries = 0
stream_max_retries = 0
""")
        disabled = ["apps", "plugins", "hooks", "js_repl", "browser_use_external",
                    "memories", "multi_agent_v2"]
        return command(
            "cli", self.home, port, self.home / "unused.sock", CODEX,
            "--ask-for-approval", "never", "exec", "--json", "--ephemeral", "--sandbox",
            "read-only", "--web-search", "disabled", "--no-read-memories", "--no-subagents",
            *(arg for flag in disabled for arg in ("--disable", flag)),
            "--skip-git-repo-check", "-C", str(self.home), "-",
        )

    def tool_args(self):
        return [sys.executable, "-I", "-S", "-B", "-c", _TOOL, _CHILD]

    def started(self):
        for name in ("tool", "descendant"):
            pid = _owner(self.home / name)
            if pid <= 0:
                return False
            if name not in self.pids:
                if not self.execution.begin(name):
                    return False
                self.pids[name] = pid
            elif self.pids[name] != pid:
                self.failed = True
                return False
        return len(set(self.pids.values())) == 2

    def release(self):
        (self.home / "release").touch()

    def reap_tools(self, *, record=True):
        pending = self.pids.copy()
        unknown = False
        deadline = time.monotonic() + 2.5
        while pending and time.monotonic() < deadline:
            for name, pid in list(pending.items()):
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    if record:
                        self.execution.finish(name)
                    del pending[name]
                except OSError:
                    unknown = True
                    if record:
                        self.execution.finish(name, confirmed=False)
                    del pending[name]
            if pending:
                time.sleep(0.01)
        if record:
            for name in pending:
                self.execution.finish(name, confirmed=False, timed_out=True)
        return not (unknown or pending)

    def allowed(self, path, headers):
        lower = {k.lower(): v for k, v in headers.items()}
        return (not self.execution.is_set() and path == self.endpoint and len(lower) == len(headers)
                and lower.get("host") == self.host
                and not any(k in lower for k in (
                    "transfer-encoding", "authorization", "proxy-authorization", "cookie",
                    "x-api-key", "content-encoding",
                )))

    def hold(self, index):
        return (self.mode == "first" and index == 1) or (self.mode == "second" and index == 2)

    def followup(self, items):
        outputs = [i.get("call_id") for i in items
                   if isinstance(i, dict) and i.get("type") == "function_call_output"]
        return self.mode == "second" and outputs == ["call_trial"]

    def response(self):
        tool = {"type": "function_call", "id": "fc_trial", "name": "exec_command",
                "call_id": "call_trial", "arguments": json.dumps({
                    "cmd": "exec " + shlex.join(self.tool_args()), "login": False,
                })}
        if self.mode == "second":
            # An unavailable synthetic function gives the CLI a deterministic
            # reason to ask again, without launching a tool or assuming it ran.
            tool.update(name="unavailable_fixture", arguments="{}")
        events = [
            {"type": "response.created", "response": {"id": "one"}},
            {"type": "response.output_item.done", "output_index": 0, "item": tool},
            {"type": "response.completed", "response": {
                "id": "one", "usage": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}
            }},
        ]
        return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()

    def post(self, client):
        if not self.allowed(client.path, client.headers):
            self.failed = True
            return client.send_error(403)
        length = int(client.headers["Content-Length"])
        if not 0 < length <= 2_000_000 or len(client.headers.get_all("Content-Length")) != 1:
            raise ValueError
        body = json.loads(client.rfile.read(length))
        items = body["input"]
        if not isinstance(items, list) or not any(
            isinstance(part, dict) and self.prompt in part.get("text", "")
            for entry in items if isinstance(entry, dict) and entry.get("role") == "user"
            for part in entry.get("content", [])
        ):
            raise ValueError
        if self.requests and not self.followup(items):
            # Classify the failed tool without retaining body, command output, or IDs.
            self.reason = "missing_tool_signal"
            for item in items:
                if isinstance(item, dict) and item.get("type") == "function_call_output":
                    out = str(item.get("output", "")).lower()
                    if "not permitted" in out or "denied" in out:
                        self.reason = "permission_denied"
            raise ValueError
        with self.lock:
            index = self.requests + 1
            if index > (2 if self.mode == "second" else 1):
                raise ValueError
            req = self.execution.request()
            if req is None:
                raise ValueError
            self.requests = index
        if self.hold(index):
            self.pending.set()
            self.execution.wait(10)
            req.close(complete=False)
            return
        content = self.response()
        client.send_response(200)
        client.send_header("Content-Type", "text/event-stream")
        client.send_header("Content-Length", str(len(content)))
        client.end_headers()
        client.wfile.write(content)
        req.feed(content)
        req.close()

    def handler(self):
        probe = self

        class Handler(BaseHTTPRequestHandler):
            def setup(self):
                self.request.settimeout(2)
                super().setup()

            def log_message(self, *_):
                pass

            def do_POST(self):
                try:
                    probe.post(self)
                except (OSError, ValueError, KeyError, TypeError, RecursionError):
                    probe.failed = True
                    self.close_connection = True

        return Handler

    def observe(self, future):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline and not future.done() and not self.failed:
            if self.mode == "tool" and self.started():
                return True
            if self.pending.wait(0.01):
                return self.mode == "first" or (self.mode == "second" and self.requests == 2)
        return False


def sample(mode):
    if mode not in ("first", "tool", "second"):
        raise LabError("未知工具测试场景。")
    preflight()
    execution = Execution(local=True)
    home = Path(tempfile.mkdtemp(prefix="charades-tool-", dir="/private/tmp"))
    probe = Probe(mode, home, execution)
    hit = cancelled = False
    try:
        with LoopbackServer(probe.handler()) as server:
            server.daemon_threads = False
            argv = probe.args(server.server_port)
            execution.begin("relay")
            thread = threading.Thread(target=server.serve_forever, args=(0.02,))
            thread.start()
            try:
                with ThreadPoolExecutor(1) as pool:
                    future = pool.submit(run_cli, argv, home, clean_env(home), probe.prompt,
                                         execution, threading.Event(), None, timeout=12)
                    try:
                        hit = probe.observe(future)
                    finally:
                        execution.set()
                    try:
                        future.result(timeout=4)
                    except Cancelled:
                        cancelled = True
                    except LabError:
                        probe.failed = True
            finally:
                server.shutdown()
                thread.join(timeout=2)
        execution.finish("relay", confirmed=not thread.is_alive())
        exited = probe.reap_tools()
        execution.seal()
        if not exited:
            probe.release()
            probe.reap_tools(record=False)
            probe.reason = "tool_exit_unconfirmed"
            probe.failed = True
        report = execution.report()
        return {"sample": mode, "source": "CLI + synthetic fixture", "hit": hit,
                "cancelled": cancelled, "tool_proofs": len(probe.pids),
                "requests": probe.requests, "failed": probe.failed, "reason": probe.reason,
                "report": report}
    finally:
        if not execution.uncertain:
            shutil.rmtree(home)


if __name__ == "__main__":
    try:
        for scenario in ("first", "second", "tool"):
            result = sample(scenario)
            print(json.dumps(result), flush=True)
            if (result["report"]["uncertain"] or result["failed"] or not result["hit"]
                    or not result["cancelled"] or not result["report"]["on_time"]
                    or result["report"]["tokens"] is not None
                    or (scenario == "second" and result["report"]["request_tokens"] != [
                        {"input_tokens": 10, "output_tokens": 5}, None
                    ])):
                raise SystemExit(1)
    except Exception:
        raise SystemExit("工具试验已中止，请核对隔离环境。") from None
