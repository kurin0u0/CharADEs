"""Opt-in Vite preview for a bounded set of tracked React modules."""

import json
import os
import re
import selectors
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from execution import Execution
from project_git import LIMIT, checked, require, source_text
from provider import (
    Cancelled,
    ExitUnconfirmed,
    environment,
    run_cli,
    signal_group,
    stop_process,
)
from route_observer import RouteObserver

RUNNER = Path(__file__).resolve().parent / "vite" / "runner.mjs"
MAX_BYTES = 8 * 1024 * 1024
START_TIMEOUT = 8
PUBLISH_TIMEOUT = 1.5
LOOPBACK = rb"http://127\.0\.0\.1:([1-9][0-9]{0,4})"


@checked
def check_runtime(*, stack=False):
    node = shutil.which("node", path=os.defpath + ":/opt/homebrew/bin:/usr/local/bin")
    require(node, "Vite 预览需要 Node.js。")
    for package in ("vite", "@vitejs/plugin-react", "react", "react-dom"):
        require(
            (RUNNER.parent / "node_modules" / package / "package.json").is_file(),
            "请先在 tools/charades-lab 运行 npm ci --prefix vite --ignore-scripts。",
        )
    if stack:
        version = subprocess.check_output(
            [node, "--version"], env=environment(Path(os.devnull)), timeout=5
        )
        major = re.match(rb"v([0-9]+)\.", version)
        require(major and int(major[1]) >= 24, "全栈预览需要 Node.js 24 或更新版本。")
    return node


@checked
def configure(project, directory, *, stack=False, api_entry="", discovered=False):
    """Narrow the existing Git allowlist before exposing any choices to the UI."""
    require(
        isinstance(directory, str)
        and (
            directory == "."
            or re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*(/[a-zA-Z0-9_][a-zA-Z0-9_.-]*)*", directory)
        )
        and not project.symlinks,
        "请使用无软链接的仓库和规范的 Vite 应用相对路径。",
    )
    prefix = "" if directory == "." else directory + "/"
    entry = prefix + "index.html"
    files = [
        name
        for name in project.files
        if name.startswith(prefix + "src/")
        and name.endswith((".js", ".jsx", ".ts", ".tsx", ".css"))
        and " " not in name
    ]
    require(
        entry in project.files and 1 <= len(files) <= 500,
        "Vite 需要已跟踪的 index.html 和 1–500 个 src 源文件。",
    )
    local = tuple(name.removeprefix(prefix) for name in (entry, *files))
    _validate_sources(project.root / directory, local, {})
    if api_entry:
        require(
            stack and api_entry in project.files and api_entry not in files,
            "请指定已跟踪且独立于前端的 API 入口。",
        )
    project.vite = directory
    project.vite_files = local
    project.files = files
    if stack:
        from project_stack import configure_stack

        configure_stack(project, api_entry=api_entry, discovered=discovered)
        if api_entry:
            project.files.append(api_entry)


def _validate_sources(root, files, edits):
    total = 0
    for name in files:
        path = root / name
        require(path.resolve(strict=True) == path and path.is_file())
        if name in edits:
            data = edits[name].encode()
        else:
            with path.open("rb") as handle:
                data = handle.read(LIMIT + 1)
        source_text(data)
        total += len(data)
        require(total <= MAX_BYTES, "Vite 应用源码超过 8 MiB。")


def _line(data):
    return json.dumps(data, ensure_ascii=False) + "\n"


def _options(code, out, _err):
    message = "无法加载可信项目配置。请检查 Node 24、依赖和 Vite 配置支持范围。"
    require(code == 0 and len(out) <= 16385, message)
    options = json.loads(out)
    require(isinstance(options, dict) and set(options) == {"alias", "define", "include"}, message)
    return options


def _check_result(code, out, _err):
    require(code == 0 and out == "ok\n", "Vite 编译检查失败，请核对语法、模块和预装工具链。")


def _exchange(proc, payload, timeout, cancel=None):
    """Bound both sides of the persistent pipe, even for a full 4-file replacement."""
    deadline = time.monotonic() + timeout
    pending = memoryview(_line(payload).encode())
    reply = bytearray()
    with selectors.DefaultSelector() as events:
        events.register(proc.stdin, selectors.EVENT_WRITE)
        events.register(proc.stdout, selectors.EVENT_READ)
        while True:
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            remaining = deadline - time.monotonic()
            require(remaining > 0, "等待 Vite 响应超时。")
            for key, _ in events.select(min(remaining, 0.05)):
                try:
                    if key.fileobj is proc.stdin:
                        write = cancel.write if isinstance(cancel, Execution) else os.write
                        sent = write(key.fd, pending)
                        if sent is None:
                            raise Cancelled()
                        pending = pending[sent:]
                        if not pending:
                            events.unregister(proc.stdin)
                    else:
                        chunk = os.read(key.fd, 128)
                        require(
                            chunk and not pending and len(reply) + len(chunk) <= 128, "Vite 回执异常。"
                        )
                        reply.extend(chunk)
                        if b"\n" in reply:
                            return bytes(reply)
                except BlockingIOError:
                    continue


class Vite:
    def __init__(self, task, origin, *, dialogue=False):
        match = re.fullmatch(LOOPBACK, origin.encode())
        require(match and int(match[1]) <= 65535, "控制台地址无效。")
        self.task = task
        self.origin = origin
        self.dialogue = dialogue
        self.root = task.path / task.project.vite
        self.proc = self.home = self.pending = None
        self._launch = None
        self.address = ""
        self.published = False
        self.stack = getattr(task.project, "stack", None)
        self.api_entry = getattr(self.stack, "api_entry", "")
        self.observer = RouteObserver(getattr(task.project, "discovery", {}).get("routes", []))
        self.staged = False
        self.options = None
        self.uncertain = False
        self.exit_unconfirmed = False

    @property
    def running(self):
        proc = self.proc
        return proc is not None and proc.poll() is None

    @property
    def url(self):
        return self.address if self.published and self.running else ""

    @checked
    def prepare(self, changes, cancel):
        require(not self.staged, "上一轮的 API 尚未发布。")
        self.pending = None
        if cancel.is_set():
            raise Cancelled()
        require(self.task.can_discard, "任务已冻结。")
        require(not self.published or self.running, "Vite 已退出，请检查任务。")
        require(isinstance(changes, dict) and changes and changes.keys() <= set(self.task.files))
        require(self.root.resolve(strict=True) == self.root)
        files = self.task.project.vite_files
        edits = {}
        for name, text in changes.items():
            if name == self.api_entry:
                require(isinstance(text, str))
                source_text(text.encode())
                continue
            local = (self.task.path / name).relative_to(self.root).as_posix()
            require(local in files and local.startswith("src/") and isinstance(text, str))
            edits[local] = text
        _validate_sources(self.root, files, edits)
        payload = {"files": files, "changes": edits, "origin": self.origin}
        if self.dialogue:
            payload["dialogue"] = True
        args = [check_runtime(), str(RUNNER)]
        # Keep compiler scratch files out of both Git trees and the serving process's cache.
        temp = Path(tempfile.mkdtemp(dir=self.task.project.worktrees))
        try:
            if self.stack:
                self.task.link_stack()
                deps = str(self.stack.deps)
                if self.stack.workspace:
                    # Workspace projects keep their own proxy, plugins and scripts disabled.
                    include = ["hono/client"] if "hono" in self.stack.packages else []
                    self.options = {"alias": [], "define": {}, "include": include}
                if self.options is None:
                    self.options = run_cli(
                        [args[0], str(RUNNER.with_name("stack_config.mjs"))],
                        self.root,
                        environment(temp),
                        _line({"packages": self.stack.packages, "deps": deps}),
                        cancel,
                        threading.Event(),
                        None,
                        validate=_options,
                        timeout=START_TIMEOUT,
                    )
                    self.task.current()
                payload["stack"] = {**self.options, "deps": deps}
                if self.api_entry:
                    nested = self.stack.nested_deps
                    payload["stack"]["edit"] = {
                        "entry": str(self.task.path / self.api_entry),
                        "source": changes.get(
                            self.api_entry, self.task.expected[self.api_entry].decode()
                        ),
                        "nestedDeps": str(nested) if nested else None,
                        "workspace": self.stack.workspace,
                    }
            run_cli(
                [*args, "check"],
                self.root,
                environment(temp),
                _line(payload),
                cancel,
                threading.Event(),
                None,
                validate=_check_result,
                timeout=START_TIMEOUT,
            )
        except ExitUnconfirmed:
            self.task.can_discard = False
            self.uncertain = True
            temp = None  # A process may still be using its cache.
            raise
        finally:
            if temp is not None:
                shutil.rmtree(temp)
        if cancel.is_set():
            raise Cancelled()
        if self.proc is None:
            require(not self.published, "Vite 已退出，请检查任务。")
            self._start(args, payload, cancel)
        elif self.api_entry in changes:
            # Drain this bounded reply even on stop. A subsequent abort must consume its own ack.
            reply = self._control({"stageApi": changes[self.api_entry]}, (b"staged\n", b"rejected\n"))
            require(reply == b"staged\n", "API 启动失败或仍有请求在处理，保留上次预览。")
            self.staged = True
        require(self.running, "Vite 已退出，请检查任务。")
        self.pending = (changes.copy(), edits)

    def _control(self, message, valid):
        try:
            reply = _exchange(self.proc, message, START_TIMEOUT)
            require(reply in valid, "后端切换回执异常。")
            return reply
        except Exception:
            self.task.can_discard = False
            self.close()
            raise

    def abort_pending(self):
        self.pending = None
        if self.staged:
            self._control({"abortApi": True}, (b"ok\n",))
            self.staged = False

    def _start(self, args, payload, cancel):
        if isinstance(cancel, Execution):
            if not cancel.begin("vite_serve"):
                raise Cancelled()
            self._launch = cancel
        attempted = False
        try:
            self.home = Path(tempfile.mkdtemp(dir=self.task.project.worktrees))
            with self.observer.channel(payload) as fds:
                attempted = True
                proc = self.proc = subprocess.Popen(
                    [*args, "serve"],
                    cwd=self.root,
                    env=environment(self.home),
                    start_new_session=True,
                    pass_fds=fds,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    bufsize=0,
                )
            os.set_blocking(proc.stdin.fileno(), False)
            os.set_blocking(proc.stdout.fileno(), False)
            line = _exchange(proc, payload, START_TIMEOUT, cancel)
            match = re.fullmatch(LOOPBACK + rb"/[0-9a-f]{32}/\n", line)
            require(
                match and int(match[1]) <= 65535 and not line.startswith(self.origin.encode() + b"/"),
                "Vite 预览地址无效。",
            )
            self.address = line.decode().strip()
        except Exception as exc:
            if self._launch is not None and self.proc is None:
                if attempted and not isinstance(exc, OSError):
                    # Popen was entered, but no handle came back to prove group exit.
                    self._freeze_launch()
                    self.observer.close()
                    raise ExitUnconfirmed("无法确认 Vite 启动结果，请保留现场。") from exc
                self._launch.not_started("vite_serve")
                self._launch = None
            self.close()
            raise

    @checked
    def publish(self, written):
        """Only acknowledge the exact snapshot written by Task.apply."""
        try:
            require(self.running and self.pending, "Vite 未准备好。")
            expected, edits = self.pending
            require(written == expected, "写入文件与 Vite 编译检查不一致。")
            for name, text in expected.items():
                path = self.task.path / name
                require(path.resolve(strict=True) == path and path.read_bytes() == text.encode())
            request = {"changes": edits}
            if self.staged:
                request["publishApi"] = True
            reply = _exchange(self.proc, request, PUBLISH_TIMEOUT)
            require(reply == b"ok\n" and self.running, "Vite 发布未确认。")
            self.staged = False
            self.published = True
            self.observer.published()
            self.pending = None
            if self._launch is not None:
                # This service now belongs to the published preview and remains live.
                self._launch.transfer_preview()
                self._launch = None
        except Exception:
            self.task.can_discard = False
            self.close()
            raise

    def _freeze_launch(self):
        # Only the untransferred first server belongs to this execution.
        self.exit_unconfirmed = True
        self.task.can_discard = False
        self._launch.finish("vite_serve", confirmed=False)

    @checked
    def close(self):
        if self.exit_unconfirmed:
            raise ExitUnconfirmed("无法确认 Vite 退出，请保留现场。")
        self.observer.close()
        self.staged = False
        self.pending = None
        self.address = ""
        proc = self.proc
        if proc is not None:
            try:
                if proc.poll() is None or signal_group(proc, 0):
                    stop_process(proc, execution=self._launch, name="vite_serve")
            except ExitUnconfirmed:
                if self._launch is not None:
                    self._freeze_launch()
                else:
                    self.task.can_discard = False
                raise
            proc.stdin.close()
            proc.stdout.close()
            self.proc = None
        if self._launch is not None:
            self._launch.finish("vite_serve")
            self._launch = None
        if self.home is not None:
            shutil.rmtree(self.home)
            self.home = None
        if self.stack and not self.uncertain:
            self.task.unlink_stack()
