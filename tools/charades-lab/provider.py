"""Scripted loopback Responses service for a disposable Codex CLI rehearsal."""

import contextlib
import json
import os
import secrets
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer


class LoopbackServer(ThreadingHTTPServer):
    """Use the bound IPv4 address without waiting for a reverse DNS lookup."""

    def __init__(self, handler):
        super().__init__(("127.0.0.1", 0), handler)

    def server_bind(self):
        # HTTPServer.server_bind calls getfqdn, which can block even on localhost.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address


class LabError(Exception):
    pass


class Cancelled(LabError):
    """The worker has not started a CLI or has confirmed its exit."""


class ExitUnconfirmed(LabError):
    """The task must not be discarded in this process."""


def find_codex():
    bundled = Path(
        "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"
    )
    if bundled.is_file():
        return str(bundled)
    return shutil.which("codex")


def environment(root):
    return {
        "HOME": str(root),
        "PATH": os.defpath + ":/usr/local/bin:/opt/homebrew/bin",
        "LC_ALL": "en_US.UTF-8",
        "GIT_CEILING_DIRECTORIES": str(root),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_ALLOW_PROTOCOL": "",
        "GIT_OPTIONAL_LOCKS": "0",
        "NO_PROXY": "127.0.0.1,localhost",
        "no_proxy": "127.0.0.1,localhost",
        "HTTP_PROXY": "http://127.0.0.1:1",
        "HTTPS_PROXY": "http://127.0.0.1:1",
    }


@contextlib.contextmanager
def scripted_model(spec, scenario):
    path = "/" + secrets.token_hex(24)
    if type(spec.get("step")) is not int or spec["step"] not in (2, 5, 10):
        raise LabError("实验只支持加 2、5 或 10。")
    step = spec["step"]
    command = f"LC_ALL=C /usr/bin/perl -pi -e 's/^STEP = 1$/STEP = {step}/' counter.py"
    if scenario == "failed_command":
        command = "exit 9"
    marker = json.dumps(spec, sort_keys=True)
    calls = []
    completed_tool = threading.Event()
    closing = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            if self.path != path + "/responses" or self.headers.get("Authorization"):
                return self.send_error(403)
            self.connection.settimeout(2)
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return self.send_error(400)
            if not 0 < length < 2_000_000:
                return self.send_error(413)
            try:
                body = json.loads(self.rfile.read(length))
            except ValueError:
                return self.send_error(400)
            if not isinstance(body, dict) or not isinstance(body.get("input"), list):
                return self.send_error(400)
            items = body.get("input", [])
            if not any(
                isinstance(part, dict) and isinstance(part.get("text"), str) and marker in part["text"]
                for entry in items
                if isinstance(entry, dict)
                and entry.get("role") == "user"
                and isinstance(entry.get("content"), list)
                for part in entry["content"]
            ):
                return self.send_error(422)
            calls.append(len(calls))
            if len(calls) > 2 or scenario == "error":
                return self.send_error(400, "Synthetic failure")
            if len(calls) == 1 and scenario != "no_diff":
                item = {
                    "type": "function_call",
                    "id": "fc_lab",
                    "name": "exec_command",
                    "call_id": "call_lab",
                    "arguments": json.dumps({"cmd": command, "login": False}),
                }
            else:
                if len(calls) == 2:
                    completed_tool.set()
                    if spec.get("slow") and closing.wait(8):
                        return
                item = {
                    "type": "message",
                    "id": "msg_lab",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": "Fixture complete."}],
                }
            rid = "resp_lab" + str(len(calls))
            events = [
                {"type": "response.created", "response": {"id": rid}},
                {"type": "response.output_item.done", "output_index": 0, "item": item},
                {
                    "type": "response.completed",
                    "response": {
                        "id": rid,
                        "usage": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
                    },
                },
            ]
            data = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    with LoopbackServer(Handler) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}{path}", marker, calls, completed_tool
        finally:
            closing.set()
            server.shutdown()
            thread.join()


def signal_group(proc, sig):
    try:
        os.killpg(proc.pid, sig)
    except ProcessLookupError:
        return False
    except OSError as exc:
        raise ExitUnconfirmed("不能确认进程组状态，已禁止丢弃。") from exc
    return True


def stop_process(proc):
    for sig, timeout in ((signal.SIGTERM, 0.55), (signal.SIGKILL, 0.5)):
        deadline = time.monotonic() + timeout
        signal_group(proc, sig)
        while True:
            # Reap the leader, then wait for the entire group, even if its pipes closed.
            if proc.poll() is not None and not signal_group(proc, 0):
                return
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(0.01, remaining))
    raise ExitUnconfirmed("无法确认进程组已退出，已禁止丢弃。")


def run_cli(args, task, env, prompt, cancel, completed_tool, progress, *, validate=None, timeout=20):
    if cancel.is_set():
        raise Cancelled()
    proc = subprocess.Popen(
        args,
        cwd=task,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
        text=True,
    )
    try:
        deadline = time.monotonic() + timeout
        pending = prompt
        while True:
            if cancel.is_set():
                raise Cancelled()
            if time.monotonic() >= deadline:
                raise LabError("CLI 超时，已停止本次实验，不会自动重派。")
            if completed_tool.is_set() and progress is not None:
                progress()
                progress = None
            try:
                stdout, stderr = proc.communicate(pending, timeout=0.04)
                if completed_tool.is_set() and progress is not None:
                    progress()
                if validate is not None:
                    return validate(proc.returncode, stdout, stderr)
                return verify_turn(proc.returncode, stdout)
            except subprocess.TimeoutExpired:
                pending = None
    finally:
        # Popen.__exit__ waits indefinitely, including after an unconfirmed stop.
        try:
            if proc.poll() is None or signal_group(proc, 0):
                stop_process(proc)
        finally:
            for pipe in (proc.stdin, proc.stdout, proc.stderr):
                with contextlib.suppress(OSError):
                    pipe.close()


@contextlib.contextmanager
def cli_home():
    home = Path(tempfile.mkdtemp(prefix="charades-cli-")).resolve()
    keep = False
    try:
        yield home
    except ExitUnconfirmed:
        # An unconfirmed CLI may still be using HOME as well as its worktree.
        keep = True
        raise
    finally:
        if not keep:
            shutil.rmtree(home)


def codex_turn(task, spec, scenario="normal", *, cancel=None, progress=None):
    executable = find_codex()
    if not executable:
        raise LabError("未找到 Codex CLI，未调用模型。")
    cancel = cancel or threading.Event()
    with cli_home() as home, scripted_model(spec, scenario) as fixture:
        url, prompt, calls, completed_tool = fixture
        (home / "tmp").mkdir()
        env = environment(home)
        env.update(CODEX_HOME=str(home), TMPDIR=str(home / "tmp"), XDG_CONFIG_HOME=str(home))
        (home / "config.toml").write_text(f"""
model = "gpt-5.4"
model_provider = "fixture"
approval_policy = "never"
check_for_update_on_startup = false
chatgpt_base_url = "{url}/backend-api/"
[model_providers.fixture]
name = "CharADEs local fixture"
base_url = "{url}"
wire_api = "responses"
requires_openai_auth = false
request_max_retries = 0
stream_max_retries = 0
[analytics]
enabled = false
[feedback]
enabled = false
""")
        args = [
            executable,
            "--ask-for-approval",
            "never",
            "exec",
            "--json",
            "--ephemeral",
            "--sandbox",
            "workspace-write",
            "--web-search",
            "disabled",
            "--no-subagents",
            "--no-read-memories",
            "-C",
            str(task),
            "-",
        ]
        usage = run_cli(args, task, env, prompt, cancel, completed_tool, progress)
        if len(calls) != 2:
            raise LabError("模拟服务未收到完整的工具调用和回执。")
        return usage


def verify_turn(returncode, output):
    """Fail closed on partial streams, provider errors, or failed commands."""
    if returncode:
        raise LabError("Codex CLI 运行失败。请核对本机 CLI 版本及实验配置。")
    try:
        events = [json.loads(line) for line in output.splitlines()]
        types = [e["type"] for e in events]
        if (
            not events
            or types[-1] != "turn.completed"
            or types.count("turn.completed") != 1
            or types.count("turn.started") != 1
            or "turn.failed" in types
            or "error" in types
        ):
            raise LabError("Codex 没有返回完整的成功回执。")
        commands = []
        for index, e in enumerate(events):
            if e["type"] != "item.completed":
                continue
            item = e["item"]
            if item["type"] == "error" and item.get("severity") != "warning":
                raise LabError("CLI 返回了错误事件。")
            if item["type"] == "command_execution":
                if index < types.index("turn.started"):
                    raise LabError("子命令回执早于本轮开始。")
                commands.append(item)
        if not commands:
            raise LabError("CLI 报告结束，但没有执行命令。")
        if any(
            c["status"] != "completed" or type(c["exit_code"]) is not int or c["exit_code"] != 0
            for c in commands
        ):
            raise LabError("CLI 报告结束，但子命令失败。")
        usage = events[-1].get("usage")
        keys = ("input_tokens", "output_tokens")
        if isinstance(usage, dict) and all(type(usage.get(k)) is int and usage[k] >= 0 for k in keys):
            return {k: usage[k] for k in keys}
        return None
    except (ValueError, TypeError, KeyError) as exc:
        raise LabError("无法验证 Codex 事件，停止本次实验。") from exc
