"""Repeatable, read-only Google Chrome trial. No user project, Git or coding provider."""

import fcntl
import http.client
import os
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import closing, contextmanager, suppress
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import realtime
from project_server import VisualHandler
from project_vite import Vite, check_runtime
from provider import LabError
from realtime_local import local_model
from serve import LocalServer
from speech_server import load_decoder

SAMPLE = Path(__file__).resolve().parent / "recall_sample"
FILES = ("index.html", "src/main.jsx", "src/style.css")
IDLE = 3600


class Trial:
    """Only the stable preview snapshot interface needed by Room. No project actions."""

    phase = "PREVIEW_ALIGN"
    revision = iteration = 1
    realtime = "local"
    vite = "."
    keep = lost = False

    def __init__(self, root):
        self.lock = threading.RLock()
        # Serialize only grants and explicit reopen requests. Stop and cancel
        # do not contend with Launch Services or a model request.
        self.activation = threading.Lock()
        self.closing = threading.Event()
        self.runtime = None
        # Vite's private cache must be outside the served root. The runner
        # permits optimized modules only under its own @fs cache prefix.
        self.task = SimpleNamespace(
            path=root, files=FILES, can_discard=True,
            project=SimpleNamespace(vite=self.vite, vite_files=FILES, worktrees=root.parent),
        )

    def state(self):
        url = self.runtime.url
        return {
            "recall_trial": True, "phase": self.phase, "revision": self.revision,
            "iteration": self.iteration, "vite": self.vite, "realtime": self.realtime,
            "dev_url": url, "dev_pending": not url, "decoding": False, "milestone": "ready",
            "files": [], "selected": [], "actions": [], "branch": "", "worktree": "",
        }


class TrialRoom(realtime.Room):
    def open(self, revision, provider, *, recall=False, audio_only=False, hands_free=False):
        if not recall or audio_only or hands_free:
            raise LabError("仅支持只读回看。")
        with self.lab.activation:
            return super().open(revision, provider, recall=True)


class TrialHandler(VisualHandler):
    def do_POST(self):
        if self.path not in {"/realtime/open", "/realtime/turn", "/realtime/cancel", "/realtime/close"}:
            return self.reply(403, {"error": "本次试用仅允许只读回看。"})
        return super().do_POST()

    def reply(self, code, *args, **kwargs):
        if self.path == "/realtime/open" and code == 200:
            self.server.touched = time.monotonic()
        return super().reply(code, *args, **kwargs)


def ready(server):
    for url in (server.origin + "/", server.lab.runtime.url):
        target = urlsplit(url)
        if target.scheme != "http" or target.hostname != "127.0.0.1" or not target.port:
            raise LabError("本机预览地址无效。")
        with closing(http.client.HTTPConnection("127.0.0.1", target.port, timeout=4)) as client:
            client.request("GET", target.path)
            with client.getresponse() as response:
                if response.status != 200 or b"<!doctype html>" not in response.read(65536).lower():
                    raise LabError("预览尚未就绪，请重新启动 Recall.command。")


@contextmanager
def preview(decode, model):
    with tempfile.TemporaryDirectory(prefix="charades-recall-") as tmp:
        root = Path(tmp).resolve() / "app"
        (root / "src").mkdir(parents=True)
        for name in FILES:
            source = SAMPLE / name
            if source.resolve(strict=True) != source:
                raise LabError("请检查随附的预览样例。")
            (root / name).write_bytes(source.read_bytes())
        lab = Trial(root)
        decoder_lock = threading.Lock()

        def recognize(pcm):
            with decoder_lock:
                return decode(pcm)

        with LocalServer(lab, TrialHandler) as server:
            server.touch_on_state = False
            server.room = TrialRoom(lab, recognize, model)
            runtime = lab.runtime = Vite(lab.task, server.origin)
            with closing(runtime):
                # The bundled sample is already on disk. Never stage or approve an edit.
                snapshot = {"src/main.jsx": (root / "src/main.jsx").read_text(encoding="utf-8")}
                runtime.prepare(snapshot, lab.closing)
                runtime.publish(snapshot)
                worker = threading.Thread(target=server.serve_forever, args=(0.1,))
                worker.start()
                try:
                    ready(server)
                    yield server
                finally:
                    lab.closing.set()
                    server.room.close()
                    server.shutdown()
                    worker.join()


def chrome(server):
    try:
        subprocess.run(
            ["/usr/bin/open", "-b", "com.google.Chrome", server.origin + "/"],
            check=True, timeout=5, stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        raise LabError("无法打开 Google Chrome。请检查安装后重新双击 Recall.command。") from None


def expired(server, now):
    return now - server.touched >= IDLE


def notify(path):
    """Only the owner opens a URL. Other invocations never receive or persist one."""
    with socket.socket(socket.AF_UNIX) as client:
        # Two local health checks and a bounded Launch Services request.
        client.settimeout(15)
        try:
            client.connect(str(path))
            return client.recv(1)
        except (FileNotFoundError, ConnectionRefusedError, ConnectionResetError):
            return b""


@contextmanager
def instance(directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / "reopen.sock"
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise LabError("请检查回看目录，仅允许当前用户访问。")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            result = notify(path)
            if result == b"A":
                print("回看正在使用，请返回原 Chrome 标签页。")
            elif result == b"O":
                print("已请 Google Chrome 重新打开本次试用。")
            elif result == b"E":
                raise LabError("未能重开预览。请再双击一次，若仍失败，在原窗口按 Ctrl+C 后再启动。") from None
            else:
                print("已有窗口正在准备或退出，请看原窗口，必要时稍后再双击。")
            yield None
            return
        # The directory lock survives socket cleanup. Never unlink an unrelated file.
        with suppress(FileNotFoundError):
            stale = path.lstat()
            if not stat.S_ISSOCK(stale.st_mode) or stale.st_uid != os.getuid():
                raise LabError("回看目录遇到未知文件，已保留。请检查后重试。")
            path.unlink()
        yield path
    finally:
        os.close(fd)


def reopen(server):
    with server.lab.activation:
        with server.room.lock:
            if server.room.sid:
                return b"A"
        try:
            ready(server)
            chrome(server)
        except (LabError, OSError, ValueError, http.client.HTTPException):
            # A failed probe must not tear down the original instance. The
            # service loop independently checks process liveness and expiry.
            return b"E"
        server.touched = time.monotonic()
        return b"O"


def serve(server, path, stop):
    if stop.is_set():
        return
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(path))
        bound = path.lstat()
        try:
            chrome(server)
            server.touched = time.monotonic()
            listener.listen(2)
            listener.settimeout(0.25)
            print("只读回看已就绪，已请求 Google Chrome 打开", server.origin + "/")
            print("请保留本窗口。Ctrl+C 停止，空闲 60 分钟自动退出，随时可再双击 Recall.command。")
            while not stop.is_set() and not expired(server, time.monotonic()):
                if not server.lab.runtime.running or not server.room.model.running():
                    raise LabError("预览已停止，请重新双击 Recall.command。")
                try:
                    client, _ = listener.accept()
                except TimeoutError:
                    continue
                with client:
                    if stop.is_set() or expired(server, time.monotonic()):
                        break
                    answer = reopen(server)
                    with suppress(OSError):
                        client.sendall(answer)
        finally:
            with suppress(FileNotFoundError):
                current = path.lstat()
                if stat.S_ISSOCK(current.st_mode) and os.path.samestat(bound, current):
                    path.unlink()


def main(argv):
    if argv:
        print("Recall.command 不接受参数。", file=sys.stderr)
        return 2
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    stage = "启动目录"
    try:
        with instance(Path.home() / "Library/Application Support/CharADEs/Recall") as path:
            if path is None:
                return 0
            stage = "Node.js 和 Vite"
            check_runtime()
            stage = "本机 SenseVoice"
            print("正在载入本机语音模型…")
            decode = load_decoder()
            if stop.is_set():
                return 0
            stage = "本机 Qwen3-VL"
            print("正在准备本机视觉模型…")
            with local_model() as model:
                if not stop.is_set():
                    stage = "React 预览"
                    print("正在启动只读 React 预览…")
                    with preview(decode, model) as server:
                        serve(server, path, stop)
        print("已停止。下次双击 Recall.command 即可重新打开。")
        return 0
    except LabError as exc:
        print(f"{stage} · {exc}", file=sys.stderr)
    except (OSError, ValueError, RuntimeError, ImportError, http.client.HTTPException):
        print(f"{stage}未就绪，请按本目录 README 检查依赖后重试。", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
