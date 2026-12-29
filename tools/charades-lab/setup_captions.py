"""Install just the verified streaming ASR weights. No download at startup."""
import os
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

from setup_speech import _verify

ROOT = Path.home() / "Library/Application Support/CharADEs/zipformer-20231213"
RELEASE = "sherpa-onnx-streaming-zipformer-multi-zh-hans-int8-2023-12-13"
URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{RELEASE}.tar.bz2"
DIGEST = "1a6a02447bc3e7904ff285e40446ca8f368a951f0c64ae435d389a3592faaea1"
FILES = {
    "encoder-epoch-20-avg-1-chunk-16-left-128.int8.onnx":
        "d6380c74c75aaf37a739061a9197440fc5ca3f73ee339e588268eff2e9d3bf84",
    "decoder-epoch-20-avg-1-chunk-16-left-128.onnx":
        "93f0df50c2834fe225bbabd664d59fc2488b15736fbc6acaabddec3188dea9b4",
    "joiner-epoch-20-avg-1-chunk-16-left-128.int8.onnx":
        "7fa442b8b35b1ab217dbceadb57a7da5388ee445c6c722eab576a57071e0dcea",
    "tokens.txt": "6722bd1585f46f84456b29c3550a343a3cc375b971645773c02ed8e0b4e2405c",
}


def verify(root):
    if not root.is_dir(follow_symlinks=False):
        raise ValueError("缺少字幕模型目录。")
    for name, digest in FILES.items():
        _verify(root / name, digest)


def install(root=ROOT):
    if os.path.lexists(root):
        verify(root)
        return
    root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root.parent, prefix=".captions-") as tmp:
        archive = Path(tmp) / "model.tar.bz2"
        subprocess.run([
            "/usr/bin/curl", "--disable", "--fail", "--location", "--proto", "=https",
            "--proto-redir", "=https", "--retry", "2", "--max-time", "600",
            "--output", archive, URL,
        ], check=True)
        _verify(archive, DIGEST)
        stage = Path(tmp) / "verified"
        stage.mkdir(mode=0o700)
        with tarfile.open(archive, "r:bz2") as bundle:
            for name in FILES:
                member = bundle.getmember(f"{RELEASE}/{name}")
                if not member.isfile():
                    raise ValueError("字幕权重需要普通文件。")
                with bundle.extractfile(member) as src, (stage / name).open("xb") as out:
                    shutil.copyfileobj(src, out)
        verify(stage)
        if os.path.lexists(root):
            raise FileExistsError("安装期间目录已出现，请重新核对。")
        stage.rename(root)


if __name__ == "__main__":
    try:
        install()
    except (OSError, ValueError, KeyError, tarfile.TarError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"字幕模型校验未通过，请检查网络或安装目录。{exc}") from exc
    print(f"本机字幕模型已校验 {ROOT}")
