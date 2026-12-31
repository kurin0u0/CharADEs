"""A15 offline acoustic pairs. Raw readings stay in process, never in the CLI report."""

import base64
import json
import math
import re
import subprocess
import threading
from collections import Counter
from itertools import product
from time import perf_counter

import acoustic
from acoustic_probe import align
from mandarin_probe import LEADS, RATES, VOICES, capture, norm, numbers, timed
from speech_server import load_decoder
from streaming_asr import MAX_PCM, finalize, load_captions

TEXTS = {
    "V1": "请把标题改成红色",
    "V2": "嗯，给备注/加个长度限制",
    "V3": "麻烦把搜索框改成米白色",
    "V4": "把长度提示改成红色，再把重名提示改成灰色",
    "V5": "标题最多十个字符，不改后端，提示放在输入框下方",
    "V6": "备注最多十五个字符",
    "V7": "请把标题改成米白色，给备注加个长度限制。/还要把重名提示改成灰色，把长度提示改成蓝色，最后给输入框加个长度限制",
    "V8": "先把搜索框改成灰色，再把输入框改成米白色。/备注最多二十个字符，超过时把长度提示改成红色，不改后端",
}
PLAN = {
    f"{case}-{voice.split()[0]}-{rate}": (case, voice, rate)
    for case, voice, rate in product(TEXTS, VOICES, RATES)
}
LAYERS = ("caption", "first", "second")
CHECKS = ("target_ok", "quantity_ok", "negation_ok", "tail_ok", "digits_ok")


def _clauses(text):
    # Only the frozen corpus. Keep complete actions, their order and their owners.
    plain = re.sub(r"(?:请|麻烦|嗯|呃|先|再|还要|最后)(?=把|给)", "", norm(text))
    return re.sub(r"最多([零〇一二两三四五六七八九十]+|[1-9][0-9]?)个?(?:字符|字(?!节|福|服))",
                  lambda m: "最多" + str(numbers(m[1])[0]) + "个字符", plain)


def score(case, text):
    """Conservative lexical checks on the selected ASR text, never on a model reply."""
    ref, text = TEXTS[case].replace("/", ""), text or ""
    expected, actual = _clauses(ref), _clauses(text)
    tail = _clauses(re.split("[，。]", ref)[-1])
    quantity = re.search(r"(标题|备注)最多[0-9]+个字符", expected)
    quantity_ok = None
    if quantity:
        # Same field, ordered values and complete unit. Removing punctuation
        # for CER must not silently turn e.g. -15 into the expected count.
        quantity_ok = (
            numbers(text) == numbers(ref)
            and not re.search(r"[+＋%％/／−﹣－-]", text)
            and re.search(quantity[0] + r"(?=$|不?改后端|提示放在|超过时)", actual) is not None
        )
    return {
        "target_ok": re.sub(r"[0-9]+个字符", "#", actual) == re.sub(r"[0-9]+个字符", "#", expected),
        "quantity_ok": quantity_ok,
        "digits_ok": numbers(text) == numbers(ref) if quantity else None,
        "negation_ok": ("不改后端" in actual and actual.count("不") == 1) if "不改后端" in ref else None,
        "tail_ok": actual.endswith(tail),
    }


def _failure(exc):
    return "timeout" if isinstance(exc, (TimeoutError, subprocess.TimeoutExpired)) else "error"


def _listener(decode):
    # Listener suppresses decoder errors. Keep just their category, and only
    # read or reset it when the single slot belongs to this probe and is idle.
    def observed(pcm):
        try:
            return decode(pcm)
        except Exception as exc:
            listener.failure = _failure(exc)
            raise

    listener = acoustic.Listener(observed)
    return listener


def _drain(listener, stats):
    """Only after the final trial. A late native return never changes its score."""
    start = perf_counter()
    stats["busy_at_end"] = listener.slot.locked()
    released = listener.slot.acquire(timeout=45)
    if released:
        listener.slot.release()
    stats["drain_ms"] = round((perf_counter() - start) * 1000, 3)
    stats["drained"] = released


def _prepare(startup):
    models = {}
    for key, load in (("caption", load_captions), ("first", load_decoder), ("second", acoustic.load_relistener)):
        stats = startup[key] = {}
        try:
            model, stats["load_ms"] = timed(load)
            _, stats["warmup_ms"] = timed(lambda: (model() if key == "caption" else model)(bytes(16000)))
            models[key] = _listener(model) if key == "second" else model
        except Exception as exc:  # Do not expose model paths or native error text.
            stats["failure"] = _failure(exc)
    return models


def _voices():
    # Prevent a missing voice from quietly turning into a system-default sample.
    listing = subprocess.check_output(["/usr/bin/say", "-v", "?"], text=True, timeout=10,
                                      stderr=subprocess.DEVNULL)
    names = {m[1].strip() for m in re.finditer(r"^(.+?)\s+zh[-_]CN\b", listing, re.M)}
    if "Tingting (Chinese (China mainland))" in names:
        names.add("Tingting")
    return names.intersection(VOICES)


def _decode(row, key, call):
    start = perf_counter()
    try:
        text = call()
        if text and text.isprintable() and norm(text):
            row[key] = text
        else:
            row["failures"][key] = "empty_or_rejected"
    except Exception as exc:
        row["failures"][key] = _failure(exc)
    finally:
        row[key + "_ms"] = round((perf_counter() - start) * 1000, 3)


def _recognize(row, item, models):
    turns = item["turns"]
    row["turns"] = len(turns)
    if not turns or not all(turns) or len(turns) != 1:
        row["failures"]["vad"] = "missing" if not turns else "truncated" if not all(turns) else "split"
        return
    pcm = base64.b64decode(turns[0], validate=True)
    if not pcm or len(pcm) % 2 or len(pcm) > MAX_PCM:
        row["failures"]["vad"] = "invalid_pcm"
        return
    row["duration_ms"] = len(pcm) / 32
    row["segments"] = sum(1 for _ in acoustic.segments(pcm))

    def last_caption():
        feed = models["caption"]()
        last = ""
        for chunk in item["chunks"]:
            last = feed(base64.b64decode(chunk, validate=True))
        return last

    if "caption" in models:
        _decode(row, "caption", last_caption)
    if "first" in models:
        _decode(row, "first", lambda: finalize(pcm, models["first"], lambda: None))
    if "second" not in models:
        return
    listener = models["second"]
    if not row["first"] or acoustic.excluded(row["first"]):
        row["failures"]["second"] = "no_safe_first"
    elif listener.slot.locked():
        row["failures"]["second"] = "busy"
    else:
        listener.failure = None
        _decode(row, "second", lambda: listener.read(pcm, row["first"], threading.Event(), long=True))
        budget_ms = 1000 * min(45, acoustic.WAIT * row["segments"])
        if row["second"] is None:
            row["busy_after"] = listener.slot.locked()
            if row["second_ms"] >= budget_ms:
                row["failures"]["second"] = "timeout"
            elif not row["busy_after"] and listener.failure:
                row["failures"]["second"] = listener.failure


def samples(startup=None):
    """Yield fixed ID pairs for in-memory Room replay. Discard audio before yielding."""
    startup = startup if startup is not None else {}
    models = _prepare(startup)
    try:
        voices = _voices()
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        startup["voice_listing"] = _failure(exc)
        voices = set()
    try:
        yield from _run(models, voices)
    finally:
        if "second" in models:
            _drain(models["second"], startup["second"])


def _run(models, voices):
    for key, (case, voice, rate) in PLAN.items():
        row = dict(id=key, case=case, reference=TEXTS[case].replace("/", ""),
                   first=None, second=None, caption=None, duration_ms=None, segments=None,
                   turns=None, failures={k: "unavailable" for k in LAYERS if k not in models})
        if voice not in voices:
            row["failures"]["capture"] = "voice_unavailable"
        elif models:
            try:
                _recognize(row, capture(TEXTS[case], voice, rate)[LEADS.index(0)], models)
            except (OSError, subprocess.SubprocessError, IndexError, KeyError, TypeError, ValueError) as exc:
                row["failures"]["capture"] = _failure(exc)
        yield row


def _metrics(rows, layer):
    times = sorted(r[layer + "_ms"] for r in rows if layer + "_ms" in r)
    stats = {
        "n": len(rows),
        "missing": sum(r["scores"][layer]["missing"] for r in rows),
        "timed": len(times),
        "p95_ms": times[math.ceil(.95 * len(times)) - 1] if times else None,
        "timeouts": sum(r["failures"].get(layer) == "timeout" for r in rows),
    }
    for key in ("chars", "errors", "deletions", "exact"):
        stats[key] = sum(r["scores"][layer][key] for r in rows)
    stats["cer"] = stats["errors"] / stats["chars"] if stats["chars"] else None
    for key in CHECKS:
        applicable = [r["scores"][layer][key] for r in rows if r["scores"][layer][key] is not None]
        stats[key] = {"correct": sum(applicable), "n": len(applicable)}
    return stats


def report(rows):
    """Only fixed IDs, timing, failure categories and scores may leave the probe."""
    details = {}
    pairs = dict.fromkeys(("paired", "incomplete", "different", "first_only_wrong",
                           "second_only_wrong", "both_wrong", "same_wrong"), 0)
    for row in rows:
        key = row["id"]
        if key not in PLAN or key in details or PLAN[key][0] != row["case"]:
            raise ValueError("Unexpected or repeated A15 sample")
        ref = norm(TEXTS[row["case"]].replace("/", ""))
        scores = {}
        for layer in LAYERS:
            text = norm(row[layer] or "")
            errors, deleted = align(ref, text)
            scores[layer] = dict(score(row["case"], row[layer]), chars=len(ref), errors=errors,
                                 deletions=deleted, exact=ref == text, missing=not text)
        first, second = row["first"], row["second"]
        if first and second:
            pairs["paired"] += 1
            pairs["different"] += first != second
            a, b = (all(scores[k][check] is not False for check in CHECKS) for k in ("first", "second"))
            pairs["first_only_wrong"] += not a and b
            pairs["second_only_wrong"] += a and not b
            pairs["both_wrong"] += not a and not b
            pairs["same_wrong"] += not a and not b and first == second
        else:
            pairs["incomplete"] += 1
        duration = row["duration_ms"]
        group = "missing" if duration is None else "short" if duration <= 12000 else "long"
        details[key] = {k: row[k] for k in ("duration_ms", "turns", "segments", "failures")}
        if "busy_after" in row:
            details[key]["busy_after"] = row["busy_after"]
        details[key].update(group=group, scores=scores,
                            different=first != second if first and second else None)
        details[key].update({k + "_ms": row[k + "_ms"] for k in LAYERS if k + "_ms" in row})
    if len(details) != len(PLAN):
        raise ValueError("A15 needs every planned sample including failures")
    groups = {}
    for name in ("all", "short", "long", "missing"):
        subset = [details[k] for k in details if name == "all" or details[k]["group"] == name]
        groups[name] = {k: _metrics(subset, k) for k in LAYERS}
    failures = Counter(f"{k}.{v}" for r in details.values() for k, v in r["failures"].items())
    return {"groups": groups, "pairs": pairs, "failures": dict(failures), "samples": details}


if __name__ == "__main__":
    startup = {}
    print(json.dumps(dict(startup=startup, **report(samples(startup)))))
