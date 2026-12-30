"""Offline scheduling estimate on the eight frozen, synthesized A7 turns only."""

import base64
from time import perf_counter

import acoustic
from mandarin_probe import TEXTS, VOICES, capture
from streaming_asr import MAX_PCM

# #67, comment 8193962685. One second of silence at each slash.
SAMPLES = (
    TEXTS[23],
    "我想把首页的天气卡片放到右边，保留原来的搜索框。/打开首页以后先显示今天的天气，如果加载失败就在卡片下面显示原因，让用户可以再试一次。",
    "给新增任务加个长度限制，任务名称最多十五个字符。/超过以后在输入框下面显示红色提示，保留已经输入的内容，改短以后自动隐藏提示。",
    "我们先聊聊我的旅行计划，我准备周末去海边拍照，想看日出也想去看灯塔。/如果天气不好就去附近的博物馆，你觉得早上应该先去哪里呢？",
)


def confirmed_cuts(chunks, final, cancelled):
    """Find prefix jobs that match *whole* non-final segments after VAD trimming.

    A job may be proposed once more than 12 seconds are available. The final
    piece is never reusable, even if a silence suffix created a speculative cut.
    No model or live caption endpoint is involved here.
    """
    if cancelled() or not 0 < len(final) <= MAX_PCM or len(final) % 2:
        return []
    pending = bytearray()
    jobs = []
    seen = 0
    for expected, (index, chunk) in enumerate(chunks):
        if (cancelled() or index != expected or not chunk or len(chunk) % 2
                or seen + len(chunk) > MAX_PCM):
            return []
        pending.extend(chunk)
        seen += len(chunk)
        while len(pending) > acoustic.MAX_AUDIO:
            part = next(acoustic.segments(bytes(pending)))
            jobs.append((seen, part))
            del pending[:len(part)]
    boundaries = list(acoustic.segments(final))[:-1]
    verified = []
    for (available, part), actual in zip(jobs, boundaries, strict=False):
        if cancelled() or part != actual:
            return []
        verified.append(available)
    return [] if cancelled() else verified


def replay(item, decode):
    if len(item["turns"]) != 1:
        raise ValueError("Expected one A7 turn")
    final = base64.b64decode(item["turns"][0], validate=True)
    chunks = [base64.b64decode(raw, validate=True) for raw in item["chunks"]]
    starts = confirmed_cuts(enumerate(chunks), final, lambda: False)
    costs = []
    for part in acoustic.segments(final):
        start = perf_counter()
        decode(part)
        costs.append(1000 * (perf_counter() - start))
    # Counterfactual single worker. Count only jobs fully finished by the final
    # PCM boundary. Never subtract the time already spent waiting for silence.
    worker = saved = 0
    early = 0
    for available, cost in zip(starts, costs, strict=False):
        worker = max(worker, available / 32) + cost
        if worker > len(final) / 32:
            break
        saved += cost
        early += 1
    return (len(costs), len(starts), early, round(sum(costs)), round(sum(costs)-saved),
            round((sum(map(len, chunks))-len(final))/32))


if __name__ == "__main__":
    recognize = acoustic.load_relistener()
    print("case voice segments verified early measured_ms estimated_remaining_ms extra_caption_ms")
    for i, text in enumerate(SAMPLES):
        for voice in VOICES:
            print(i, voice.split()[0], *replay(capture(text, voice, 190)[1], recognize), flush=True)
