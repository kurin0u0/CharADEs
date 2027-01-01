"""Freeze only the 16 public development inputs. No models, devices or user files."""

import argparse
import hashlib
import json
import os
from pathlib import Path

from mandarin_probe import synthesize
from natural_speech_probe import _voices
from tail_measure import stratum, vad
from tail_score import PLAN, TEXTS


def digest(data):
    return hashlib.sha256(data).hexdigest()


def freeze(root):
    root.mkdir(mode=0o700)  # Never replace an earlier batch.
    voices = _voices()
    rows = {}
    for key, (case, voice, rate) in PLAN.items():
        try:
            if voice not in voices:
                raise ValueError("Missing voice")
            clips = [synthesize(part, voice, rate) for part in TEXTS[case].split("/")]
            if any(not part or len(part) % 2 for part in clips):
                raise ValueError("Invalid synthesis")
            source = bytes(32000).join(clips) + bytes(84000)
            audio, packets = vad(source, paced=False, feed=lambda _: None)
            rows[key] = dict(**stratum(audio), packets=packets["packets"],
                             source=digest(source), final=digest(audio))
            (root / (key + ".source")).write_bytes(source)
            (root / (key + ".final")).write_bytes(audio)
        except Exception as exc:
            rows[key] = dict(failure=type(exc).__name__)
    manifest = json.dumps(rows, separators=(",", ":")).encode()
    (root / "manifest.json").write_bytes(manifest)
    return rows, digest(manifest)


def load(root, fingerprint):
    raw = (root / "manifest.json").read_bytes()
    rows = json.loads(raw)
    if digest(raw) != fingerprint or list(rows) != list(PLAN):
        raise ValueError("Changed manifest")
    batch = {}
    for key, row in rows.items():
        source, audio = ((root / (key + "." + ext)).read_bytes() for ext in ("source", "final"))
        if (digest(source) != row["source"] or digest(audio) != row["final"]
                or any(row[k] != v for k, v in stratum(audio).items())):
            raise ValueError("Changed input")
        batch[key] = source, audio
    if not any(r["target"] for r in rows.values()):
        raise ValueError("No target coverage")
    return batch


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="New private directory outside the checkout")
    root = parser.parse_args().directory.resolve()
    if root.is_relative_to(Path(__file__).resolve().parents[2]):
        parser.error("Keep media outside the repository")
    os.umask(0o077)
    rows, fingerprint = freeze(root)
    print(json.dumps(dict(manifest=fingerprint, targets=sum(bool(r.get("target")) for r in rows.values()),
                          durations={k: [v.get("samples"), v.get("segments")] for k, v in rows.items()})))
    load(root, fingerprint)
