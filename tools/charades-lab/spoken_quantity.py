"""Resolve one disputed speech quantity, independently of project state."""

import re
from dataclasses import dataclass

import acoustic

# Only explicitly comparable units can occupy the same position. Match longest
# first so e.g. 字节 is never parsed as 字 followed by an unrelated 节.
_TEXT_UNITS = ("字符", "字节")
_GROUPS = (
    _TEXT_UNITS,
    ("毫秒", "秒", "分钟", "小时", "天", "周", "个月", "年"),
    ("毫米", "厘米", "米", "公里"),
    ("像素",),
    ("行",),
    ("条",),
    ("页",),
    ("次",),
    ("个",),
    ("项",),
    ("人",),
    ("元",),
)
_FAMILY = {unit: group for group in _GROUPS for unit in group}
_ALIAS = {
    "字": "字符",
    "个字": "字符",
    "个字符": "字符",
    "个字节": "字节",
    "秒钟": "秒",
    "个小时": "小时",
    "个像素": "像素",
}
_UNITS = sorted(_FAMILY.keys() | _ALIAS.keys(), key=len, reverse=True)
_UNIT = re.compile("|".join(_UNITS))
# These are possible recognition errors, never valid answers. They can
# locate a question only when the other reading supplies a real text unit.
_UNCERTAIN = {"字服", "字福", "紫符", "个字服", "个字福", "个紫符"}
_HEARD_UNIT = re.compile(
    "|".join(sorted(_UNCERTAIN.union(_UNITS), key=len, reverse=True))
)
_NUM = re.compile(r"[零〇一二两兩三四五六七八九十百千万萬亿億\d]+")
# ASR may omit punctuation. Prove the clause boundaries with the full
# request grammar before comparing either optional discourse marker.
_NEUTRAL_LIMIT = re.compile(
    rf"(?P<lead>[嗯呃][，,]?)?{acoustic.FIELD}最多(?P<count>{_NUM.pattern})个?字符?"
    r"(?:[，,]?不改后端)?(?:[，,]?提示(?P<particle>就)?放在输入框下方)?。?"
)
_FILLER = re.compile(
    r"一下(?!午)|(?<=[加增给设做有])一个(?:提醒|需求|问题|想法|功能|按钮|输入框"
    r"|(?:长度|字数)?(?:限制|上限)|(?:红色|超长)?提示)"
)
_AMBIGUOUS = re.compile(
    r"[?？吗嗎或幺半几约±~～+−﹣—－<>≤≥%％/-]|还是|大概|差不多|左右|估计|分之"
)
_CANCEL = re.compile(
    r"(?:算了|不用了|不用改了|不改了|取消(?:这次|这句|本次)?(?:补充|修改|订正|追问)?|这句作废)吧?"
)
_CHANGED = re.compile(
    r"(?:我们|我想|先)?(?:换一?个(?:话题|需求)|聊点别的|另外一个需求|另一个问题|新需求)"
)
_LEAD = re.compile(
    r"^(?:嗯|呃)?[，, ]*(?:那个)?"
    r"(?:我(?:刚才)?说的是|我想的是|我是说|改成|改为|换成|那就|就[用是按]?|是|用|按)?"
)
_END = re.compile(r"(?:就行了?|就好|就可以了?|来算)?[吧啊呀]?[。！! ]*$")


def _integer(value):
    # Use the same bounded integer grammar as the downstream Spec compiler.
    # Import here because clarify imports realtime, which uses this module.
    from clarify import EXACT_COUNT

    if not EXACT_COUNT.fullmatch(value):
        return None
    if value.isascii():
        return int(value)
    total = digit = 0
    for char in value.replace("两", "二"):
        if char in "十百千":
            total += (digit or 1) * {"十": 10, "百": 100, "千": 1000}[char]
            digit = 0
        else:
            digit = "零一二三四五六七八九".index(char)
    return total + digit


def _unit(raw):
    return _ALIAS.get(raw, raw)


@dataclass(frozen=True)
class _Quantity:
    before: str
    number: str
    space: str
    unit: str
    after: str


def _quantity(text):
    # A separately spoken command must not become part of the repaired prose.
    if any(
        acoustic.excluded(part)
        for part in re.split(r"[，,。；;]", text)
        if part.strip()
    ):
        return None
    # Never drop arbitrary occurrences of 一 when counting quantities. Only
    # ignore identical, unambiguous discourse markers outside the shared span.
    spans = [
        m
        for m in _NUM.finditer(text)
        if not (m[0] == "一" and _FILLER.match(text, m.start()))
    ]
    if len(spans) != 1 or _integer(spans[0][0]) is None or _AMBIGUOUS.search(text):
        return None
    number = spans[0]
    before, rest = text[: number.start()], text[number.end() :]
    unit = _HEARD_UNIT.match(rest.lstrip())
    space = rest[: len(rest) - len(rest.lstrip())] if unit else ""
    after = rest[len(space) + unit.end() :] if unit else rest
    if not unit and after.strip(" 。") and not re.match(r"[，,。；; ]", after):
        return None
    if re.search(r"[正负負.．点]\s*$", before) or re.match(
        r"\s*(?:多(?!了)|余|至|到(?!期))", after
    ):
        return None
    return _Quantity(before, number[0], space, unit[0] if unit else "", after)


def _answer(text):
    value = _LEAD.sub("", _END.sub("", text.strip())).strip()
    as_unit = value.startswith("单位是") or value.endswith("为单位")
    if as_unit:
        body = value.removeprefix("单位是").removesuffix("为单位").strip()
    else:
        body = value.removeprefix("数字是").strip()
    number = _NUM.match(body)
    if number and _integer(number[0]) is None:
        return None
    rest = body[number.end() :].strip() if number else body
    if (as_unit and not rest) or (value.startswith("数字是") and not number):
        return None
    if (not number and not rest) or (rest and not _UNIT.fullmatch(rest)):
        return None
    return number[0] if number else "", rest


@dataclass(frozen=True)
class Gap:
    original: _Quantity
    need_number: bool
    need_unit: bool
    family: tuple[str, ...]

    @property
    def question(self):
        if self.need_number and self.need_unit:
            return "请只补充数字和单位。"
        return "请只补充数字。" if self.need_number else "请只补充单位。"

    def _fill(self, text):
        if not (answer := _answer(text)):
            return None
        number, unit = answer
        if self.need_number:
            if not number:
                return None
        else:
            if number and _integer(number) != _integer(self.original.number):
                return None
            number = self.original.number
        if self.need_unit:
            if _unit(unit) not in self.family:
                return None
        else:
            known = _unit(self.original.unit)
            classifier = unit == "个" and known in _TEXT_UNITS
            if unit and not classifier and _unit(unit) != known:
                return None
            unit = self.original.unit
        return number, unit

    def complete(self, first, second):
        if acoustic.excluded(first) or acoustic.excluded(second):
            return "retry", ""
        if all(_CANCEL.fullmatch(t.strip(" 。")) for t in (first, second)):
            return "cancelled", ""
        if all(_CHANGED.match(t.strip()) for t in (first, second)):
            return "changed", ""
        a, b = self._fill(first), self._fill(second)
        if (
            not a
            or not b
            or _integer(a[0]) != _integer(b[0])
            or _unit(a[1]) != _unit(b[1])
        ):
            return "retry", ""
        old = self.original
        text = old.before + a[0] + old.space + a[1] + old.after
        if acoustic.excluded(text):
            return "retry", ""
        return "resolved", text


def _aligned(first, second):
    """Only a single aligned positive quantity can be patched by a short answer."""
    if acoustic.excluded(first) or acoustic.excluded(second):
        return None
    a, b = _quantity(first), _quantity(second)
    if (
        not a
        or not b
        or a.before != b.before
        or a.after.rstrip("。") != b.after.rstrip("。")
    ):
        return None
    left, right = _unit(a.unit), _unit(b.unit)
    family = _FAMILY.get(left or right, ())
    if left in _UNCERTAIN or right in _UNCERTAIN:
        if left not in _TEXT_UNITS and right not in _TEXT_UNITS:
            return None
        family = _TEXT_UNITS
    elif left and right and right not in family:
        return None
    number, unit = _integer(a.number) != _integer(b.number), left != right
    return Gap(a, number, unit, family)


def dispute(first, second):
    gap = _aligned(first, second)
    return gap if gap and (gap.need_number or gap.need_unit) else None


def same_value(first, second):
    gap = _aligned(first, second)
    return bool(gap and not gap.need_number and not gap.need_unit)


def explicit_limit(text):
    """A complete field limit, never a guess about ambiguous or missing words."""
    match = _NEUTRAL_LIMIT.fullmatch(text)
    return bool(match and _integer(match["count"]) is not None and not acoustic.excluded(text))


def neutral_difference(first, second):
    """Prove one harmless insertion without rewriting either transcript."""
    if acoustic.excluded(first) or acoustic.excluded(second):
        return False
    longer, shorter = sorted((first, second), key=len, reverse=True)
    match = _NEUTRAL_LIMIT.fullmatch(longer)
    if not match or _integer(match["count"]) is None:
        return False
    for marker in ("lead", "particle"):
        start, end = match.span(marker)
        if start >= 0 and longer[:start] + longer[end:] == shorter:
            return True
    return False


def changed_target(first, second):
    """A common count cannot justify silently changing its subject."""
    if first == second or not acoustic.NUMBER.search(first + second):
        return False
    a, b = _quantity(first), _quantity(second)
    return bool(a and b and a.before != b.before)
