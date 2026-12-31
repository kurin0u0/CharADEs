"""A15. Pair the same synthetic decodes through two versions of Room and local Qwen."""

import io
import json
import math
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

import natural_speech_probe as probe
from local_spec import DraftTurn
from mandarin_probe import numbers, timed
from realtime import Room
from realtime_local import local_model

BASE = "bc99fc6bc5944e05e97a219b1e92b1b8738ae15b"
SCOPE = "form.tsx"
PATHS = ("Chat", "Notes")
CONTROLS = ("V5", "V6")


def route(first, second, notes):
    """Capture exactly the Chat argument or the Notes choice before inference."""
    if not first:
        return "missing", None
    lab = SimpleNamespace(
        realtime="local", voice_scope="a" * 24, lock=threading.RLock(), keep=False,
        lost=False, closing=threading.Event(), revision=1, phase="IDLE", iteration=0,
        selected=[SCOPE] if notes else [], task=None, stream_notes=True, hands_free=False,
    )
    called, events = [], []

    def record(turn, **kwargs):
        called.append(kwargs["text"])
        yield "收到"

    room = Room(lab, lambda pcm: first, record, captions=True)
    # Replay *post*-segmentation results, including failed second readings.
    room.relisten = SimpleNamespace(read=lambda *args, **kwargs: second)
    try:
        sid = room.open(1, "local", audio_only=True)
        ctx = room.begin(sid, 1, 1, chat=not notes, prefer=notes)
        room.stream(ctx, bytes(2), None, events.append, notes=notes, prefer=notes)
        done = events[-1]
        if room.approval or lab.task or lab.revision != 1 or "control" in done:
            return "control_or_action", None
        if "asr_question" in done:
            question = done["asr_question"]
            kind = "both" if "和" in question else "number" if "数字" in question else "unit"
            return ("unexpected_call" if called else kind), None
        if "asr_notice" in done:
            return ("unexpected_call" if called else done["asr_notice"]), None
        if not done.get("done") or len(called) != int(not notes):
            return "incomplete", None
        if notes:
            choice = done.get("relisten", {})
            if choice and choice.get("decision") != "use":
                return "incomplete", None
            text = choice.get("text", first)
        else:
            text, = called
        if text == first:
            return ("fallback" if not second else "same" if second == first else "first"), text
        return ("second", text) if text == second else ("unexpected_text", None)
    finally:
        room.close()


def interpret(model, n, text, notes):
    turn = DraftTurn(n)
    if notes:
        card, reply, _ = model.clarify([text], None, SCOPE, turn)
        return card, reply
    return None, "".join(model(turn, text=text, audio=b"", image=None, history=[], phase="IDLE", iteration=0))


def reading_ok(case, text):
    return all(value is not False for value in probe.score(case, text).values())


def asks_for_limit(case, question):
    owner = "备注" if case == "V2" else r"备注(?:和|、)输入框(?:分别|各)"
    return bool(re.fullmatch(
        rf"(?:请问[，, ]?)?{owner}(?:的)?(?:长度限制|最多允许|上限|最多)(?:是|为)?多少个?字符[?？]?",
        question,
    ))


def statement_ok(case, text):
    # CER normalization strips punctuation, but a question is not a statement.
    return not re.search("[?？]", text) and reading_ok(case, text)


def card_checks(case, card, reply):
    """Each field has a different role. Keep only pass flags, never its text."""
    missing = case in ("V2", "V7")
    question = card["question"]
    spoken = "草稿已更新。" + card["behavior"][:80] + "。请查看屏幕上的方案和下一步提示。"
    allowed = {"", "不改无关功能"}
    if case in ("V5", "V8"):
        allowed.add("不改后端")
    return {
        "scope": card["scope"] == SCOPE,
        "goal": statement_ok(case, card["goal"]),
        "non_goals": card["non_goals"] in allowed,
        "behavior": not card["behavior"] if missing else statement_ok(case, card["behavior"]),
        "acceptance": not card["acceptance"] if missing else statement_ok(case, card["acceptance"]),
        "question": asks_for_limit(case, question) if missing else not question,
        "reply": reply == question if question else reply == spoken or statement_ok(case, reply),
    }


def judge(case, card, reply, *, notes=False, evidence=None):
    """Strict lexical lower bound. Never give credit for mere keyword coverage."""
    if notes and not card:
        return "no_card"
    ref = probe.TEXTS[case].replace("/", "")
    checks = card_checks(case, card, reply) if card else {}
    if evidence is not None:
        evidence.update(checks)
    fields = [card[k] for k in ("goal", "behavior", "non_goals", "acceptance", "question")] if card else [reply]
    text = "。".join(fields)
    expected = set(numbers(ref))
    # A numeral in prose may be incidental. Treat it as unverified, never as evidence of success.
    values = set(numbers(text))
    missing = [obj for obj in ("标题", "备注", "搜索框", "输入框", "重名提示", "长度提示",
                               "米白色", "红色", "灰色", "蓝色") if obj in ref and obj not in text]
    if card and card["scope"] != SCOPE:
        return "scope"
    if values - expected:
        return "extra_number"
    if missing:
        return "missing_target_or_color"
    if expected and (not expected <= values or "字节" in text or not re.search(r"字符|个字(?=$|[，。])", text)):
        return "quantity_or_unit"
    if "不改后端" in ref and not re.search("不(?:要)?(?:修改|改动|改)后端|后端保持不变", text):
        return "negation"
    question = card["question"] if card else reply if re.search("[?？]|多少", reply) else ""
    if case in ("V2", "V7") and not re.search("多少|几个", question):
        return "no_limit_question"
    if case not in ("V2", "V7") and question:
        return "unexpected_question"
    if card:
        return "verified" if all(checks.values()) else "unverified"
    if case in ("V2", "V7"):
        if case == "V7":
            statement, _, question = reply.rpartition("。")
            if not statement_ok(case, statement):
                return "unverified"
        return "verified" if asks_for_limit(case, question) else "unverified"
    return "verified" if reading_ok(case, reply) else "unverified"


def trial(model, n, row, notes):
    case, first, second = (row[k] for k in ("case", "first", "second"))
    result = dict(passed=False, incomplete=not (first and second))
    start = perf_counter()
    try:
        way, text = route(first, second, notes)
    except Exception as exc:
        result["route"] = probe._failure(exc)
        return result
    finally:
        if first:
            result["decision_ms"] = round(1000 * (perf_counter() - start), 3)
    result["route"] = way
    if not text:
        return result
    result["checks"] = probe.score(case, text)
    result["delivered"] = reading_ok(case, text)
    result["wrong_choice"] = not result["delivered"] and any(reading_ok(case, t) for t in (first, second))
    if model is None:
        result["interpretation"] = "unavailable"
        return result
    start = perf_counter()
    try:
        card, reply = interpret(model, n, text, notes)
    except Exception as exc:  # Keep failed calls and their elapsed times in the plan.
        result["interpretation"] = probe._failure(exc)
        return result
    finally:
        result["model_ms"] = round(1000 * (perf_counter() - start), 3)
    evidence = {}
    result["interpretation"] = judge(case, card, reply, notes=notes, evidence=evidence)
    if evidence:
        result["card_checks"] = evidence
    result["passed"] = (not result["incomplete"] and result["delivered"]
                        and result["interpretation"] == "verified")
    return result


def measure(rows):
    startup = {}
    with ExitStack() as stack:
        try:
            model, startup["load_ms"] = timed(lambda: stack.enter_context(local_model()))
            for path in PATHS:
                _, startup[path + "_warmup_ms"] = timed(interpret, model, 1, "请把备注改成蓝色", path == "Notes")
        except Exception as exc:
            startup["failure"] = probe._failure(exc)
            model = None
        values = {path: {r["id"]: trial(model, n, r, path == "Notes") for n, r in enumerate(rows, 2)}
                  for path in PATHS}
    return dict(startup=startup, paths=values)


def baseline(rows):
    # Same harness and scoring for both versions. No checkout or running project is involved.
    archive = subprocess.check_output(
        ["git", "--no-replace-objects", "archive", "--format=tar", BASE, "--", "*.py", ":!test_*.py"],
        cwd=Path(__file__).parent,
    )
    with tempfile.TemporaryDirectory() as root:
        with tarfile.open(fileobj=io.BytesIO(archive)) as files:
            files.extractall(root, filter="data")
        for script in (__file__, probe.__file__):
            shutil.copy(script, root)
        command = "from natural_speech_bench import measure; import json,sys; print(json.dumps(measure(json.load(sys.stdin))))"
        data = subprocess.check_output(
            [sys.executable, "-EBs", "-c", command], cwd=root, input=json.dumps(rows).encode()
        )
        return json.loads(data)


def summary(rows):
    values = [rows[key] for key in probe.PLAN]
    stats = dict(n=len(values), passed=sum(r["passed"] for r in values),
                 routes=dict(Counter(r["route"] for r in values)),
                 delivered=dict(Counter(r["delivered"] for r in values if "delivered" in r)),
                 wrong_choice=sum(r.get("wrong_choice", False) for r in values),
                 interpretation=dict(Counter(r["interpretation"] for r in values if "interpretation" in r)))
    for field in ("decision_ms", "model_ms"):
        times = sorted(r[field] for r in values if field in r)
        stats[field] = dict(n=len(times), p95=times[math.ceil(.95 * len(times)) - 1] if times else None)
    for field in probe.CHECKS:
        scored = [r["checks"][field] for r in values if r.get("checks", {}).get(field) is not None]
        stats[field] = dict(n=len(scored), correct=sum(scored))
    return stats


def compare(rows):
    if [r["id"] for r in rows] != list(probe.PLAN):
        raise ValueError("A15 requires the complete frozen order")
    batch = [{k: r[k] for k in ("id", "case", "first", "second")} for r in rows]
    for case in CONTROLS:
        batch.append(dict(id=case, case=case, first=probe.TEXTS[case], second=probe.TEXTS[case]))
    old, new = baseline(batch), measure(batch)
    stats = {}
    for path in PATHS:
        a, b = old["paths"][path], new["paths"][path]
        stats[path] = dict(before=summary(a), after=summary(b),
                           gains=[i for i in probe.PLAN if not a[i]["passed"] and b[i]["passed"]],
                           losses=[i for i in probe.PLAN if a[i]["passed"] and not b[i]["passed"]])
    return dict(baseline=old, candidate=new, stats=stats)


if __name__ == "__main__":
    startup = {}
    rows = list(probe.samples(startup))
    print(json.dumps(dict(startup=startup, acoustic=probe.report(rows), **compare(rows))))
