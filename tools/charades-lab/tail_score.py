"""#107 frozen, synthetic-only scoring. Do not emit readings or private fields."""

import math
import re
import unicodedata
from itertools import product

from acoustic_probe import align
from mandarin_probe import RATES, VOICES, norm, numbers
from natural_speech_bench import route
from natural_speech_probe import TEXTS as PUBLIC, _clauses, score as public_score

TEXTS = {
    "F1": "今天上午有雾，下午适合散步吗",
    "F2": "周末去郊外看鸟，沿着河边的小路走到木桥。/回来时不要经过施工的路段，天黑以前回到营地",
    "F3": "先准备好茶壶和干净的杯子，把茶叶放在白瓷碗里，等水稍微放凉再冲泡，第一杯只倒七分满",
    "F4": "图书馆周三下午有读书会。/开场前十五分钟到楼下集合，带上借书证和铅笔，结束后把椅子摆回原来的位置",
    **PUBLIC,
}
PARTS = {
    "F1": ("今天上午有雾", "下午适合散步吗"),
    "F2": ("周末去郊外看鸟", "沿着河边的小路走到木桥", "回来时不要经过施工的路段", "回到营地"),
    "F3": ("准备好茶壶和干净的杯子", "把茶叶放在白瓷碗里", "等水稍微放凉再冲泡", "第一杯只倒七分满"),
    "F4": ("图书馆周三下午有读书会", "开场前十五分钟到楼下集合", "带上借书证和铅笔", "把椅子摆回原来的位置"),
}
PLAN = {f"{case}-{voice[0]}-{rate}": (case, voice, rate)
        for case, voice, rate in product(PARTS, VOICES, RATES)}
CONFIGS = (4, 2, 3, 6)
DIGIT = r"[0-9零〇一二两三四五六七八九十百千万]"
NUM = re.compile(DIGIT + "+")
NEGATION = re.compile("[不别別没沒无無未非甭莫勿毋禁否]")
# A raw number and its unit must end at a known boundary in this fixed corpus.
# Keep the weekday independent of the duration, even if the next word differs.
FIELDS = {
    "F3": ((r"第(?:一|1)杯", "只倒"), (r"只倒(?:七|7)分满", "")),
    "F4": ((r"周(?:三|3)", "的?下午"), (r"开场前(?:十五|15)分钟", "到楼下")),
    "V5": ((r"标题最多(?:十|10)个?(?:字符|字)", "不改后端|提示放在"),),
    "V6": ((r"备注最多(?:十五|15)个?(?:字符|字)", ""),),
    "V8": ((r"备注最多(?:二十|20)个?(?:字符|字)", "超过时"),),
}
MARKS = r"[+%٪‰‱/\\⁄−–—~±负-]"


def _field(pattern, suffix, compact):
    for m in re.finditer(pattern, compact):
        before = compact[max(0, m.start()-1):m.start()]
        # Compatibility normalization may veto a mark. It must never turn an
        # unsupported digit into a permitted spelling.
        if before.isnumeric() or re.search(MARKS, unicodedata.normalize("NFKC", before)):
            continue
        rest = compact[m.end():].lstrip("，,。；;、！？!?.")
        if not rest or (suffix and re.match(suffix, rest)):
            return True
    return False


def _canonical(text):
    def number(match):
        values = numbers(match[0])
        return str(values[0]) if len(values) == 1 else match[0]
    return NUM.sub(number, norm(text))


def score(case, text):
    ref, text = TEXTS[case].replace("/", ""), text or ""
    errors, deleted = align(norm(ref), norm(text))
    separated = re.sub(rf"(?<={DIGIT})\s+(?={DIGIT})", "\ufffd", text)
    compact = "".join(separated.split())
    fields = [_field(p, suffix, compact) for p, suffix in FIELDS.get(case, ())]
    valid = (all(fields) and numbers(text) == numbers(ref)
             and not (fields and re.search(MARKS, unicodedata.normalize("NFKC", compact)))
             and all(c.isascii() or not c.isnumeric() or NUM.fullmatch(c) for c in text))

    def local_valid(part):
        # F4 has two independent fields. An incorrect duration must not poison
        # a correct weekday. F3's ordinality and portion share the same clause.
        if not numbers(part):
            return True
        if case == "F4":
            return fields[0 if "周" in part else 1]
        return valid

    clauses = re.split("[，。]", ref)
    head, tail = clauses[1 if case == "V2" else 0], clauses[-1]
    if case in PARTS:
        clean = _canonical
        checks = {}
        cursor = 0
        for i, part in enumerate(PARTS[case]):
            start = clean(text).find(clean(part), cursor)
            checks[f"part{i}"] = start >= 0 and local_valid(part)
            if start >= 0:
                cursor = start + len(clean(part))
        checks["negation"] = NEGATION.findall(norm(text)) == NEGATION.findall(norm(ref))
        if case == "F2":
            checks["negation"] &= "不要经过施工的路段" in norm(text)
    else:
        clean = _clauses
        checks = {k: v for k, v in public_score(case, text).items() if v is not None}
        if "quantity_ok" in checks:
            valid = checks["quantity_ok"] = valid and checks["quantity_ok"]
    for i, passed in enumerate(fields):
        checks[f"field{i}"] = passed
    checks["quantity"] = bool(text) and valid
    checks["head"] = clean(text).startswith(clean(head)) and local_valid(head)
    checks["tail"] = clean(text).endswith(clean(tail)) and local_valid(tail)
    if not text:
        checks = dict.fromkeys(checks, False)
    return dict(checks=checks, ok=all(checks.values()) and clean(text) == clean(ref),
                errors=errors, deletions=deleted, chars=len(norm(ref)))


ROUTES = {"same": ("ok", "wrong"), "first": ("ok", "wrong"), "second": ("ok", "wrong"),
          "fallback": ("ok", "wrong"), "conflict": ("repeat",),
          "number": ("question",), "unit": ("question",), "both": ("question",)}


def row(key, first, second, status, wait_ms):
    case = key[:2]
    paths = {}
    for name in ("Chat", "Notes"):
        choice, value = route(first, second, name == "Notes")
        if choice not in ROUTES:
            raise ValueError("Unsafe or incomplete route")
        if value is not None:
            outcome = "ok" if score(case, value)["ok"] else "wrong"
        elif choice == "conflict":
            outcome = "repeat"
        elif choice in ("both", "number", "unit"):
            outcome = "question"
        else:
            raise ValueError("Missing routed text")
        if outcome not in ROUTES[choice]:
            raise ValueError("Unexpected routed text")
        paths[name] = dict(choice=choice, outcome=outcome)
    return dict(id=key, status=status, wait_ms=wait_ms, paths=paths,
                first=score(case, first), second=score(case, second))


def p95(items):
    return sorted(items)[math.ceil(.95 * len(items)) - 1]


def verify_record(item):
    trace = item.get("trace", {})
    wait = trace.get("wait_ms")
    check = trace.get("check_ms")
    if (type(wait) not in (int, float) or not math.isfinite(wait) or wait < 0
            or type(item.get("wait_ms")) not in (int, float) or item["wait_ms"] != wait
            or (check is not None and (type(check) not in (int, float) or not 0 <= check <= wait))
            or trace.get("status") != item["status"] or trace.get("drained") is not True
            or trace.get("cancel_ms") is not None or trace.get("worker_exited") is False
            or (trace.get("acquire_ms") is not None and trace.get("released") is False)
            or item.get("final_matches") is False):
        raise ValueError("Missing or inconsistent timing, validity or release evidence")
    for path in ("Chat", "Notes"):
        route_info = item.get("paths", {}).get(path, {})
        if route_info.get("outcome") not in ROUTES.get(route_info.get("choice"), ()):
            raise ValueError("Unsafe or incomplete route")


def summary(run, r):
    rows = run["rows"]
    if [x["id"] for x in rows] != (list(PLAN) if r == 1 else list(reversed(PLAN))):
        raise ValueError("Incomplete or reordered screen")
    for item in rows:
        verify_record(item)
        if item["status"] not in ("ok", "timeout", "busy", "rejected", "missing", "error"):
            raise ValueError("Unmeasured request")
    if not all(math.isfinite(run[k]) and run[k] > 0 for k in ("cpu_s", "rss_bytes")):
        raise ValueError("Missing process evidence")
    return dict(n=len(rows), cpu_s=run["cpu_s"], rss_bytes=run["rss_bytes"],
                timeouts=sum(x["status"] == "timeout" for x in rows),
                p95_ms=p95([x["wait_ms"] for x in rows]),
                **{k: sum(x["second"][k] for x in rows) for k in ("errors", "deletions", "chars")})


def regressions(a, b, left, right):
    reasons = []
    for k in ("errors", "deletions", "timeouts"):
        if b[k] > a[k]:
            reasons.append(k)
    if b["p95_ms"] - a["p95_ms"] > 20:
        reasons.append("p95")
    if b["cpu_s"] > a["cpu_s"] * 1.05:
        reasons.append("cpu")
    if b["rss_bytes"] > a["rss_bytes"] + 16 * 2**20:
        reasons.append("rss")
    for old, new in zip(left, right, strict=True):
        key = new["id"]
        if new["status"] != "ok" and new["status"] != old["status"]:
            reasons.append(key + ":" + new["status"])
        for field, passed in old["second"]["checks"].items():
            if passed and not new["second"]["checks"][field]:
                reasons.append(key + ":" + field)
        for path in ("Chat", "Notes"):
            outcome = new["paths"][path]["outcome"]
            if outcome != "ok" and outcome != old["paths"][path]["outcome"]:
                reasons.append(f"{key}:{path}:{outcome}")
    return reasons


def choose(runs):
    if set(runs) != set(product((1, 2), CONFIGS)):
        raise ValueError("Need both rounds and every configuration")
    stats = {(r, t): summary(run, r) for (r, t), run in runs.items()}
    passed, excluded = {}, {}
    for t in CONFIGS[1:]:
        reasons, gains = [], []
        for r in (1, 2):
            a, b = stats[r, 4], stats[r, t]
            gains.append((b["timeouts"] < a["timeouts"], b["p95_ms"] - a["p95_ms"] < -20))
            problems = regressions(a, b, runs[r, 4]["rows"], runs[r, t]["rows"])
            reasons.extend(f"R{r}:{why}" for why in problems)
        if not any(all(pair) for pair in zip(*gains)):
            reasons.append("no_repeatable_gain")
        if reasons:
            excluded[t] = reasons
        else:
            passed[t] = [max(stats[r, t][k] for r in (1, 2)) for k in ("timeouts", "p95_ms", "cpu_s")]
    for index, gap in enumerate((0, 20, 0)):
        if passed:
            limit = min(x[index] for x in passed.values()) + gap
            passed = {t: x for t, x in passed.items() if x[index] <= limit}
    return dict(winner=min(passed, default=None), excluded=excluded,
                totals={f"R{r}-{t}": v for (r, t), v in stats.items()})
