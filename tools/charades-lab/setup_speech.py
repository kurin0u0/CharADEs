"""Explicit one-time SenseVoice setup for Apple Silicon. Importing never installs anything."""

import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

RELEASE = "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09"
URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{RELEASE}.tar.bz2"
ARCHIVE_HASH = "7305f7905bfcf77fa0b39388a313f3da35c68d971661a65475b56fb2162c8e63"
MODELS = {
    "model.int8.onnx": "12ca1a2ae7ecf3e0019ef2822307ee0b5cadc9196569e379b4c4026f8205276d",
    "tokens.txt": "f449eb28dc567533d7fa59be34e2abca8784f771850c78a47fb731a31429a1dc",
}
# PyPI arm64 wheels for CPython 3.13. NumPy publishes both macOS 11 and 14 builds.
PACKAGES = {
    "numpy==2.5.5": (
        "7e71ac4284c700afa654e2d15b1b174166710dca932f24045e5dc92001b5bda0",
        "e0cf407a83118faf0463ade48a4533982f1737c7c58aac29e08855f7d9ad2977",
    ),
    "sherpa-onnx==2.0.4": ("64f2aec8f62cc26ce3c70575325e87fe1ecbfc17d83ba07c3eaa426b7364e812",),
    "sherpa-onnx-core==2.0.4": ("e5ee190b0ec1ffb00b8bacb1b4b3aed1ad6ae4d4d16b9a4f245244cfe9c18e4a",),
}


def _verify(path, expected):
    if not path.is_file(follow_symlinks=False):
        raise ValueError(f"缺少普通文件 {path}")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"SHA-256 不匹配，拒绝使用 {path}")


def verify_models(path):
    root = Path(path)
    if not root.is_dir(follow_symlinks=False):
        raise ValueError(f"需要本地模型目录 {root}")
    for name, digest in MODELS.items():
        _verify(root / name, digest)


def _download(stage):
    archive = stage / "model.tar.bz2"
    subprocess.run(
        [
            "/usr/bin/curl",
            "--disable",
            "--fail",
            "--location",
            "--proto",
            "=https",
            "--proto-redir",
            "=https",
            "--retry",
            "2",
            "--connect-timeout",
            "15",
            "--max-time",
            "600",
            "--output",
            archive,
            URL,
        ],
        check=True,
    )
    _verify(archive, ARCHIVE_HASH)
    names = {f"{RELEASE}/{name}": stage / name for name in MODELS}
    with tarfile.open(archive, "r:bz2") as bundle:
        for member in bundle:
            if member.name not in names:
                continue
            if not member.isfile():
                raise ValueError(f"模型压缩包内存在非普通文件 {member.name}")
            with bundle.extractfile(member) as source, names[member.name].open("xb") as out:
                shutil.copyfileobj(source, out)
    verify_models(stage)


def _check(root):
    verify_models(root)
    env = root / "venv"
    if not env.is_dir(follow_symlinks=False) or not (env / "pyvenv.cfg").is_file():
        raise ValueError(f"缺少独立 Python 环境 {env}")
    code = """
import sys
from importlib.metadata import version
from pathlib import Path
if sys.version_info[:2] != (3, 13) or Path(sys.prefix).resolve() != Path(sys.argv[1]).resolve():
    sys.exit("需要 Python 3.13 独立环境")
for spec in sys.argv[2:]:
    name, expected = spec.split("==")
    if version(name) != expected:
        sys.exit("依赖版本不符，需要 " + spec)
import numpy, sherpa_onnx
"""
    subprocess.run([env / "bin/python", "-IB", "-c", code, env, *PACKAGES], check=True, timeout=60)


def setup(root):
    if os.path.lexists(root):
        try:
            _check(root)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            raise ValueError(f"已有目录未通过校验，未覆盖。请先核对并移走 {root}。{exc}") from exc
        return
    root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root.parent, prefix=".sensevoice-") as temp:
        stage = Path(temp)
        _download(stage)
        # Keep venv scripts at their final absolute path. Never adopt an existing directory.
        root.mkdir(mode=0o700)
        created = root.stat()
        try:
            env = root / "venv"
            subprocess.run([sys.executable, "-I", "-m", "venv", env], check=True)
            requirements = stage / "requirements.txt"
            requirements.write_text(
                "".join(
                    spec + "".join(f" --hash=sha256:{digest}" for digest in hashes) + "\n"
                    for spec, hashes in PACKAGES.items()
                ),
                encoding="ascii",
            )
            subprocess.run(
                [
                    env / "bin/python",
                    "-I",
                    "-m",
                    "pip",
                    "--isolated",
                    "--disable-pip-version-check",
                    "install",
                    "--only-binary=:all:",
                    "--require-hashes",
                    "-r",
                    requirements,
                ],
                check=True,
            )
            for name in MODELS:
                (stage / name).rename(root / name)
            _check(root)
        except BaseException:
            if os.path.samestat(root.lstat(), created):
                root.rename(stage / "incomplete")
            raise


def main():
    if (platform.system(), platform.machine(), sys.version_info[:2]) != ("Darwin", "arm64", (3, 13)):
        sys.exit("需要 Apple Silicon Mac 和原生 Python 3.13。")
    root = Path.home() / "Library/Application Support/CharADEs/sensevoice-20250909"
    try:
        setup(root)
    except (OSError, ValueError, subprocess.SubprocessError, tarfile.TarError, EOFError) as exc:
        sys.exit(f"本地语音环境未就绪。{exc}。处理后可重试。")
    print(f"SenseVoice 模型与依赖已校验。Python 路径为 {root / 'venv/bin/python'}")


if __name__ == "__main__":
    main()
