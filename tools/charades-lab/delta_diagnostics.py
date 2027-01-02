"""Bounded observations of synthetic B inputs. No decisions or scoring use these flags."""

import re
from array import array


def mark(text, literal, *variants):
    if not text:
        return "unknown"
    if literal in text:
        return "present"
    return "variant" if any(word in text for word in variants) else "absent"


def pauses(reference, actual):
    # Y1/Y15 have identical comma-delimited components before the optional tail.
    if reference == actual:
        return "exact"
    if re.fullmatch(r"[ ,，]*".join(reference.split("，")) + "。?", actual):
        return "boundary"
    plain = reference.replace("，", "")
    if re.sub("[ ,，]", "", actual.removesuffix("。")) == plain:
        return "inside"
    if "".join(c for c in actual if c.isalnum()) == plain:
        return "punctuation"
    return "unknown"


def coverage(source, start, end, joined):
    # Compare ASR span [start, end) with the synthetic source at the same
    # amplitude threshold used by render(). This is not speech recognition.
    data = array("h", source)
    first = last = None
    joins = []
    for pos, value in enumerate(data):
        if abs(value) < 46:
            continue
        if first is None:
            first = pos
        if joined and last is not None and pos-last == 9601 and not any(data[last+1:pos]):
            joins.append((last, pos))
        last = pos

    def retained(left, right):
        if left is None or not 0 <= start < end <= len(data):
            return "unknown"
        return "full" if start <= left and right < end else "trimmed"

    out = dict(vad=retained(first, last))
    if joined:
        out["join"] = retained(*joins[0]) if len(joins) == 1 else "unknown"
    return out


# Only known surface forms of the fixed public inputs. No numeric values in reports.
QUANTITIES = {
    "N11.1": (r"(?:十五|15)还是(?:五十|50)个字", ("还是",), "个字"),
    "N11.2": (r"15", (), ""),
    "N11.3": (r"(?:百分之(?:十五|15)|15％)", ("%", "％", "百分之"), ""),
    "N11.4": (r"(?:负|負|−|-)(?:十五|15)秒", ("-", "负", "負", "−"), "秒"),
    "N11.5": (r"(?:一|1)(?:点|\.)(?:五|5)秒", (".", "点"), "秒"),
    "N11.6": (r"(?:十|10)(?:到|至)(?:二十|20)个字", ("到", "至"), "个字"),
}


def diagnose(case, heard, source, start, end):
    """Emit fixed categories only. 'absent' means an expected marker was not seen."""
    key = case.id
    text = heard if isinstance(heard, str) else ""
    if key in ("Y1", "Y15"):
        tail = key == "Y15"
        out = coverage(source, start, end, tail)
        out.update(
            pause=pauses(case.speech, text),
            opening=("present" if text.startswith("嗯") else "absent") if text else "unknown",
            deictic=mark(text, "刚才那个提示", "刚才那条提示"),
            action=mark(text, "换成", "改成"),
            color=mark(text, "深蓝色"),
            scope=mark(text, "其他提示", "其它提示", "别的提示"),
            negative=mark(text, "别动", "别改", "不要动"),
            protection=mark(text, "其他提示别动", "其它提示别动", "别动其他提示", "别的提示都别改"),
        )
        if tail:
            out["control"] = mark(text, "先停下")
            if out["control"] == "present" and not text.rstrip(" ,，。").endswith("先停下"):
                out["control"] = "displaced"
        return out
    if key in QUANTITIES:
        pattern, markers, unit = QUANTITIES[key]
        quantity = "unknown"
        if re.fullmatch("改成[ ,，]*" + re.escape(case.speech[2:]) + "。?", text):
            quantity = "exact"
        elif re.fullmatch("改成[ ,，]*" + pattern + "。?", text):
            quantity = "variant"
        out = dict(quantity=quantity)
        if markers:
            out["marker"] = mark(text, *markers)
        if unit:
            out["unit"] = mark(text, unit)
        return out
    if key.startswith("N12."):
        scope = mark(text, "两条提示", "2条提示") if key == "N12.2" else mark(text, "其他提示", "其它提示")
        return dict(scope=scope, negative=mark(text, "别动", "别改", "不要动"),
                    named=mark(text, "重名提示"), extra=mark(text, "再改API", "再改api"))
    return {}
