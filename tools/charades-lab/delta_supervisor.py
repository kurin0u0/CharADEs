"""Parent for one authorized local preview-delta experiment. No retries or discovery."""

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from delta_cases import cases
from delta_extra import additional
from delta_stop import FRAME, GAP


def observation():
    # Only the local counters and thermal state. Never emit system output.
    def read(*args):
        return subprocess.check_output(args, timeout=1, stderr=subprocess.DEVNULL, text=True)

    stats = read("/usr/bin/pmset", "-g", "stats")
    counts = []
    for name in ("Sleep Count", "Dark Wake Count", "User Wake Count"):
        value, = re.findall(r"^\s*" + name + r":\s*(\d+)\s*$", stats, re.M)
        counts.append(int(value))
    heat = int(read("/usr/bin/osascript", "-l", "JavaScript", "-e",
                    'ObjC.import("Foundation"); $.NSProcessInfo.processInfo.thermalState'))
    return counts, heat


class Window:
    def __init__(self, until):
        self.begin = time.monotonic_ns()
        remaining = until - time.time_ns()
        if not GAP < remaining <= 900_000_000_000:
            raise ValueError
        self.end, self.until = self.begin + remaining, until
        self.baseline = self.previous = None
        self.stop = False

    def interrupt(self, *_):
        self.stop = True

    def sample(self):
        if self.stop:
            return None
        try:
            counts, heat = observation()
            now = time.monotonic_ns(), time.time_ns()
            if self.baseline is None and heat == 0:
                self.baseline = counts
            if (counts != self.baseline or heat not in (0, 1) or self.stop
                    or now[0]+GAP >= self.end or now[1]+GAP >= self.until
                    or (self.previous and not all(0 < a-b < GAP for a, b in zip(now, self.previous)))):
                self.stop = True
                return None
            self.previous = now
            return FRAME.pack(*now)
        except Exception:
            self.stop = True
            return None


def ready(rows):
    expected = [(c.id, "B") for c in cases() if not c.injected]
    expected += [(c.id, "B-extra") for c in additional()]
    if len(rows) != 64 or rows[0].get("stage") != "load" or rows[-1] != {"stage": "ready"}:
        return False
    resources = rows[-2]
    return (resources.get("stage") == "resources" and resources.get("watcher_joined") is True
            and resources.get("model") == "exited" and resources.get("socket") == "removed"
            and resources.get("cleanup") == "confirmed"
            and resources.get("completed") == resources.get("admitted", {}).get("case") == 61
            and [(r.get("id"), r.get("layer")) for r in rows[1:-2]] == expected
            and all(type(r.get("task")) is bool and "failure" in r
                    and r["failure"] not in ("unconfirmed", "interrupted")
                    and all(r.get("counts", {}).get(op) == 1
                            for op in ("state", "prepare", "mounted", "open", "turn", "asr", "close"))
                    for r in rows[1:-2]))


def stopped_cleanly(rows):
    events = [r for r in rows if "id" not in r and r.get("stage") != "load"]
    if [r.get("stage") for r in events] != [
        "stop_requested", "stop_confirmed", "drain", "resources", "stopped"
    ]:
        return False
    request, ack, drain, resources, _ = events
    return (bool(request.get("reason")) and isinstance(request.get("active"), dict)
            and isinstance(ack.get("admitted"), dict) and ack["admitted"] == resources.get("admitted")
            and drain.get("active") == {} and drain.get("new_admissions") == 0
            and resources.get("watcher_joined") is True and resources.get("cleanup") == "confirmed"
            and (resources.get("model"), resources.get("socket")) in (
                ("not_started", "not_started"), ("exited", "removed")))


def write(stream, stage, **values):
    stream.write((json.dumps(dict(stage=stage, **values), allow_nan=False)+"\n").encode())
    stream.flush()


def supervise(window, proc, writer, stats, control, work):
    """Operate only on the child handle and directory created by this parent."""
    veto = False
    try:
        while proc.poll() is None:
            try:
                proc.wait(timeout=.75)
                break
            except subprocess.TimeoutExpired:
                pulse = window.sample()
                try:
                    if pulse and not window.stop and os.write(writer, pulse) == FRAME.size:
                        continue
                except BrokenPipeError:
                    # The child can finish while the parent samples. Stop
                    # writing. Require wait, complete evidence and a final sample.
                    break
                except OSError:
                    pass
                veto = True
                write(control, "stop_request")
                try:
                    sent = os.write(writer, bytes(FRAME.size)) == FRAME.size
                except OSError:
                    sent = False
                write(control, "stop_sent", sent=sent)
                break
    finally:
        os.close(writer)
    try:
        rc = proc.wait(timeout=90)
    except subprocess.TimeoutExpired:
        write(control, "exit_unknown")
        return 1
    write(control, "worker_exit", status="ready" if rc == 0 else "stopped" if rc == 2 else "abnormal")
    stats.seek(0)
    rows = [json.loads(line) for line in stats]
    empty = not any(work.iterdir())
    write(control, "workspace", empty=empty)
    if not empty or rc not in (0, 2):
        write(control, "abnormal")
        return 1
    if rc == 2:
        stopped = stopped_cleanly(rows)
        write(control, "stopped" if stopped else "abnormal")
        return 2 if stopped else 1
    if not ready(rows):
        write(control, "abnormal")
        return 1
    # A late stop can still veto a ready worker. The final observation is the seal point.
    if veto or not window.sample() or window.stop:
        write(control, "seal_veto")
        write(control, "stopped")
        return 2
    write(stats, "released", counts={"B": 56, "B-extra": 5})
    write(control, "complete")
    return 0


def launch(window, stats, control):
    pulse = window.sample()
    if not pulse or window.stop:
        write(control, "not_started")
        return 2
    work = Path.cwd() / "work"
    work.mkdir(mode=0o700)
    reader, writer = os.pipe()
    try:
        os.set_blocking(writer, False)
        if os.write(writer, pulse) != FRAME.size:
            raise OSError
        driver = Path(__file__).resolve().with_name("preview_delta_probe.py")
        proc = subprocess.Popen(
            [sys.executable, "-EBs", str(driver), "--local", "--monitored"],
            stdin=reader, stdout=stats, stderr=subprocess.DEVNULL, cwd=driver.parent,
            env={**os.environ, "TMPDIR": str(work)}, start_new_session=True,
        )
    except Exception:
        os.close(writer)
        raise
    finally:
        os.close(reader)
    return supervise(window, proc, writer, stats, control, work)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", required=True, action="store_true")
    parser.add_argument("--until", required=True)
    args = parser.parse_args()
    end = datetime.strptime(args.until, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    window = Window(int(end.timestamp()) * 1_000_000_000)
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, window.interrupt)
    os.umask(0o077)
    if sys.platform != "darwin" or Path.cwd().stat().st_mode & 0o077 or any(Path.cwd().iterdir()):
        raise ValueError
    with open("control.jsonl", "xb") as control, open("stats.jsonl", "x+b", buffering=0) as stats:
        return launch(window, stats, control)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        raise SystemExit("No confirmed batch release. Preserve the evidence directory.") from None
