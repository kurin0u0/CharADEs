"""A local spoken challenge or a single-use dispatch receipt. Never persisted."""
import re
import secrets
from dataclasses import dataclass, replace

ACTIONS = {"确认编码": "approve", "确认运行": "run", "确认提交": "commit"}
PHASES = {"approve": "AWAITING_APPROVAL", "run": "AWAITING_RUN", "commit": "PREVIEW_ALIGN"}
DIGITS = str.maketrans("零一二三四五六七八九", "0123456789")
PHRASE = re.compile(r"(确认编码|确认运行|确认提交)(?:[，,]?([0-9]{4}))?[。.]?")


def reserved(text):
    # Reserve even negated, quoted and malformed attempts. Only a full match
    # below can authorize anything. Never pass them to the Spec compiler.
    compact = re.sub(r"[\s，,。.!！?？]", "", text)
    # A quoted UI label can itself be the subject of an edit.
    if re.fullmatch(r"(?:请)?(?:把|将)[「“]?(?:确认编码|确认运行|确认提交)[」”]?按钮(?:改|换|设).+", compact):
        return False
    return any(label in compact for label in ACTIONS)


def looks_like_code(text):
    # A missed action prefix or a single misheard syllable must not turn
    # the response to a challenge into a new requirement or spoken reply.
    compact = re.sub(r"[\s，,、。.!！?？]", "", text).translate(DIGITS)
    return bool(re.fullmatch("[0-9]+", compact) or re.search("[0-9]{4}", compact))


def parse(text):
    match = PHRASE.fullmatch(re.sub(r"\s+", "", text).translate(DIGITS))
    if match:
        return ACTIONS[match[1]], match[2]
    return None


@dataclass(frozen=True)
class Approval:
    session: str
    scope: str
    revision: int
    action: str
    turn: int
    expires: float
    code: str = ""
    proof: str = ""

    @classmethod
    def challenge(cls, session, scope, revision, action, turn, now):
        return cls(session, scope, revision, action, turn, now + 30, f"{secrets.randbelow(10000):04d}")

    def matches(self, session, scope, revision, action, turn, now):
        return (self.session == session and self.scope == scope and self.revision == revision
                and self.action == action and self.turn == turn and now < self.expires)

    def confirm(self, session, scope, revision, action, turn, now, digits):
        if self.code == digits and self.matches(session, scope, revision, action, turn - 1, now):
            return replace(self, turn=turn, expires=now + 5, code="", proof=secrets.token_hex(24))
        return None


def available(lab, action):
    """Called with the project lock. Phase is uniquely determined by action."""
    if (not lab.hands_free or lab.realtime != "local" or not lab.stream_notes
            or lab.phase != PHASES[action] or not lab.spec or lab.spec["question"]
            or action not in lab._actions()):
        return False
    if action == "run":
        return bool(lab.api_entry and lab.proposal)
    if action == "commit":
        return bool(lab.iteration and lab.diff and lab.runtime and lab.runtime.url and lab.applied == lab.spec)
    return True
