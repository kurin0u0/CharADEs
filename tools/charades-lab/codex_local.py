"""One isolated coding turn. No subscription environment, shared endpoint, or retry."""

import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, suppress
from pathlib import Path

from codex_isolation import CODEX, MODEL, RELAY, ROOT, SERVER, clean_env, command, listener
from codex_relay import strict_json
from provider import Cancelled, ExitUnconfirmed, LabError, run_cli, stop_process
from realtime_local import _Unix
from spoken import DISABLED, json_receipt

LOCAL_DISABLED = DISABLED + (
    "view_image", "goals", "image_generation", "defer_async_user_messaging", "code_mode_host",
    "multi_agent", "collaboration_modes", "unbounded_connection_retries", "system_proxy_fallback",
    "incremental_tools", "incremental_tools_legacy",
)


def _get(path, route, timeout):
    with closing(_Unix(str(path), timeout)) as conn:
        conn.request("GET", route)
        with conn.getresponse() as res:
            if res.status == 200:
                return json.loads(res.read(128 * 1024))


def _config(home, port, key, schema):
    (home / "schema.json").write_text(json.dumps(schema))
    instructions = (
        "Edit only the user-supplied synthetic source. Do not call tools. "
        "Respond with a single JSON object matching the output schema."
    )
    # Unknown model metadata adds an error item to CLI JSONL. Supply the real
    # local capabilities rather than filtering events before receipt validation.
    catalog = home / "models.json"
    catalog.write_text(json.dumps({"models": [{
        "slug": "charades-local", "display_name": MODEL, "description": "Offline text edits",
        "supported_reasoning_levels": [], "shell_type": "disabled", "visibility": "list",
        "supported_in_api": True, "priority": 1, "base_instructions": instructions,
        "supports_reasoning_summaries": False, "support_verbosity": False,
        "truncation_policy": {"mode": "tokens", "limit": 4096},
        "supports_parallel_tool_calls": False, "context_window": 16384,
        "experimental_supported_tools": [], "input_modalities": ["text"],
    }]}))
    (home / "config.toml").write_text(f"""
model = "charades-local"
model_provider = "local_trial"
model_catalog_json = {json.dumps(str(catalog))}
mcp_servers = {{}}
approval_policy = "never"
check_for_update_on_startup = false
chatgpt_base_url = "http://127.0.0.1:{port}/disabled/"
[model_providers.local_trial]
name = "Local trial"
base_url = "http://127.0.0.1:{port}/v1"
wire_api = "responses"
http_headers = {{ "X-Charades" = "{key}" }}
requires_openai_auth = false
request_max_retries = 0
stream_max_retries = 0
[analytics]
enabled = false
[feedback]
enabled = false
""")


class LocalCall:
    """The project worker owns both process groups and the single control reader."""

    def __init__(self, execution):
        self.execution = execution
        self.groups = {}
        self.reader = None
        self.request = self.status = self.path = None
        self.ready = threading.Event()
        self.delta = threading.Event()
        self.delta_ns = self.active_after_ns = None
        self.ended = False
        self.cold_ms = None
        self.done = threading.Event()

    def active(self):
        # Only one slot, one accepted request and one process for this invocation.
        if not self.path or not self.request:
            return False
        try:
            slots = _get(self.path, "/slots", 0.15)
            return len(slots) == 1 and slots[0]["is_processing"] is True
        except Exception:
            return False

    def _launch(self, name, home, port, *args, **pipes):
        if not self.execution.begin(name):
            raise Cancelled()
        try:
            proc = subprocess.Popen(
                command(name, home, port, self.path, *args), cwd=home, env=clean_env(home),
                start_new_session=True, stderr=subprocess.DEVNULL, **pipes,
            )
        except OSError:
            self.execution.not_started(name)
            raise
        except Exception:
            self.execution.finish(name, confirmed=False)
            raise
        self.groups[name] = proc
        return proc

    def _start_model(self, home, port):
        start = time.monotonic()
        model = self._launch(
            "model", home, port, SERVER, "--host", self.path, "--offline", "--no-ui",
            "--no-agent", "--no-cache-prompt", "--no-chat-input-special", "--cache-ram", "0",
            "--no-warmup", "--log-disable", "-ngl", "0", "-np", "1", "-c", "16384",
            "-m", ROOT / MODEL, "--alias", "charades-local", "--temp", "0", "--seed", "10",
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        )
        while time.monotonic() - start < 45 and model.poll() is None:
            if self.execution.wait(0.05):
                raise Cancelled()
            try:
                if _get(self.path, "/health", 0.25) == {"status": "ok"}:
                    self.cold_ms = round((time.monotonic() - start) * 1000)
                    return
            except (FileNotFoundError, ConnectionRefusedError, TimeoutError):
                pass
        raise LabError("本轮独占模型未就绪。")

    def _consume(self, relay):
        try:
            for line in iter(lambda: relay.stdout.readline(16384), b""):
                tag, value = strict_json(line)
                if tag == "ready":
                    self.ready.set()
                elif tag == "admit" and self.request is None:
                    self.request = self.execution.request()
                    if self.request is None or self.execution.write(relay.stdin.fileno(), b"1") != 1:
                        return
                elif tag == "status":
                    self.status = value
                elif tag == "frame" and self.request:
                    raw = "[DONE]" if value == "[DONE]" else json.dumps(value)
                    self.request.feed(b"data: " + raw.encode() + b"\n\n")
                    if self.request.error == "invalid_stream":
                        return
                    if (isinstance(value, dict) and value["type"] == "response.output_text.delta"
                            and not self.delta.is_set()):
                        self.delta_ns = time.monotonic_ns()
                        self.delta.set()
                elif tag == "end" and self.request:
                    self.request.close()
                    self.ended = self.request.successful
                else:
                    break
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            pass
        finally:
            relay.stdin.close()

    def _start_relay(self, home, sock, key):
        relay = self._launch(
            "relay", home, sock.getsockname()[1], sys.executable, "-I", "-S", "-B", RELAY,
            str(sock.fileno()), self.path, pass_fds=(sock.fileno(),),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0,
        )
        relay.stdin.write(key.encode() + b"\n")
        self.reader = threading.Thread(target=self._consume, args=(relay,), daemon=True)
        self.reader.start()
        deadline = time.monotonic() + 4
        while not self.ready.wait(0.02):
            if self.execution.is_set():
                raise Cancelled()
            if relay.poll() is not None or time.monotonic() > deadline:
                raise LabError("隔离转发器未就绪。")

    def _supervise(self):
        # The CLI might still be draining output or ignoring TERM. Its exit
        # is never the signal that authorizes us to stop the upstream model.
        confirmed = False
        try:
            while not self.done.wait(0.01) and not self.execution.is_set():
                pass
            self._retire()
            confirmed = True
        except (ExitUnconfirmed, OSError, RuntimeError):
            pass
        finally:
            self.execution.finish("supervisor", confirmed=confirmed)

    def _retire(self):
        e = self.execution
        if e.is_set() and self.active():
            self.active_after_ns = time.monotonic_ns()
        # A stuck relay must not consume the model's grace period (or vice versa).
        with ThreadPoolExecutor(max_workers=2) as pool:
            pending = [pool.submit(self._stop_group, name, proc) for name, proc in self.groups.items()]
            for job in pending:
                with suppress(ExitUnconfirmed):
                    job.result()
        if any(not e.resources[name]["confirmed"] for name in self.groups):
            raise ExitUnconfirmed("本轮推理资源无法确认已退出。")

    def _stop_group(self, name, proc):
        try:
            self._close_group(name, proc)
        except (ExitUnconfirmed, OSError, RuntimeError):
            self.execution.finish(name, confirmed=False)
            raise

    def _close_group(self, name, proc):
        e = self.execution
        if name == "relay" and not e.is_set():
            with suppress(subprocess.TimeoutExpired):
                proc.wait(timeout=0.2)
        stop_process(proc, execution=e, name=name)
        if name == "relay":
            if self.reader and self.reader.ident is not None:
                self.reader.join(0.25)
                if self.reader.is_alive():
                    e.finish(name, confirmed=False, timed_out=True)
                    return
            proc.stdout.close()
            proc.stdin.close()
            if self.request and not self.ended:
                self.request.close(complete=False)
        e.finish(name)

    def run(self, prompt, schema):
        root = Path(tempfile.mkdtemp(prefix="charades-call-", dir="/private/tmp"))
        cli, relay, model = (root / name for name in ("cli", "relay", "model"))
        self.path = model / "q.sock"
        key = secrets.token_hex(24)
        supervisor = None
        try:
            for home in (cli, relay, model):
                home.mkdir(mode=0o700)
            with listener() as sock:
                port = sock.getsockname()[1]
                _config(cli, port, key, schema)
                self._start_model(model, port)
                self._start_relay(relay, sock, key)
            args = command(
                "cli", cli, port, self.path, CODEX, "--ask-for-approval", "never",
                "exec", "--json", "--ephemeral", "--no-read-memories", "--no-subagents",
                "--web-search", "disabled", "--sandbox", "read-only",
                *(v for feature in LOCAL_DISABLED for v in ("--disable", feature)),
                "--skip-git-repo-check", "--output-schema", cli / "schema.json", "-",
            )
            if not self.execution.begin("supervisor"):
                raise Cancelled()
            supervisor = threading.Thread(target=self._supervise, daemon=True)
            supervisor.start()
            result = run_cli(args, cli, clean_env(cli), prompt, self.execution,
                             threading.Event(), None, validate=json_receipt, timeout=90)
        finally:
            self.done.set()
            if supervisor is None or supervisor.ident is None:
                self._retire()
            else:
                supervisor.join(3)
                if supervisor.is_alive():
                    self.execution.finish("supervisor", confirmed=False, timed_out=True)
                    raise ExitUnconfirmed("本轮清退超时。")
                if not self.execution.resources["supervisor"]["confirmed"]:
                    raise ExitUnconfirmed("本轮推理资源无法确认已退出。")
            if not self.execution.uncertain:
                shutil.rmtree(root)
        if not self.ended:
            raise LabError("隔离调用未正常结束。")
        return result
