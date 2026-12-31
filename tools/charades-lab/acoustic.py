"""A second, offline reading of an ordinary utterance. Never an action source."""

import re
import threading
import time
import unicodedata
from array import array
from sys import byteorder

import voice_approval
from streaming_asr import MAX_PCM, WINDOW

WAIT = 2.0
MAX_AUDIO = 12 * 32000

# Both readings must name the same object and the very same digits.
# Optional filler recovery is confined to affirmative requests.
FIELD = r"(?:标题|任务名称|备注|名称|内容|输入框|搜索框|描述|昵称|正文)"
COUNT = re.compile(
    rf"(?:那个|那就|就)?(?:请)?(?:(?:把|给)?{FIELD})?"
    r"(?:改成|改为|换成|最多|上限|长度限制|字数限制)?"
    r"(?:[1-9][0-9]{0,2}|[一二两三四五六七八九十百零]{1,5})个?字符?(?:吧|就行|就好|以内)?"
)
LIMIT = re.compile(rf"(?:请)?(?:给|为){FIELD}加(?:个)?(?:字数|长度)限制吧?")
_TARGET = r"(?P<target>标题|备注|长度提示|重名提示|搜索框|输入框)"
_COLOR = r"[浅深亮暗]?(?:[红橙黄绿青蓝紫黑白灰粉棕金银]|天蓝|藏蓝|墨绿)色"
_TARGET_REQUESTS = (
    re.compile(rf"把{_TARGET}(?P<change>改成{_COLOR})"),
    re.compile(rf"给{_TARGET}(?P<change>加个长度限制)"),
)
NUMBER = re.compile(r"[零〇一二两兩三四五六七八九十百千万萬亿億\d]")
# Negation can be part of a filter (未完成), not just a command prefix.
PROTECTED = re.compile(
    r"[不别別没沒无無未非甭莫勿毋免禁撤停否吗嗎或?？]|取消|算了|拒[绝絕]|排除|作[废廢]"
)
DIRECTION = re.compile(
    "左|右|上|下|前|后|後|顶部|底部|中间|中間|正面|背面|东|西|南|北|内|外"
)
SENSITIVE = re.compile(
    "确认|批准|提交|运行|编码|回滚|撤销|删除|移除|清空|保留|保持|跳过|忽略|无需|取消|退出|结束|禁止|切勿|先别"
)
QUALIFIER = re.compile(
    r"[+\-−负負正<>≤≥]|至多|至少|最少|最多|上限|下限|超过|少于|大于|小于|高于|低于|大约|大概|左右|一半|百分之"
)


def excluded(text, *, limit=1500):
    from realtime import note_command, review_only

    if (
        not isinstance(text, str)
        or not text.strip()
        or len(text) > limit
        or not text.isprintable()
    ):
        return True
    compact = "".join(c for c in unicodedata.normalize("NFKC", text) if c.isalnum())
    digits = compact.translate(voice_approval.DIGITS).translate(
        str.maketrans("幺〇两兩", "1022")
    )
    return bool(
        not compact
        or note_command(compact)
        or review_only(compact)
        or any(label in compact for label in voice_approval.ACTIONS)
        or re.search(r"\d{4}", digits)
    )


def _quantities(text):
    # Retain the *entire* suffix from the first digit. This covers arbitrary
    # units, decimals, ranges, multiple values and their relationship.
    number = NUMBER.search(text)
    if number:
        return QUALIFIER.findall(text[: number.start()]), text[number.start() :]


def _target_conflict(left, right):
    """Only compare explicit targets of the same complete, numberless request."""
    for pattern in _TARGET_REQUESTS:
        a, b = pattern.fullmatch(left), pattern.fullmatch(right)
        if a and b:
            return a["change"] == b["change"] and a["target"] != b["target"]
    return False


def decide(first, second, *, prefer=False):
    """Compare complete readings. Return the audio hypothesis, never a rewrite."""
    if first == second or excluded(first) or excluded(second):
        return None
    original, other = (t.strip().rstrip("。") for t in (first, second))
    if original == other:
        return None
    left, right = (re.sub(r"^[嗯呃][，, ]?", "", t) for t in (original, other))
    # Use only attested, bounded repairs, never an unconstrained alternative.
    if COUNT.fullmatch(right) or LIMIT.fullmatch(right):
        repair = re.sub("字[福服]|紫符", "字符", left)
        repair = re.sub("长[入数]?限制", "长度限制", repair)
        if repair == right and (left != right or (original == left and other != right)):
            return {"text": second, "decision": "use"}
    if left != right and (
        PROTECTED.search(left + right) or _quantities(left) != _quantities(right)
    ):
        return {"text": second, "decision": "repeat"}
    # The person may choose AED as the recognizer for ordinary prose only.
    # Never change which object a quantity governs, even if the value agrees.
    if prefer and left != right and not NUMBER.search(left + right):
        if _target_conflict(left, right) or any(
            rule.findall(left) != rule.findall(right) for rule in (QUALIFIER, DIRECTION)
        ):
            return {"text": second, "decision": "repeat"}
        if not SENSITIVE.search(left + right):
            return {"text": second, "decision": "use"}
    return None


def segments(pcm):
    """Split PCM16LE at quiet 60 ms valleys, without overlapping or dropping samples."""
    start = 0
    while len(pcm) - start > MAX_AUDIO:
        # The search stays between 8 and 10 s, leaving at least 2 s of tail.
        offset = start + 400 * WINDOW
        samples = array("h", pcm[offset : offset + 100 * WINDOW])
        if byteorder != "little":
            samples.byteswap()
        power = [
            sum(x * x for x in samples[i : i + 320])
            for i in range(0, len(samples), 320)
        ]
        cut = min(range(1, len(power) - 1), key=lambda i: sum(power[i - 1 : i + 2]))
        end = offset + cut * WINDOW
        yield pcm[start:end]
        start = end
    if start < len(pcm):
        yield pcm[start:]


class Listener:
    """Never queue speech or reuse the result of an abandoned inference."""

    def __init__(self, decode):
        self.decode = decode
        self.slot = threading.Lock()

    def read(self, pcm, first, cancelled, *, long=False):
        """Return a safe second reading, independent of any adoption policy."""
        if (
            not pcm
            or len(pcm) % 2
            or len(pcm) > (MAX_PCM if long else MAX_AUDIO)
            or excluded(first, limit=1500 if long else 500)
            or cancelled.is_set()
            or not self.slot.acquire(blocking=False)
        ):
            return None
        started = time.monotonic()
        ready = threading.Event()
        result = None

        def run():
            nonlocal result
            try:
                parts = []
                for chunk in chunks:
                    if cancelled.is_set() or time.monotonic() >= deadline:
                        return
                    text = self.decode(chunk)
                    if excluded(text, limit=500):
                        return
                    parts.append(text)
                # Never deduplicate repetitions. A code or command can straddle
                # a cut even when each fragment was safe on its own.
                second = "".join(parts)
                if not excluded(second):
                    result = second
            except Exception:  # noqa: BLE001 - never log private inference failures
                result = None
            finally:
                self.slot.release()
                ready.set()

        try:
            chunks = list(segments(pcm))
            deadline = started + min(45, WAIT * len(chunks))
            threading.Thread(target=run, daemon=True).start()
        except (RuntimeError, ValueError, MemoryError):
            self.slot.release()
            return None
        # A cancelled turn must not wait for a running native decode to finish.
        while not ready.is_set() and not cancelled.is_set():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            ready.wait(min(remaining, 0.05))
        if ready.is_set() and not cancelled.is_set() and time.monotonic() < deadline:
            return result
        return None


def load_relistener():
    import numpy as np
    import sherpa_onnx

    from setup_acoustic import ROOT, verify

    verify(ROOT)
    model = sherpa_onnx.OfflineRecognizer.from_fire_red_asr(
        encoder=str(ROOT / "encoder.int8.onnx"),
        decoder=str(ROOT / "decoder.int8.onnx"),
        tokens=str(ROOT / "tokens.txt"),
        num_threads=4,
    )

    def decode(pcm):
        stream = model.create_stream()
        stream.accept_waveform(
            16000, np.frombuffer(pcm, dtype="<i2").astype("float32") / 32768
        )
        model.decode_stream(stream)
        return stream.result.text.strip()

    return decode
