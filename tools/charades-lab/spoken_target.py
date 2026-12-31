"""Compare the targets of ordinary, complete, numberless Mandarin requests."""

import re

# Parse only the two actions in ADR 0028. A pause inside a request is legal
# between constituents, not inside names, words, quoted copy or numbers.
_NAME = r"(?:标题|备注|长度提示|重名提示|搜索框|输入框)"
_JOIN = r"(?:和|、|与|以及|跟)"
_MORE = rf" *{_JOIN} *{_NAME}"
_PAUSE = r"[ ，,…]*+(?:[嗯呃][ ，,…]*+)?+"
_COLOR = r"[浅深亮暗]?(?:[红橙黄绿青蓝紫黑白灰粉棕金银橘]|天蓝|藏蓝|墨绿|米白|雾蓝)色"
_NEXT = r"(?:再|然后|接着|同时|另外|还有|还要|并且|并|最后|顺便)"
# An explicit list can supply possible referents before any edit. Require a
# complete presentation clause so that a location or a discussion of names
# does not become a candidate. Never bind the list itself to an action.
_ATTENTION = r"(?:(?:请|麻烦)?你?先?(?:看下|看看|看|留意|注意|关注) *)?"
_LAYOUT = r"(?:并排|并列|横排|竖排)(?:显示|排列|放着)?"
_PRESENT = (
    rf"(?:^|(?<=[，,。；;！!…])) *{_ATTENTION}(?:现在|这里|这儿|当前)?"
    rf"(?:(?:页面|界面|表单|屏幕)[上里中]?)?(?:有|能看到|显示着?)? *"
    rf"(?P<list>{_NAME}(?:{_MORE})+)"
    rf"(?: *(?:都|同时)?(?:在|可见|有|能看到|显示着?|存在|看得到|{_LAYOUT}))?"
    rf" *(?=$|[，,。；;！!…]|[把给])"
)
_CLAUSE = re.compile(
    rf"{_PRESENT}|"
    rf"(?P<verb>把|给){_PAUSE}"
    rf"(?P<targets>{_NAME}(?:{_MORE})*|它|那个|这个){_PAUSE}"
    rf"(?:改[成为]{_PAUSE}(?P<color>{_COLOR})|加(?:个)?(?:长度|字数)限制)"
    rf"(?:吧|就好|就行)?(?=$|[ ，,。；;！!…]|(?:{_NEXT})?(?:先)?[把给])"
)
_QUOTES = {"「": "」", "『": "』", "“": "”", "‘": "’", '"': '"', "'": "'"}


def _unquoted(text):
    """Skip quoted contents, retaining the delimiters as barriers for ^ and $."""
    ends = []
    start = 0
    for i, char in enumerate(text):
        if ends and char == ends[-1]:
            ends.pop()
            if not ends:
                start = i  # The closing quote still precedes the following words.
        elif char in _QUOTES:
            if not ends:
                yield text[start:i + 1]  # An opener, even unmatched, is not end of input.
            ends.append(_QUOTES[char])
    if not ends:
        yield text[start:]


def _bindings(text):
    seen = set()
    owners, colors = {}, {}
    for span in _unquoted(text):
        for match in _CLAUSE.finditer(span):
            if match["list"]:
                seen.update(re.findall(_NAME, match["list"]))
                continue
            verb = match["verb"]
            if (verb == "把") != bool(match["color"]):
                continue
            targets = frozenset(re.findall(_NAME, match["targets"]))
            if not targets:
                if len(seen) > 1:
                    return None  # A later pronoun has several possible owners.
                if not seen:
                    continue
                # The sole earlier candidate is local to this reading. Keep
                # its action so an explicit equivalent is not an added target.
                targets = frozenset(seen)
            owners.setdefault(verb, set()).update(targets)
            if match["color"]:
                colors.setdefault(match["color"], set()).update(targets)
            seen.update(targets)
    return owners, colors


def conflict(left, right):
    """Check action ownership, including swaps that leave the noun set unchanged."""
    a, b = _bindings(left), _bindings(right)
    if a is None or b is None:
        return True
    owners, colors = a
    other, shades = b
    # One shared operation anchors the comparison. Include *all* operations
    # from there, including a different action omitted at the end of a turn.
    if owners.keys() & other.keys() and owners != other:
        return True
    # A common color moved from one target to another, even if a different
    # color also changed. Reordering complete clauses or changing just one
    # target's shade (possibly to an existing shade) is not such a move.
    for color in colors.keys() & shades.keys():
        before, after = colors[color], shades[color]
        if before - after and after - before:
            return True
    return False
