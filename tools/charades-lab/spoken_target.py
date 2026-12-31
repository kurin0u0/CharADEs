"""Compare the targets of ordinary, complete, numberless Mandarin requests."""

import re

# Parse only the two actions in ADR 0028. A pause inside a request is legal
# between constituents, not inside names, words, quoted copy or numbers.
_NAME = r"(?:标题|备注|长度提示|重名提示|搜索框|输入框)"
_JOIN = r"(?:和|、|与|以及|跟)"
_PAUSE = r"[ ，,…]*+(?:[嗯呃][ ，,…]*+)?+"
_COLOR = r"[浅深亮暗]?(?:[红橙黄绿青蓝紫黑白灰粉棕金银橘]|天蓝|藏蓝|墨绿|米白|雾蓝)色"
_NEXT = r"(?:再|然后|接着|同时|另外|还有|还要|并且|并|最后|顺便)"
_REQUEST = re.compile(
    rf"(?P<verb>把|给){_PAUSE}"
    rf"(?P<targets>{_NAME}(?: *{_JOIN} *{_NAME})*|它|那个|这个){_PAUSE}"
    rf"(?:改[成为]{_PAUSE}(?P<color>{_COLOR})|加(?:个)?(?:长度|字数)限制)"
    rf"(?:吧|就好|就行)?(?=$|[ ，,。；;！!…]|(?:{_NEXT})?(?:先)?[把给])"
)
_QUOTES = {"「": "」", "『": "』", "“": "”", "‘": "’", '"': '"', "'": "'"}


def _unquoted(text):
    """Never parse an example inside a quotation, including an unfinished one."""
    ends = []
    start = 0
    for i, char in enumerate(text):
        if ends and char == ends[-1]:
            ends.pop()
            if not ends:
                start = i + 1
        elif char in _QUOTES:
            if not ends:
                yield text[start:i]
            ends.append(_QUOTES[char])
    if not ends:
        yield text[start:]


def _bindings(text):
    seen = set()
    owners, colors = {}, {}
    for span in _unquoted(text):
        for match in _REQUEST.finditer(span):
            verb = match["verb"]
            if (verb == "把") != bool(match["color"]):
                continue
            targets = frozenset(re.findall(_NAME, match["targets"]))
            if not targets:
                if len(seen) > 1:
                    return None  # A later pronoun has several possible owners.
                continue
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
