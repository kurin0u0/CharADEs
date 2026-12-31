"""Local CLI lifecycle and scripted loopback Responses fixture."""

import contextlib
import json
import os
import secrets
import selectors
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer

from execution import Execution, failed_item, parse_event, valid_tokens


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


def stop_process(proc, *, execution=None, name="cli", drain=None):
    """Retire a process group. The owner records finish() after reaping and verification."""
    if execution is not None and not execution.pending(name):
        raise ExitUnconfirmed("本轮进程已结算，不再尝试清退。")
    try:
        _stop_group(proc, execution, name, drain)
    except (ExitUnconfirmed, OSError) as exc:
        # Losing visibility is final even if an outer finally sees a later exit.
        if execution is not None:
            execution.finish(name, confirmed=False)
        if isinstance(exc, ExitUnconfirmed):
            raise
        raise ExitUnconfirmed("无法核对进程组，已禁止丢弃。") from exc


def _stop_group(proc, execution, name, drain):
    for sig, timeout in ((signal.SIGTERM, 0.55), (signal.SIGKILL, 0.5)):
        # On macOS even a zero signal can return EPERM for a zombie leader.
        if proc.poll() is not None and not signal_group(proc, 0):
            return
        deadline = time.monotonic() + timeout
        if execution is not None:
            execution.signal(name, forced=sig == signal.SIGKILL)
        try:
            signal_group(proc, sig)
        except ExitUnconfirmed:
            # Exit may have raced the signal. Only a fresh proof of both facts is safe.
            if proc.poll() is not None and not signal_group(proc, 0):
                return
            raise
        while True:
            if drain is not None:
                with contextlib.suppress(OSError):
                    drain()
            if proc.poll() is not None and not signal_group(proc, 0):
                return
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(0.01, remaining))
    if execution is not None:
        execution.finish(name, confirmed=False, timed_out=True)
    raise ExitUnconfirmed("无法确认进程组已退出，已禁止丢弃。")


class _Pipes:
    """Drain stderr even beyond the capture limit. Never resume stdin during retirement."""

    def __init__(self, prompt, execution):
        self.execution = execution
        self.pending = memoryview(prompt.encode())
        self.out, self.err = bytearray(), bytearray()
        self.overflow = False
        self.err_truncated = False
        self.events = selectors.DefaultSelector()

    def open(self, proc):
        self.proc = proc
        for pipe in (self.proc.stdout, self.proc.stderr):
            os.set_blocking(pipe.fileno(), False)
            self.events.register(pipe, selectors.EVENT_READ)
        os.set_blocking(self.proc.stdin.fileno(), False)
        if self.pending:
            self.events.register(self.proc.stdin, selectors.EVENT_WRITE)
        else:
            self.proc.stdin.close()

    def close_input(self):
        if not self.proc.stdin.closed:
            with contextlib.suppress(KeyError):
                self.events.unregister(self.proc.stdin)
            self.proc.stdin.close()

    def pump(self, wait=0):
        # Each readiness cycle has a fixed budget, even with a noisy writer.
        for key, mode in self.events.select(wait):
            try:
                if mode == selectors.EVENT_WRITE:
                    write = self.execution.write if self.execution else os.write
                    sent = write(key.fd, self.pending[:65536])
                    if sent is None:
                        raise Cancelled()
                    self.pending = self.pending[sent:]
                    if not self.pending:
                        self.close_input()
                else:
                    data = os.read(key.fd, 65536)
                    if not data:
                        self.events.unregister(key.fileobj)
                    elif key.fileobj is self.proc.stdout:
                        if len(self.out) + len(data) > 4 * 1024 * 1024:
                            self.overflow = True
                        elif not self.overflow:
                            self.out.extend(data)
                    else:
                        self.err_truncated |= len(data) + len(self.err) > 65536
                        self.err.extend(data[:65536 - len(self.err)])
            except BlockingIOError:
                pass
            except BrokenPipeError:
                self.close_input()

    def drain(self):
        # A TERM handler may have flushed its final JSONL while its parent was exiting.
        deadline = time.monotonic() + 0.15
        while self.events.get_map() and time.monotonic() < deadline:
            self.pump(0.005)


def _role(args):
    if args[1:] == ["login", "status"]:
        return "login"
    if len(args) == 3 and str(args[1]).endswith("/vite/runner.mjs") and args[2] == "check":
        return "compile"
    if len(args) == 2 and str(args[1]).endswith("/vite/stack_config.mjs"):
        return "config"
    return "cli"


def run_cli(args, task, env, prompt, cancel, completed_tool, progress, *,
            validate=None, timeout=20, role=None):
    execution = cancel if isinstance(cancel, Execution) else None
    if role is not None and role not in ("syntax_0", "syntax_1", "syntax_2", "syntax_3"):
        raise LabError("未知的编译检查。")
    name = role or _role(args)
    pipes = _Pipes(prompt, execution)
    with pipes.events:
        if cancel.is_set() or (execution and not execution.begin(name)):
            raise Cancelled()
        try:
            proc = subprocess.Popen(
                args, cwd=task, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, start_new_session=True, bufsize=0,
            )
        except OSError:
            if execution:
                execution.not_started(name)
            raise
        except Exception:
            if execution:
                execution.finish(name, confirmed=False)
            raise
        natural = confirmed = False
        try:
            try:
                pipes.open(proc)
                deadline = time.monotonic() + timeout
                while proc.poll() is None:
                    if cancel.is_set():
                        raise Cancelled()
                    if time.monotonic() >= deadline:
                        raise LabError("CLI 超时，已停止本次实验，不会自动重派。")
                    if pipes.overflow:
                        raise LabError("CLI 输出过长，未接受本轮结果。")
                    if completed_tool.is_set() and progress is not None:
                        progress()
                        progress = None
                    pipes.pump(0.02)
                natural = proc.returncode == 0
            finally:
                pipes.close_input()
                remaining = proc.poll() is None or signal_group(proc, 0)
                if remaining:
                    natural = False
                    stop_process(proc, execution=execution, name=name, drain=pipes.pump)
                pipes.drain()
                if pipes.events.get_map():
                    raise ExitUnconfirmed("进程退出后管道仍被占用，请保留现场。")
                confirmed = True
        finally:
            for pipe in (proc.stdin, proc.stdout, proc.stderr):
                with contextlib.suppress(OSError):
                    pipe.close()
            if execution:
                execution.finish(name, confirmed=confirmed)
                if name == "cli":
                    execution.observe_cli(bytes(pipes.out), natural=(
                        natural and confirmed and not pipes.overflow
                    ))
        if remaining:
            raise LabError("CLI 退出后仍有子进程。")
        if pipes.overflow or (name == "login" and pipes.err_truncated):
            raise LabError("没有收到完整 CLI 输出。")
        if cancel.is_set():
            raise Cancelled()
        if completed_tool.is_set() and progress is not None:
            progress()
        stdout = pipes.out.decode("utf-8")
        if validate is not None:
            return validate(proc.returncode, stdout, pipes.err.decode("utf-8", "replace"))
        return verify_turn(proc.returncode, stdout)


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
        events = [parse_event(line) for line in output.splitlines()]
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
        saw_command = False
        for index, e in enumerate(events):
            if e["type"] != "item.completed":
                continue
            item = e["item"]
            if failed_item(item):
                raise LabError("CLI 返回了错误事件或子命令失败。")
            if item["type"] == "command_execution":
                if index < types.index("turn.started"):
                    raise LabError("子命令回执早于本轮开始。")
                saw_command = True
        if not saw_command:
            raise LabError("CLI 报告结束，但没有执行命令。")
        return valid_tokens(events[-1].get("usage"))
    except (ValueError, TypeError, KeyError, RecursionError) as exc:
        raise LabError("无法验证 Codex 事件，停止本次实验。") from exc
