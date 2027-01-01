"""#107 opt-in local screening, only frozen F1–F4. No project, device, HTTP or Qwen."""

import argparse
import json
import os
import platform
import resource
import subprocess
import sys
import threading
import time
from importlib.metadata import version
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import acoustic
import setup_acoustic
import setup_captions
import setup_speech
from mandarin_probe import timed
from natural_speech_bench import route
from realtime import Room
from speech_server import load_decoder
from streaming_asr import load_captions
from tail_inputs import digest, load
from tail_measure import Observed, stratum, vad
from tail_score import CONFIGS, PLAN, choose, row, score, verify_record

HERE = Path(__file__).resolve().parent
NOW = time.monotonic


def models(threads, cold):
    """Override only the factory's thread count inside the single-use benchmark worker."""
    import sherpa_onnx
    if threads not in CONFIGS:
        raise ValueError("Unplanned arm")
    factory = sherpa_onnx.OfflineRecognizer.from_fire_red_asr

    def configured(**kwargs):
        if kwargs.pop("num_threads") != 4:
            raise ValueError("Changed baseline")
        return factory(num_threads=threads, **kwargs)

    startup, engines = {}, []
    with patch.object(sherpa_onnx.OfflineRecognizer, "from_fire_red_asr", configured):
        for name, create in (("caption", load_captions), ("first", load_decoder),
                             ("second", acoustic.load_relistener)):
            engine, elapsed = timed(create)
            startup[name] = dict(load_and_verify_ms=elapsed)
            if not cold:
                _, warm = timed(engine() if name == "caption" else engine, bytes(16000))
                startup[name]["warmup_ms"] = warm
            engines.append(engine)
    return (*engines, startup)


def trial(key, source, expected, captions, first, listener, *, paced=True):
    """Fresh empty Chat. Stop at the local understanding boundary, before real inference."""
    if listener.slot.locked():
        raise ValueError("Previous slot not released")
    listener.trial = None
    lab = SimpleNamespace(
        realtime="local", voice_scope="a" * 24, lock=threading.RLock(), keep=False,
        lost=False, closing=threading.Event(), revision=1, phase="IDLE", iteration=0,
        selected=[], task=None, stream_notes=True, hands_free=False,
    )
    markers, heard, delivered = {}, {}, []

    def capture(turn, **kwargs):
        markers["input"] = NOW()
        delivered.append(kwargs["text"])
        yield "收到"

    def send(event):
        if "heard" in event:
            markers["heard"] = NOW()
        if event.get("done") or "control" in event:
            markers["done"] = NOW()
        heard.update(event)

    room = Room(lab, first, capture, captions=captions)
    room.relisten = listener
    chunk_count, caption = 0, None
    sid = room.open(1, "local", audio_only=True)

    def feed(chunk):
        nonlocal chunk_count, caption
        chunk_count += 1
        caption = room.caption(sid, 1, chunk_count, chunk)

    def submit(pcm):
        markers["submit"] = NOW()
        if not expected or pcm != expected:
            raise ValueError("Unverified final PCM")
        context = room.begin(sid, 1, 1, chat=True)
        room.stream(context, pcm, None, send)

    try:
        final, dispatch = vad(source, paced=paced, feed=feed, expected=expected, submit=submit)
        if (not listener.trial or room.approval or lab.task or lab.revision != 1
                or "control" in heard or not heard.get("done")):
            raise ValueError("Control, invalid input or missing dispatch")
    finally:
        if listener.trial:
            trace = listener.finish()
        room.close()
    original, second = heard["heard"], heard.get("asr_check")
    if bool(second) != (trace["status"] == "ok"):
        raise ValueError("Mismatched relisten evidence")
    choice, argument = route(original, second, False)
    if delivered != ([argument] if argument is not None else []):
        raise ValueError("Unexpected Chat delivery")
    item = row(key, original, second, trace["status"], trace["wait_ms"])
    if choice != item["paths"]["Chat"]["choice"]:
        raise ValueError("Unstable routing")
    start = markers["submit"]
    end = markers.get("input", markers["done"])
    item.update(trace=trace, vad=dispatch, caption=score(key[:2], caption),
                final_matches=final == expected, final_samples=len(final)//2,
                segment_samples=stratum(final)["lengths"],
                chunks=chunk_count, first_ms=(markers["heard"] - start) * 1000,
                request_ms=(listener.trial.request - start) * 1000,
                decision_ms=(end - start) * 1000)
    return item


def usage():
    stats = resource.getrusage(resource.RUSAGE_SELF)
    return stats.ru_utime + stats.ru_stime, stats.ru_maxrss * (1 if sys.platform == "darwin" else 1024)


def conditions():
    def pmset(flag):
        try:
            return subprocess.check_output(["/usr/bin/pmset", "-g", flag], timeout=5,
                                           stderr=subprocess.DEVNULL, text=True)
        except (OSError, subprocess.SubprocessError):
            return ""
    power = pmset("batt")
    thermal = pmset("therm")
    return dict(load=os.getloadavg(), ac=("AC Power" in power if power else None),
                thermal_clear=("No thermal warning" in thermal if thermal else None))


def worker(root, fingerprint, threads, phase, path):
    batch = load(root, fingerprint)
    cold = phase == "cold"
    order = list(PLAN)[:1] if cold else list(PLAN)
    if phase == "R2":
        order.reverse()
    captions, first, second, startup = models(threads, cold)
    listener = Observed(second)
    before = conditions()
    with path.open("x") as out:
        def save(record):
            print(json.dumps(record, allow_nan=False), file=out, flush=True)

        save(dict(phase=phase, threads=threads, planned=order, startup=startup, before=before))
        cpu, _ = usage()
        for key in order:
            try:
                item = trial(key, *batch[key], captions, first, listener)
            except Exception as exc:
                save(dict(id=key, failure=type(exc).__name__, stopped=True))
                raise
            save(item)
            verify_record(item)
            if item["status"] in ("not_dispatched", "cancelled"):
                raise ValueError("Unconfirmed release or invalid request")
        end, peak = usage()
        helper = resource.getrusage(resource.RUSAGE_CHILDREN)
        save(dict(cpu_s=end - cpu, rss_bytes=peak, after=conditions(),
                  node_cpu_s=helper.ru_utime + helper.ru_stime))


def read_run(path, phase, threads):
    header, *rows, usage_row = [json.loads(line) for line in path.read_text().splitlines()]
    if (header["phase"], header["threads"]) != (phase, threads) or header["planned"] != [x["id"] for x in rows]:
        raise ValueError("Incomplete run")
    for item in rows:
        verify_record(item)
    return dict(header=header, rows=rows, **usage_row)


def freeze_environment(fingerprint):
    files = ["tail_screen.py", "tail_measure.py", "tail_inputs.py", "tail_score.py", "tail_vad.cjs",
             "dialogue_audio.js", "acoustic.py", "realtime.py", "natural_speech_bench.py",
             "natural_speech_probe.py", "mandarin_probe.py", "acoustic_probe.py",
             "speech_server.py", "streaming_asr.py", "spoken_quantity.py", "spoken_target.py",
             "voice_approval.py", "setup_speech.py", "setup_captions.py", "setup_acoustic.py"]
    return dict(manifest=fingerprint, python=platform.python_version(), os=platform.mac_ver()[0],
                onnx=version("sherpa-onnx"), numpy=version("numpy"),
                node=subprocess.check_output(["node", "-v"], text=True).strip(),
                source={name: digest((HERE / name).read_bytes()) for name in files},
                weights=[setup_speech.MODELS, setup_captions.FILES, setup_acoustic.FILES])


def screen(root, fingerprint, results):
    load(root, fingerprint)
    results.mkdir(mode=0o700)
    frozen = freeze_environment(fingerprint)
    (results / "environment.json").write_text(json.dumps(frozen, sort_keys=True))
    runs = {}
    for phase in ("cold", "R1", "R2"):
        for t in (reversed(CONFIGS) if phase == "R2" else CONFIGS):
            if freeze_environment(fingerprint) != frozen:
                raise ValueError("Environment changed")
            path = results / f"{phase}-{t}.jsonl"
            print(phase, t, "start", flush=True)
            subprocess.run([sys.executable, "-EBs", __file__, root, fingerprint, path,
                            "--worker", phase, "--threads", str(t)], check=True)
            run = read_run(path, phase, t)
            if phase != "cold":
                runs[int(phase[1]), t] = run
            print(phase, t, "complete", len(run["rows"]), flush=True)
    if freeze_environment(fingerprint) != frozen:
        raise ValueError("Environment changed")
    outcome = choose(runs)
    (results / "selection.json").write_text(json.dumps(outcome, indent=2, allow_nan=False))
    print("selected", outcome["winner"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    parser.add_argument("manifest")
    parser.add_argument("output", type=Path)
    parser.add_argument("--worker", choices=("cold", "R1", "R2"), help=argparse.SUPPRESS)
    parser.add_argument("--threads", type=int, choices=CONFIGS, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if any(p.resolve().is_relative_to(HERE.parents[1]) for p in (args.batch, args.output)):
        parser.error("Use private directories outside the checkout")
    os.umask(0o077)
    if args.worker:
        worker(args.batch, args.manifest, args.threads, args.worker, args.output)
    else:
        screen(args.batch, args.manifest, args.output)
