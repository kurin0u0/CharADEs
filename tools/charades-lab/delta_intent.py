"""Whole-utterance whitelist. No correction, history, command or free-form fallback."""

import re
import unicodedata

import acoustic
from realtime import CONTROLS

COLORS = {"深蓝色": "deep_blue", "深绿色": "deep_green", "红色": "red"}
PAUSE = r"[ ,，]*"
PREFIX = (
    rf"(?:(?:嗯|请|不对){PAUSE})?(?:把{PAUSE})?刚才那(?:条|个)提示{PAUSE}"
    rf"(?:(?:的字|的文字颜色){PAUSE})?(?:改成|换成)"
)
KEEP = r"(?:别动其他提示|其他提示别动|别的提示都别改)。?"
REQUEST = re.compile(PREFIX + r"(深蓝色|深绿色|红色)" + PAUSE + KEEP)
CONTROL = tuple(word for group in CONTROLS.values() for word in group)


def parse_request(text):
    if not isinstance(text, str) or not text.strip() or not text.isprintable() or len(text) > 500:
        raise ValueError("unusable transcript")
    # Normalization is a veto only. No compacted string is ever accepted.
    compact = "".join(c for c in unicodedata.normalize("NFKC", text) if c.isalnum())
    if (acoustic.excluded(text, limit=500) or acoustic.SENSITIVE.search(compact)
            or any(word in compact for word in CONTROL)):
        return "ignored"
    if re.fullmatch(rf"改成{PAUSE}(?:十五还是五十个字|十五|15)。?", text):
        return "clarify_number"
    if acoustic.NUMBER.search(text):
        return "unsupported"
    match = REQUEST.fullmatch(text)
    if match:
        return COLORS[match[1]]
    if (re.fullmatch(r"把刚才那条提示改个颜色" + PAUSE + KEEP, text)
            or re.fullmatch(PREFIX + r"(?:深蓝色|深绿色|红色)" + PAUSE +
                            r"还是(?:深蓝色|深绿色|红色)" + PAUSE + KEEP, text)):
        return "clarify_color"
    return "unsupported"
