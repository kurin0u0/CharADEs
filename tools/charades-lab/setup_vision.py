"""Explicit, pinned Apple Silicon install. Never install on import or at server startup."""

import hashlib
import os
import platform
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path.home() / "Library/Application Support/CharADEs/qwen3-vl-2b-b13792"
RUNTIME = "llama-b13792"
MODEL = "Qwen3VL-2B-Instruct-Q4_K_M.gguf"
VISION = "mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf"
QWEN = (
    "https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF/resolve/"
    "52d6c8ffea26cc873ac5ad116f8631268d7eb503/"
)
ARCHIVE = (
    "https://github.com/ggml-org/llama.cpp/releases/download/b13792/llama-b13792-bin-macos-arm64.tar.gz"
)
WEIGHTS = {
    MODEL: "089d75c52f4b7ffc56ba998ffc50aae89fcafc755f9e7208aacca281dca6c2ae",
    VISION: "f9a68fabba69c3b81e153367b2c7521030b0fa8bb0de400c9599c8e6725f9c82",
}


def _verify(path, expected):
    if path.is_symlink() or not path.is_file():
        raise ValueError
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError


def verify(root):
    runtime = root / RUNTIME
    if root.is_symlink() or root.stat().st_mode & 0o077 or runtime.is_symlink():
        raise ValueError
    # Pin the whole flat release, including dynamic libraries and their relative links.
    digest = hashlib.sha256()
    for p in sorted(runtime.iterdir()):
        if p.is_symlink():
            data = b"link:" + os.fsencode(p.readlink())
        elif p.is_file():
            data = b"file:" + p.read_bytes()
        else:
            raise ValueError
        digest.update(os.fsencode(p.name) + b"\0" + hashlib.sha256(data).digest())
    if digest.hexdigest() != "a7b39d8a9b989eb709ce1d59d01e4008cbec4602f3c8af8691452f52154575e1":
        raise ValueError
    for name, expected in WEIGHTS.items():
        _verify(root / name, expected)


def _fetch(url, path):
    subprocess.run([
        "/usr/bin/curl", "--disable", "--fail", "--location", "--proto", "=https",
        "--proto-redir", "=https", "--connect-timeout", "15", "--max-time", "600",
        "--output", path, url,
    ], check=True)


def setup(root):
    if os.path.lexists(root):
        return verify(root)
    root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
        stage = Path(tmp)
        archive = stage / "release.tar.gz"
        _fetch(ARCHIVE, archive)
        _verify(archive, "9a8e82addf5aefb2f08de4264abaa7f9cf4647c045371f86dd74c5feba30abd2")
        with tarfile.open(archive) as tar:
            tar.extractall(stage, filter="data")
        for name in WEIGHTS:
            _fetch(QWEN + name, stage / name)
        verify(stage)
        root.mkdir(mode=0o700)
        for name in (*WEIGHTS, RUNTIME):
            (stage / name).rename(root / name)


if __name__ == "__main__":
    if (platform.system(), platform.machine()) != ("Darwin", "arm64"):
        sys.exit("需要使用 Apple Silicon Mac。")
    try:
        setup(ROOT)
    except (OSError, ValueError, EOFError, subprocess.SubprocessError, tarfile.TarError):
        sys.exit("视觉环境安装或校验失败，请检查网络和已有目录。未覆盖已有安装。")
    print(f"Qwen3-VL 和 llama.cpp 已校验。安装目录为 {ROOT}")
