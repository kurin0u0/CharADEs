"""#107 frozen, synthetic-only scoring. Do not emit readings or private fields."""

import math
import re
import unicodedata
from functools import cache
from itertools import product

from acoustic_probe import align
from mandarin_probe import RATES, VOICES, norm, numbers
from natural_speech_bench import route
from natural_speech_probe import TEXTS as PUBLIC, _clauses, score as public_score
from tail_measure import is_target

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
NEGATION = re.compile(
    r"[不别別没沒无無未非甭莫勿毋禁否]|避免|拒[绝絕]|跳[过過]|取消|停止|撤[销銷]|"
    r"排除|省略|忽略|略[过過]|放[弃棄]|作[废廢]|免去|终止|終止"
)
# Match the raw value between cues from the fixed corpus. An absent
# neighbour is a sentence edge. None allows any context, "" only the edge.
# Keep common changes of time of day independent of the weekday check.
FIELDS = {
    "F3": ((r"第(?:一|1)杯", "泡", "只|倒"), (r"(?:七|7)分满", "倒", "")),
    "F4": ((r"周(?:三|3)", "馆", "的|又有|[上中下]午|[早晚]上|有|读书会"),
           (r"(?:十五|15)分钟", "前", "到")),
    "V5": ((r"标题最多(?:十|10)个?(?:字符|字)", None, "不改后端|提示放在"),),
    "V6": ((r"备注最多(?:十五|15)个?(?:字符|字)", None, ""),),
    "V8": ((r"备注最多(?:二十|20)个?(?:字符|字)", None, "超过时"),),
}


def _mark(c):
    # After NFKC, dash/connector punctuation and mathematical operators
    # include range marks, low lines and multiple spellings of +, − and ÷.
    return bool(c) and (c in "%٪‰‱\u0609\u060a٫٬*/\\⁓负負"
                        or unicodedata.category(c) in ("Pd", "Pc", "Sm"))


def _boundary(text, *, before_amount=False):
    # Outside a raw token ignore punctuation for the cue check. Keep signs
    # and numeric characters. Before a bare amount, single dots (including
    # middle dots) can be decimal marks even across pauses. Keep them as a
    # veto there, but not before an ordinal/weekday. An ellipsis is not one dot.
    context = []
    for char in text:
        glyph = char if char.isnumeric() else unicodedata.normalize("NFKC", char)
        if ((before_amount and glyph in (".", "·", "・", "‧", "\u2e31"))
                or any(_mark(c) or not unicodedata.category(c).startswith("P") for c in glyph)):
            context.append(glyph)
    return "".join(context)


def _field(pattern, prefix, suffix, compact):
    # No normalization or punctuation removal inside the number and unit.
    for m in re.finditer(pattern, compact):
        left = _boundary(compact[:m.start()], before_amount=m[0][0].isnumeric())
        right = _boundary(compact[m.end():])
        if (left[-1:].isnumeric() or _mark(left[-1:])
                or left.endswith(("正", "正数", "负数", "負數", "零下", "分之", "半"))
                or (left[-2:-1].isnumeric() and left[-1] in "至到点點")
                or right[:1].isnumeric() or _mark(right[:1])
                or right.startswith(("\ufffd", "半", "分之", "成", "个", "個", "倍"))
                or (right.startswith(("至", "到", "点", "點", "又")) and
                    (right[1:2].isnumeric() or right[1:].startswith(("半", "第", "周", "週"))))):
            continue
        if prefix and left and not left.endswith(prefix):
            continue
        if not right or (suffix and re.match(suffix, right)):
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
    fields = [_field(*boundary, compact) for boundary in FIELDS.get(case, ())]
    valid = (all(fields) and numbers(text) == numbers(ref)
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
                present=bool(text), heard_chars=len(norm(text)),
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
            if value != (second if choice == "second" else first):
                raise ValueError("Route and delivered text disagree")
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
    return dict(id=key, status=status, wait_ms=wait_ms, paths=paths, same_text=first == second,
                first=score(case, first), second=score(case, second))


def p95(items):
    return sorted(items)[math.ceil(.95 * len(items)) - 1]


def _ms(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _trace(item, status):
    """Only complete new evidence can select a configuration. No legacy defaults."""
    t = item["trace"]
    wait, begin, end = t["wait_ms"], t["drain_start_ms"], t["drain_end_ms"]
    if (not all(map(_ms, (item["wait_ms"], wait, begin, end, t["drain_ms"], t["budget_ms"])))
            or wait != item["wait_ms"] or not wait <= begin <= end <= begin + 45000
            or not math.isclose(end - begin, t["drain_ms"], abs_tol=1e-6)
            or t["status"] != status or t["drained"] is not True or t["cancel_ms"] is not None):
        raise ValueError("Missing or inconsistent wait, cancellation or cleanup")
    acquire, start, check = t["acquire_ms"], t["start_ms"], t["check_ms"]
    release, held = t["release_ms"], t["occupancy_ms"]
    failure, failed = t["failure"], t["failure_ms"]
    spans, exited = t["spans"], t["worker_exited"]
    if status == "busy":
        if (any(v is not None for v in (acquire, start, check, release, held, failure, failed, exited))
                or t["released"] is not False or t["late"] is not False or spans != [] or t["budget_ms"]):
            raise ValueError("Busy read cannot own a slot or worker")
        return

    if (not all(map(_ms, (acquire, start, check, release, held)))
            or not acquire <= start <= check <= wait or not start <= release <= end
            or t["released"] is not True or t["late"] is not (release > wait)
            or not math.isclose(held, release - acquire, abs_tol=1e-6)):
        raise ValueError("Inconsistent slot lifetime")
    if failure is None:
        if failed is not None:
            raise ValueError("Unattributed failure")
    elif failure not in ("error", "rejected") or not _ms(failed) or not start <= failed <= release:
        raise ValueError("Invalid failure event")
    if exited is not True:
        # Only caller-side dispatch failure can release without a worker.
        if (exited is not None or spans != [] or failure != "error" or failed != release
                or release > wait or check != start):
            raise ValueError("Missing worker exit")
    elif failure is not None and not spans:
        raise ValueError("No decode evidence for worker failure")

    lengths = item["segment_samples"]
    if t["budget_ms"] != min(45000, 2000 * len(lengths)):
        raise ValueError("Changed budget")
    deadline = start + t["budget_ms"]
    if status == "timeout":
        if (wait < deadline or (failed is not None and failed < deadline)
                or (exited and check < deadline)):
            raise ValueError("Unproven deadline expiry")
    elif status in ("error", "rejected"):
        if failure != status or failed >= deadline or failed > wait:
            raise ValueError("Missing timely failure")
    elif status in ("ok", "missing"):
        if failure is not None or release > check or check >= deadline:
            raise ValueError("Invalid completion")
    else:
        raise ValueError("Unmeasured or invalidated request")

    previous = start
    actual = []
    for n, a, b in spans:
        if (type(n) is not int or not 0 < n <= 192000 or not _ms(a) or not _ms(b)
                or not previous <= a <= b <= release):
            raise ValueError("Invalid decode interval")
        actual.append(n)
        previous = b
    if spans and failure == "error" and not spans[-1][1] <= failed <= previous:
        raise ValueError("Decoder error outside the last decode")
    if spans and failure == "rejected" and failed < previous:
        raise ValueError("Rejection before the last decode ended")
    if status == "missing":
        if actual == lengths:
            raise ValueError("Spurious missing segment")
    elif actual != lengths[:len(actual)] or (status == "ok" and actual != lengths):
        raise ValueError("Inconsistent segment coverage")


@cache
def _empty(case):
    return score(case, None)


def _check_score(result, empty):
    """Only invariants derivable without retaining either reading."""
    checks = result["checks"]
    n, m = result["chars"], result["heard_chars"]
    errors, deleted = result["errors"], result["deletions"]
    if (not isinstance(checks, dict) or checks.keys() != empty["checks"].keys()
            or any(type(v) is not bool for v in checks.values())
            or type(result["present"]) is not bool or type(result["ok"]) is not bool
            or any(type(x) is not int or x < 0 for x in (n, m, errors, deleted))
            or n != empty["chars"] or deleted > n or errors > max(n, m)
            # Insertions equal m - n + deletions. Remaining edits are substitutions.
            or not 0 <= m - n + deleted <= errors - deleted
            or (result["ok"] and (not all(checks.values()) or not m))
            or (not result["present"] and result != empty)):
        raise ValueError("Invalid reading or edit counts")


def _check_delivery(item):
    empty = _empty(PLAN[item["id"]][0])
    first, second, same = item["first"], item["second"], item["same_text"]
    for result in (first, second):
        _check_score(result, empty)
    if "caption" in item:
        _check_score(item["caption"], empty)
    ok = item["status"] == "ok"
    if (not first["present"] or ok != second["present"] or (not ok and second != empty)
            or type(same) is not bool or (same and first != second)):
        raise ValueError("Missing or contradictory reading")
    for path in ("Chat", "Notes"):
        routed = item["paths"][path]
        choice, outcome = routed["choice"], routed["outcome"]
        if (outcome not in ROUTES.get(choice, ()) or (choice == "fallback") != (not ok)
                or (choice == "same") != same):
            raise ValueError("Unsafe or inconsistent route")
        if outcome in ("ok", "wrong"):
            selected = second if choice == "second" else first
            if (outcome == "ok") != selected["ok"]:
                raise ValueError("Outcome contradicts selected reading")


def verify_record(item):
    try:
        lengths = item["segment_samples"]
        if (item["final_matches"] is not True or type(item["final_samples"]) is not int
                or not isinstance(lengths, list) or not lengths
                or any(type(n) is not int or not 0 < n <= 192000 for n in lengths)
                or sum(lengths) != item["final_samples"]
                or (len(lengths) > 1 and sum(lengths[-2:]) <= 192000)):
            raise ValueError("Unverified source or segment boundaries")
        _trace(item, item["status"])
        _check_delivery(item)
    except (KeyError, TypeError, OverflowError) as error:
        raise ValueError("Incomplete trial evidence") from error


def summary(run, r):
    rows = run["rows"]
    if [x["id"] for x in rows] != (list(PLAN) if r == 1 else list(reversed(PLAN))):
        raise ValueError("Incomplete or reordered screen")
    for item in rows:
        verify_record(item)
    if not all(_ms(run[k]) and run[k] > 0 for k in ("cpu_s", "rss_bytes")):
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
    reference = {x["id"]: x["segment_samples"] for x in runs[1, 4]["rows"]}
    if any(x["segment_samples"] != reference[x["id"]] for run in runs.values() for x in run["rows"]):
        raise ValueError("Non-comparable final input")
    if not any(map(is_target, reference.values())):
        raise ValueError("No target coverage")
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
