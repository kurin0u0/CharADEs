"""Explicit FireRedASR2 AED installation. Import and verification are offline."""

import argparse
import os
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

from setup_speech import _verify

ROOT = Path.home() / "Library/Application Support/CharADEs/firered-asr2-20260226"
RELEASE = "sherpa-onnx-fire-red-asr2-zh_en-int8-2026-02-26"
URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{RELEASE}.tar.bz2"
DIGEST = "43015b3f1643a5688b4821e8ed323473d38b798c4ec291471fe00df1bcfc4f1c"
FILES = {
    "encoder.int8.onnx": "54048d66b6e8f3c80ea7ce95efe794587b0fd81d7271651d0decd3803852ae82",
    "decoder.int8.onnx": "b840ce7196ae4a14d05ae84bbf56082b6b61ccec5610fda907dddbcea37354ff",
    "tokens.txt": "1bc613de2112d257e61a349c3e72d1b1a9cf19c33d3ca954197ad2171e5ea07b",
}


def verify(root):
    if root.is_symlink() or not root.is_dir():
        raise ValueError("缺少本机复听模型目录。")
    for name, digest in FILES.items():
        _verify(root / name, digest)


def install(root=ROOT, archive=None):
    if os.path.lexists(root):
        verify(root)
        return
    root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root.parent, prefix=".acoustic-") as tmp:
        if archive is None:
            archive = Path(tmp) / "model.tar.bz2"
            subprocess.run([
                "/usr/bin/curl", "--disable", "--fail", "--location", "--proto", "=https",
                "--proto-redir", "=https", "--retry", "2", "--connect-timeout", "15",
                "--max-time", "900", "--output", archive, URL,
            ], check=True)
        _verify(archive, DIGEST)
        stage = Path(tmp) / "verified"
        stage.mkdir(mode=0o700)
        targets = {f"{RELEASE}/{name}": stage / name for name in FILES}
        with tarfile.open(archive, "r:bz2") as bundle:
            for member in bundle:
                if member.name not in targets:
                    continue
                if not member.isfile():
                    raise ValueError("复听权重需要普通文件。")
                with bundle.extractfile(member) as src, targets[member.name].open("xb") as out:
                    shutil.copyfileobj(src, out)
        verify(stage)
        if os.path.lexists(root):
            raise FileExistsError("安装期间目录已出现，请重新核对。")
        stage.rename(root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="安装或校验本机 FireRedASR2 复听模型")
    parser.add_argument("--archive", type=Path, help="使用已下载的发行包，离线安装")
    try:
        install(archive=parser.parse_args().archive)
    except (OSError, ValueError, EOFError, tarfile.TarError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"复听模型未就绪。{exc}") from exc
    print(f"本机复听模型已校验 {ROOT}")
