"""Paired synthetic Mandarin probe. macOS say, ffmpeg, Node and verified local ASR only."""

import base64
import json
import math
import re
import subprocess
import unicodedata
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from time import perf_counter

# First six are the fixed paired semantic subset. A slash inserts a 1-second pause.
TEXTS = (
    "嗯那个十二个字就行",
    "就按十二个走",
    "我刚说错了改成十五个吧",
    "十个字符",
    "先别改成十五个",
    "十个还是十二个",
    "核对了",
    "标题改成首页",
    "任务名称已存在",
    "长度限制十字符",
    "不对，改成十二个字符",
    "不要提交",
    "不要改字号",
    "先别改后端",
    "改成二十个字符",
    "标题最多七个字",
    "超出上限保留输入",
    "再加个提示",
    "给新增任务加个长度限制",
    "新增任务的名称/就按十二个字符算吧",
    "在 React 页面展示 API 返回的错误",
    "请检查 Git Diff 里的按钮颜色",
    "嗯我想了想/输入太长时在输入框下面显示红色提示，改短后马上消失",
    (
        "现在新增任务时如果名字太长，我希望能继续输入，不要直接截断。"
        "请把红色提示放在输入框下方，告诉我应该怎么改。/等名字的长度恢复正常，再隐藏提示，让我可以继续添加任务。"
        "后端也要检查输入长度，如果任务名称已经存在，保留原来的重复名称提示和刚才填的内容。"
    ),
)
VOICES = ("Tingting", "Eddy (Chinese (China mainland))")
RATES = (190, 245)
LEADS = (0, 1500)
PADDING = bytes(160 * 16 * 2)  # 160 ms, 16 kHz mono PCM16

# Replay real dialogueVad in 128-sample messages, including an idle tail past 2400 ms.
VAD = r"""
const fs = require("node:fs"), env = {performance: {now: () => 0}};
require("node:vm").runInNewContext(fs.readFileSync(process.argv[1], "utf8"), env);
const raw = fs.readFileSync(0);
const pcm = new Int16Array(raw.buffer, raw.byteOffset, raw.byteLength / 2);
const encode = b => Buffer.from(b).toString("base64");
const out = JSON.parse(process.argv[2]).map(lead => {
  const turns = [], chunks = [];
  const vad = env.dialogueVad({
    adaptive: true, onVoice() {}, onLong() { turns.push(""); },
    onChunk: b => chunks.push(encode(b)), onTurn: b => turns.push(encode(b)),
  });
  const samples = new Float32Array(lead * 16 + pcm.length + 42000);
  samples.set(Float32Array.from(pcm, x => x / 32768), lead * 16);
  for (let j = 0; j < samples.length; j += 128) vad.push(samples.subarray(j, j + 128));
  return {turns, chunks};
});
console.log(JSON.stringify(out));
"""


def synthesize(text, voice, rate):
    # say infers the format from an extension. Only the symlink is named, even on interruption.
    with TemporaryDirectory() as tmp, TemporaryFile() as audio:
        path = Path(tmp) / "voice.aiff"
        fd = audio.fileno()
        path.symlink_to(f"/dev/fd/{fd}")
        subprocess.run(
            ["/usr/bin/say", "-v", voice, "-r", str(rate), "-o", str(path), text],
            check=True,
            timeout=30,
            stderr=subprocess.DEVNULL,
            pass_fds=(fd,),
        )
        audio.seek(0)
        return subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                "pipe:0",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-f",
                "s16le",
                "-",
            ],
            timeout=30,
            stderr=subprocess.DEVNULL,
            stdin=audio,
        )


def capture(text, voice, rate):
    pcm = bytes(32000).join(synthesize(part, voice, rate) for part in text.split("/"))
    js = Path(__file__).with_name("dialogue_audio.js")
    return json.loads(
        subprocess.check_output(
            ["node", "-e", VAD, str(js), json.dumps(LEADS)],
            input=pcm,
            timeout=30,
            stderr=subprocess.DEVNULL,
        )
    )


def timed(call, *args):
    start = perf_counter()
    value = call(*args)
    return value, round((perf_counter() - start) * 1000, 3)


def recognize(row, item, decode, online):
    from streaming_asr import finalize

    row["turns"] = (
        len(item["turns"]) if all(item["turns"]) else 0
    )  # Reject onLong prefixes.
    if row["turns"] != 1:
        return
    pcm = base64.b64decode(item["turns"][0])
    chunks = [base64.b64decode(chunk) for chunk in item["chunks"]]

    def caption():
        feed = online()
        last = ""
        for chunk in chunks:
            last = feed(chunk)
        return last

    for key, elapsed, args in (
        ("caption", "caption_ms", (caption,)),
        ("final", "ms", (finalize, pcm, decode, lambda: None)),
        ("padded", "padded_ms", (finalize, PADDING + pcm, decode, lambda: None)),
    ):
        try:
            row[key], row[elapsed] = timed(*args)
        except (OSError, ValueError, RuntimeError):
            pass  # Keep the failed row, including its unaffected paired result.


def samples(decode, online):
    for i, text in enumerate(TEXTS, 1):
        ref = text.replace("/", "")
        for voice in VOICES:
            for rate in RATES:
                timeout = False
                try:
                    items = capture(text, voice, rate)
                except (subprocess.SubprocessError, OSError, ValueError) as exc:
                    timeout = isinstance(exc, (subprocess.TimeoutExpired, TimeoutError))
                    items = []
                for j, lead in enumerate(LEADS):
                    row = {
                        "id": i,
                        "ref": ref,
                        "voice": voice.split()[0],
                        "rate": rate,
                        "lead_ms": lead,
                        "group": "short" if len(norm(ref)) <= 10 else "long",
                        "turns": None,
                        "timeout": timeout,
                        "final": "",
                        "padded": "",
                        "caption": "",
                        "ms": None,
                        "padded_ms": None,
                        "caption_ms": None,
                    }
                    if j < len(items):
                        recognize(row, items[j], decode, online)
                    yield row


def iter_samples(startup=None):
    """Yield synthetic text only, ordered by sentence, voice, rate, then leading silence."""
    from speech_server import load_decoder
    from streaming_asr import load_captions

    decode, offline_ms = timed(load_decoder)
    online, online_ms = timed(load_captions)
    silence = bytes(16000)
    _, offline_first = timed(decode, silence)
    _, online_first = timed(online(), silence)
    if startup is not None:
        startup.update(
            sensevoice_load_ms=offline_ms,
            zipformer_load_ms=online_ms,
            sensevoice_warmup_ms=offline_first,
            zipformer_warmup_ms=online_first,
        )
    yield from samples(decode, online)


def norm(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    return "".join(
        x
        for x in text
        if not x.isspace() and not unicodedata.category(x).startswith("P")
    )


def distance(a, b):
    d = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            row.append(min(row[-1] + 1, d[j] + 1, d[j - 1] + (x != y)))
        d = row
    return d[-1]


def numbers(text):
    """Ordered 0–99 values for this fixed corpus. Keep malformed or longer runs distinct."""
    units = dict(zip("零一二三四五六七八九〇两", [*range(10), 0, 2]))
    values = []
    for raw in re.findall(
        r"[0-9零〇一二两三四五六七八九十百千万]+", unicodedata.normalize("NFKC", text)
    ):
        if raw.isascii():
            values.append(int(raw))
        elif re.fullmatch("[一二两三四五六七八九]?十[一二三四五六七八九]?", raw):
            a, b = raw.split("十")
            values.append(10 * units.get(a, 1) + units.get(b, 0))
        else:
            values.append(units.get(raw, raw))
    return values


def score(rows, key):
    pairs = [(norm(r["ref"]), norm(r[key])) for r in rows]
    numeric = [r for r in rows if numbers(r["ref"])]
    # Lexical presence (including 不对), not a judgment about the meaning or scope.
    negative = re.compile("[别勿没不禁]").search
    negated = [r for r in rows if negative(r["ref"])]
    field = "ms" if key == "final" else key + "_ms"
    times = sorted(r[field] for r in rows if r.get(field) is not None)
    errors = sum(distance(a, b) for a, b in pairs)
    chars = sum(len(a) for a, _ in pairs)
    return {
        "total": len(rows),
        "chars": chars,
        "errors": errors,
        "cer": errors / chars if chars else None,
        "exact": sum(a == b for a, b in pairs),
        "missing": sum(not b for _, b in pairs),
        "numeric": len(numeric),
        "numeric_ok": sum(numbers(r[key]) == numbers(r["ref"]) for r in numeric),
        "negated": len(negated),
        "neg_lost": sum(not negative(r[key]) for r in negated),
        "timed": len(times),
        "p95_ms": times[math.ceil(0.95 * len(times)) - 1] if times else None,
    }


def report(rows):
    summary = {
        "turn_fail": sum(r["turns"] != 1 for r in rows),
        "capture_timeout": sum(r.get("timeout", False) for r in rows),
    }
    for group in ("all", "short", "long"):
        subset = [r for r in rows if group == "all" or r["group"] == group]
        summary[group] = {
            key: score(subset, key) for key in ("caption", "final", "padded")
        }
        for name, metric in (("exact", norm), ("numeric", numbers)):
            paired = [
                (metric(r["final"]) == ref, metric(r["padded"]) == ref)
                for r in subset
                if (ref := metric(r["ref"]))
            ]
            summary[group][name + "_change"] = {
                "improved": paired.count((False, True)),
                "regressed": paired.count((True, False)),
            }
    return summary


if __name__ == "__main__":
    startup = {}
    results = list(iter_samples(startup))
    print(json.dumps({"startup": startup, **report(results)}, indent=2))
