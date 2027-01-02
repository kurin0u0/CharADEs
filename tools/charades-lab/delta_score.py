"""Independent, bounded scoring for the frozen synthetic speech set, never used to route."""

import re

from delta_fixture import card

# Longest legal component first. Punctuation inside these units is NOT free.
PARTS = re.compile(
    r"刚才那条提示|刚才那个提示|的文字颜色|的字|(?:换成|改成)(?:深蓝色|深绿色|红色)|"
    r"别动其他提示|其他提示别动|别的提示都别改|嗯|请|不对|把"
)


def pause_match(reference, actual):
    plain = re.sub("[ ,，]", "", reference.removesuffix("。"))
    units = []
    while plain:
        token = PARTS.match(plain)
        if token:
            units.append(re.escape(token[0]))
            plain = plain[token.end():]
        else:
            # Out-of-grammar units have only the breaks in the reference.
            units = [re.escape(word) for word in re.split("[ ,，]+", reference.removesuffix("。"))]
            break
    return bool(re.fullmatch("[ ,，]*".join(units) + "。?", actual))


def score_speech(case, actual):
    """Score exact text, pause-only changes and conservative meaning separately."""
    if actual == case.speech:
        return "exact", True
    if pause_match(case.speech, actual):
        return "pause", True
    # A closed list for this corpus. Never remove negation, punctuation in a
    # number, a correction or the suffix of an otherwise valid request.
    ref = case.speech
    options = [ref]
    for old, new in (
        ("刚才那条提示", "刚才那个提示"), ("换成深蓝色", "改成深蓝色"),
        ("换成深绿色", "改成深绿色"), ("别动其他提示", "其他提示别动"),
        ("其他", "其它"), ("嗯，", ""), ("请把", "把"),
        ("一二三四", "1234"), ("十五还是五十个字", "15还是50个字"),
        ("十五", "15"), ("1.5秒", "一点五秒"), ("API", "api"),
    ):
        for text in tuple(options):
            if old in text:
                options.append(text.replace(old, new))
            elif new and new in text and old != "十五":
                options.append(text.replace(new, old))
    if any(pause_match(text, actual) for text in options[1:]):
        return "equivalent", True
    for category, keys in (
        ("control", ("先停下", "确认运行", "确认提交", "确认编码")),
        ("negation", ("别", "不对", "也动", "都改")),
        ("color", ("深绿色", "深蓝色", "红色")),
        ("number", ("1.5", "-15", "15%", "10到20", "十五", "五十", "一二三四")),
    ):
        if any(ref.count(word) != actual.count(word) for word in keys):
            return category, False
    return "unverified", False


def expected_card(case):
    if case.kind != "target":
        raise ValueError("no eligible change")
    label = {"length": "超长", "duplicate": "重名"}[case.scene]
    color = {"deep_green": "深绿色", "deep_blue": "深蓝色"}[case.outcome]
    expected = card(case.limit)
    for field in ("behavior", "acceptance"):
        expected[field] = expected[field].replace(label + "提示文字为红色", label + "提示文字为" + color)
    return expected
