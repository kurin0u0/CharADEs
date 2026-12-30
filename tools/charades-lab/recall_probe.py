"""R1, an opt-in local model test on synthetic Chrome frames. Print counts only."""

import base64
import json
import math
import statistics
import subprocess
import threading
import time
from collections import Counter
from pathlib import Path

import preview_recall as recall
from provider import Cancelled, LabError
from realtime import Turn
from realtime_local import local_model


def evaluate(model, rows):
    if (Counter(row["pair"] for row in rows) != Counter([None]*8 + list(range(12))*2)
            or any(not r["end"] or not r["oracle"] for r in rows if r["pair"] is not None)):
        raise ValueError("Incomplete R1 controls")
    totals, pairs = Counter(), Counter()
    timing = {arm: [] for arm in ("end", "chosen", "oracle")}
    failures = []

    def run(row, arm):
        turn = Turn(1)

        def check():
            if turn.cancelled.is_set():
                raise Cancelled()

        def measured(*args, **kwargs):
            totals[arm + "_calls"] += 1
            yield from model(*args, **kwargs)

        frame = (480, 270, base64.b64decode(row[arm], validate=True)) if row[arm] else None
        start = time.monotonic()
        timer = threading.Timer(25, turn.cancel)
        timer.start()
        try:
            if arm == "chosen":
                return recall.answer(measured, turn, "刚才那个", row["kind"], frame, 1, check)
            return recall.read_hint(measured, turn, frame, 1, check)
        except LabError:
            totals[arm + "_error"] += 1
            return None
        finally:
            timer.cancel()
            turn.cancel()
            if frame:
                timing[arm].append((time.monotonic() - start) * 1000)
                if turn.usage:
                    totals[arm + "_input"] += turn.usage["input_tokens"]
                    totals[arm + "_output"] += turn.usage["output_tokens"]

    for index, row in enumerate(rows):
        pair = row["pair"]
        if pair is None:
            expected = {"none": recall.UNCLEAR, "multiple": recall.MULTIPLE}[row["expected"]]
            ok = run(row, "chosen") == expected and row["chosen"] is None
            totals["safe"] += ok
            if not ok:
                failures.append(index)
            continue
        totals["samples"] += row["samples"]
        totals["sampled"] += row["captured"] > 0
        totals["selected"] += row["selected"]
        totals["global"] += row["globalHit"]
        zone = recall.REGIONS[row["expected"]]
        hint = row["text"]
        end = run(row, "end")
        totals["end_empty"] += end == ""
        # Grant the baseline perfect location, an upper bound on its joint score.
        pairs["end", pair] += end == hint
        reply = run(row, "chosen")
        text_ok = bool(reply and f"『{hint}』" in reply)
        location_ok = row["kind"] == row["expected"]
        totals["text"] += text_ok
        totals["location"] += location_ok
        hit = row["selected"] and reply == f"第 1 版，预览{zone}，可能是『{hint}』。"
        pairs["chosen", pair] += hit
        if not hit:
            failures.append(index)
        totals["oracle_text"] += run(row, "oracle") == hint
    for arm in ("end", "chosen"):
        totals[arm + "_pairs"] = sum(pairs[arm, i] == 2 for i in range(12))
    print(dict(totals), "failed case indices", failures)
    for arm, times in timing.items():
        if times:
            print(arm, "ms median / P95", round(statistics.median(times)),
                  round(sorted(times)[math.ceil(0.95 * len(times)) - 1]))
    return (totals["chosen_pairs"] >= 10 and totals["chosen_pairs"] > totals["end_pairs"]
            and totals["safe"] == 8 and totals["chosen_calls"] <= 24
            and totals["end_calls"] == totals["oracle_calls"] == 24
            and not totals["end_error"] and not totals["oracle_error"])


if __name__ == "__main__":
    cases = json.loads(subprocess.check_output(
        ["node", "recall_check.cjs", "--pipe"], cwd=Path(__file__).resolve().parent, timeout=90
    ))
    with local_model() as local:
        if not evaluate(local, cases):
            raise SystemExit("R1 did not pass")
