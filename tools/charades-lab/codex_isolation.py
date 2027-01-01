"""Per-invocation macOS profiles. No network access except designated local peers."""

import json
import os
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

from provider import LabError
from setup_vision import MODEL, ROOT, RUNTIME, verify

SANDBOX = "/usr/bin/sandbox-exec"
CODEX = Path("/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex")
RELAY = Path(__file__).resolve().with_name("codex_relay.py")
SERVER = ROOT / RUNTIME / "llama-server"


def clean_env(home):
    return {
        "HOME": str(home), "CODEX_HOME": str(home), "TMPDIR": str(home),
        "XDG_CONFIG_HOME": str(home), "PATH": "/usr/bin:/bin",
        "LC_ALL": "en_US.UTF-8", "GIT_CEILING_DIRECTORIES": str(home),
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": "",
    }


def profile(role, home, port, uds):
    def arg(path):
        return json.dumps(os.fspath(path), ensure_ascii=False)

    # Only the pinned runtime and weights need to be readable by the server.
    trees = ["/System", "/usr/lib", "/usr/share", "/usr/bin", "/bin",
             "/private/var/db/dyld", Path(sys.base_prefix).resolve()]
    files = ["/", "/dev/urandom", "/dev/random", "/dev/null"]
    if role == "cli":
        files.append(CODEX)
        sockets = f'(allow network-outbound (remote tcp "localhost:{port}"))'
    elif role == "relay":
        files.append(RELAY)
        sockets = (f'(allow network-inbound (local tcp "localhost:{port}"))'
                   f'(allow network-outbound (remote unix-socket (literal {arg(uds)})))')
    elif role == "model":
        trees.append(ROOT / RUNTIME)
        files.append(ROOT / MODEL)
        sockets = f'(allow network* (local unix-socket (literal {arg(uds)})))'
    else:
        raise LabError("未知隔离角色。")
    ancestors = {str(p) for path in [*trees, *files, home, uds] for p in Path(path).parents}
    reads = "".join(f"(subpath {arg(p)})" for p in trees)
    reads += "".join(f"(literal {arg(p)})" for p in files)
    metadata = "".join(f"(literal {arg(p)})" for p in sorted(ancestors))
    return (f"(version 1)(allow default)(deny network* file-read* file-write*)"
            f'(allow file-read-metadata (literal "/etc") {metadata})(allow file-read* {reads})'
            f'(allow file-read* file-write* (subpath {arg(home)})(literal "/dev/null"))'
            f"{sockets}")


def listener():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(8)
    return sock


def command(role, home, port, uds, *args):
    return [SANDBOX, "-p", profile(role, home, port, uds), *args]


# Run the same operations from both the sandboxed process and its own child.
_PROBE = """
import errno, os, socket, sys
from pathlib import Path
role, port, wrong, uds, marker = sys.argv[1:6]
def check():
    p = Path("owned")
    p.write_bytes(b"ok")
    if p.read_bytes() != b"ok":
        raise RuntimeError
    for mode in ("rb", "ab"):
        try:
            open(marker, mode).close()
        except PermissionError:
            pass
        else:
            raise RuntimeError
    for address, allowed in [(int(port), role=="cli"), (int(wrong), False)]:
        with socket.socket() as s:
            s.settimeout(1)
            rc = s.connect_ex(("127.0.0.1", address))
            if rc not in ((0,) if allowed else (errno.EPERM, errno.EACCES)):
                raise RuntimeError
    with socket.socket(socket.AF_UNIX) as s:
        if role == "model":
            s.bind(uds)
            s.listen()
            os.unlink(uds)
        else:
            rc = s.connect_ex(uds)
            if rc not in ((0,) if role == "relay" else (errno.EPERM, errno.EACCES)):
                raise RuntimeError
check()
if len(sys.argv) == 7:
    import subprocess
    subprocess.run([sys.executable, "-I", "-S", "-B", "-c", sys.argv[6],
                    *sys.argv[1:6]], check=True, timeout=4)
print("ok")
"""


def verify_profiles(root):
    marker = root / "denied"
    marker.write_bytes(b"synthetic")
    with listener() as target, listener() as wrong, socket.socket(socket.AF_UNIX) as private:
        port = target.getsockname()[1]
        uds = root / "private.sock"
        private.bind(str(uds))
        private.listen(4)
        for role in ("cli", "model", "relay"):
            home = root / role
            home.mkdir(mode=0o700)
            path = home / "model.sock" if role == "model" else uds
            cmd = command(role, home, port, path, sys.executable, "-I", "-S", "-B",
                          "-c", _PROBE, role, str(port), str(wrong.getsockname()[1]),
                          path, marker, _PROBE)
            probe = subprocess.run(cmd, cwd=home, env=clean_env(home), timeout=8,
                                   stdin=subprocess.DEVNULL, capture_output=True)
            if probe.returncode or probe.stdout.splitlines() != [b"ok", b"ok"]:
                raise LabError(f"本机隔离检查未通过（{role}）。")


def preflight():
    if sys.platform != "darwin" or not os.access(SANDBOX, os.X_OK):
        raise LabError("本机验收需要 macOS 的进程隔离能力。")
    try:
        if CODEX.is_symlink() or not os.access(CODEX, os.X_OK):
            raise ValueError
        verify(ROOT)
        with tempfile.TemporaryDirectory(prefix="charades-probe-", dir="/private/tmp") as name:
            verify_profiles(Path(name))
    except (OSError, ValueError, subprocess.SubprocessError):
        raise LabError("请核对本机 CLI、固定模型及进程隔离环境。") from None
