"""Time a synthetic one-file edit, stop and discard. Never treat these as model latency."""

import math
import statistics
import time

from lab import Lab


def sample(n=20):
    lab = Lab()
    runs, stops, drops = [], [], []
    try:
        for i in range(2 * n):
            slow = i % 2 == 1
            step = (5, 2, 10)[i % 3]
            lab.action({"action": "revise", "revision": lab.revision, "step": step, "slow": slow})
            start = time.monotonic()
            lab.action({"action": "approve", "revision": lab.revision})
            if slow:
                deadline = start + 6
                while not any(e["type"] == "file_changed" for e in lab.state()["events"]):
                    if time.monotonic() >= deadline or not lab.worker.is_alive():
                        raise RuntimeError("tool did not finish")
                    time.sleep(0.01)
                start = time.monotonic()
                lab.action({"action": "stop", "revision": lab.revision})
            lab.worker.join(timeout=3 if slow else 25)
            if lab.phase != ("CANCELLED" if slow else "PREVIEW_ALIGN") or not lab.diff:
                raise RuntimeError(lab.error or "unexpected worker state")
            (stops if slow else runs).append((time.monotonic() - start) * 1000)
            start = time.monotonic()
            lab.action({"action": "discard", "revision": lab.revision})
            drops.append((time.monotonic() - start) * 1000)
            if lab.phase != "ROLLED_BACK" or lab.task.exists() or not lab._source_unchanged():
                raise RuntimeError("discard failed")
            lab.action({"action": "reset", "revision": lab.revision})
        for name, series in (
            ("approve through backend preview", runs),
            ("stop", stops),
            ("discard", drops),
        ):
            print(
                f"{name}: n={len(series)}, median={statistics.median(series):.1f}ms, "
                f"p95={sorted(series)[math.ceil(len(series) * 0.95) - 1]:.1f}ms, max={max(series):.1f}ms"
            )
        if max(stops) >= 2000 or max(drops) >= 3000:
            raise RuntimeError("stop or discard took too long")
    finally:
        lab.close()


if __name__ == "__main__":
    sample()
