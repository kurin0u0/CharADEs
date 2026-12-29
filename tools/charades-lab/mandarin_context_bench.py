"""Run paired local clarification on fixed synthetic speech. No microphone or paid API."""

import io
import json
import math
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import unicodedata
from itertools import islice, product
from pathlib import Path

BASE = "101f09617c6714b45fe8ff9470179a5e8557201d"
SCOPE = "src/Form.tsx\napi/index.ts"
ORDER = tuple(product(range(1, 7), ("Tingting", "Eddy"), (190, 245), (0, 1500)))


def prior(case):
    rule = "订单备注最多十个字符" if case in (3, 5) else ""
    return {
        "goal": "设置订单备注上限",
        "scope": SCOPE,
        "non_goals": "保留搜索",
        "behavior": rule,
        "acceptance": "检查输入上限，" + rule if rule else "",
        "question": "" if rule else "订单备注最多允许多少个字符？",
    }


def numbers(text):
    forms = {"十": "10", "十二": "12", "十五": "15"}
    return {
        forms.get(v, v)
        for v in re.findall(r"\d+|[零一二三四五六七八九十百千万两]+", text)
    }


def score(case, card):
    # Only the published card counts. Never credit suggestions in a question or reply.
    goal, rule, check = (
        unicodedata.normalize("NFKC", card[k])
        for k in ("goal", "behavior", "acceptance")
    )
    kept = (
        card["scope"] == SCOPE
        and "订单备注" in goal + rule
        and "保留搜索" in card["non_goals"]
    )
    ask = bool(card["question"])
    if case == 6:
        return kept and ask and not numbers(goal + rule + check), False, False, ask
    want = {("12", "12", "15", "10", "10")[case - 1]}
    exact = numbers(rule) == numbers(check) == want and numbers(goal) <= want
    limit = re.search(r"最多|上限|最大|不超过|限制|至多", rule)
    unit = re.search(r"字符|字数|字(?=$|[，。；])", rule) and "字节" not in rule + check
    correct = bool(
        kept
        and "订单备注" in rule
        and exact
        and limit
        and unit
        and (case == 5 or not ask)
    )
    return correct, case <= 4 and exact and not ask, case == 5 and not exact, ask


def measure(finals):
    from local_spec import DraftTurn
    from provider import LabError
    from realtime_local import local_model

    result = []
    with local_model() as model:
        model.clarify(["十个字"], prior(1), SCOPE, DraftTurn(1))  # Warm-up only.
        for i, ((case, *_), text) in enumerate(zip(ORDER, finals, strict=True), 2):
            old = prior(case)
            start = time.perf_counter()
            try:
                card, _, _ = model.clarify([text], old, SCOPE, DraftTurn(i))
            except (LabError, OSError, ValueError, RuntimeError):
                # Retain failed attempts in the denominator without logging model data.
                result.append((False, False, False, False, None))
                continue
            ms = round(1000 * (time.perf_counter() - start))
            result.append((*score(case, card or old), ms))
    return result


def summary(rows):
    correct, number, lost, asks, times = zip(*rows)
    warm = sorted(t for t in times if t is not None)
    return {
        "n": len(rows),
        "first": sum(correct),
        "per_case": [sum(correct[i : i + 8]) for i in range(0, 48, 8)],
        "numbers_of_32": sum(number),
        "negation_lost_of_8": sum(lost),
        "questions": sum(asks),
        "failed": len(rows) - len(warm),
        "p95_ms": warm[math.ceil(0.95 * len(warm)) - 1] if warm else None,
    }


def compare(before, after):
    pairs = [(x[0], y[0]) for x, y in zip(before, after, strict=True)]
    return {
        "baseline": summary(before),
        "candidate": summary(after),
        "gains": pairs.count((False, True)),
        "losses": pairs.count((True, False)),
    }


def baseline(finals):
    # Isolate imports in a subprocess at the pinned commit. Share the scorer, not the models.
    archive = subprocess.check_output(
        [
            "git",
            "--no-replace-objects",
            "archive",
            "--format=tar",
            BASE,
            "--",
            "*.py",
            ":!test_*.py",
        ],
        cwd=Path(__file__).parent,
    )
    with tempfile.TemporaryDirectory() as root:
        with tarfile.open(fileobj=io.BytesIO(archive)) as files:
            files.extractall(root, filter="data")
        shutil.copyfile(__file__, Path(root) / "mandarin_context_bench.py")
        run = "from mandarin_context_bench import measure; import json,sys; print(json.dumps(measure(json.load(sys.stdin))))"
        output = subprocess.check_output(
            [sys.executable, "-EBs", "-c", run],
            cwd=root,
            input=json.dumps(finals).encode(),
        )
        return json.loads(output)


if __name__ == "__main__":
    from mandarin_probe import iter_samples

    samples = list(islice(iter_samples(), len(ORDER)))
    if [(s["id"], s["voice"], s["rate"], s["lead_ms"]) for s in samples] != list(ORDER):
        raise SystemExit("Unexpected synthetic sample order")
    finals = [s["final"] for s in samples]
    print(json.dumps(compare(baseline(finals), measure(finals))))
