"""Offline paired ASR on fixed synthetic inputs. Output counts and case IDs only."""

import argparse
import base64
import json
import math
import re
import subprocess
import unicodedata
from itertools import product
from time import perf_counter

from mandarin_probe import LEADS, RATES, TEXTS, VOICES, capture, norm, numbers, timed

# Frozen before independent validation. See docs/mandarin-asr/tdd-astra.md.
HOLDOUT = (
    "嗯给标题加个长度限制吧",
    "那就先用十四个字",
    "我刚才说错了换成四十个字",
    "先别改成十三个",
    "不是五十个是十五个",
    "就二十二个字符吧",
    "呃备注最多九个字",
    "不要修改提交按钮",
    "超过就提示/别把输入删了",
    "在 React 页面显示错误原因",
    "把列表的搜索框放到右上角",
    "新建任务时/如果名称已经存在就提示我",
)
TW = ("Meijia", "Eddy (Chinese (Taiwan))")
MAINLAND = ("Flo (Chinese (China mainland))", "Reed (Chinese (China mainland))")
# #63, comment 8191523175. The first column is the common scoring reference.
TRANSFER = (
    ("请把按钮的文字改短一点", "請把按鈕的文字改短一點"),
    ("嗯内容输入框最多十六个字符", "嗯內容輸入框最多十六個字符"),
    ("最多八个字就够了", "最多八個字就夠了"),
    ("还是换成三十五个字符吧", "還是換成三十五個字符吧"),
    ("不要把十三改成三十", "不要把十三改成三十"),
    ("不对刚刚说的是十七个字", "不對剛剛說的是十七個字"),
    ("别动菜单和输入框", "別動菜單和輸入框"),
    ("字数超过上限/下面显示红色提示", "字數超過上限/下面顯示紅色提示"),
    ("你先保留原来的搜索功能", "你先保留原來的搜索功能"),
    ("订单详情最多二十五个字符", "訂單詳情最多二十五個字符"),
    ("在登录页面加一个取消按钮", "在登錄頁面加一個取消按鈕"),
    ("页面加载后/直接展示 API 返回的数据", "頁面加載後/直接展示 API 返回的數據"),
)
# ADR 0021. The policy comparison has its own independent corpus and voices.
PREFERRED = (
    ("请给姓名栏加个字数限制", "請給姓名欄加個字數限制"),
    ("地址最多二十六个字就好", "地址最多二十六個字就好"),
    ("嗯我是说八十个字符", "嗯我是說八十個字符"),
    ("先别改表单颜色", "先別改表單顏色"),
    ("不对改为十一字", "不對改為十一字"),
    ("不能少于五个字", "不能少於五個字"),
    ("我想把保存按钮放在左下角", "我想把保存按鈕放在左下角"),
    ("搜索栏为空时/展示全部商品", "搜索欄為空時/展示全部商品"),
    ("在页面底部显示总数", "在頁面底部顯示總數"),
    ("把错误提示换成橙色", "把錯誤提示換成橙色"),
    ("密码长度设为十八个字符", "密碼長度設為十八個字符"),
    ("不要删除已完成的订单", "不要刪除已完成的訂單"),
    ("备注上限是三十二个字符", "備註上限是三十二個字符"),
    ("呃页面显示六条记录", "呃頁面顯示六條記錄"),
    ("打开列表/我希望先看到今天的任务", "打開列表/我希望先看到今天的任務"),
    ("把 React 页面上的帮助链接放到顶部", "把 React 頁面上的幫助鏈接放到頂部"),
)
SIMPLIFIED = str.maketrans(
    "標題長個剛說錯換備註別輸刪頁顯誤尋項務時稱複還鈕過給請動顏檢裡麼紅隱續後應該這點數開確對",
    "标题长个刚说错换备注别输删页显误寻项务时称复还钮过给请动颜检里么红隐续后应该这点数开确对",
)
# Keep the #62 raw lexical gate. Only the supplemental glyph view folds 別 to 别.
NEGATIVE = re.compile("[别勿没不禁]").search


def glyphs(text):
    def spoken(match):
        digits = "零一二三四五六七八九"
        tens, units = divmod(int(match[0]), 10)
        if not tens:
            return digits[units]
        return (digits[tens] if tens > 1 else "") + "十" + (digits[units] if units else "")

    text = unicodedata.normalize("NFKC", text).translate(SIMPLIFIED)
    return norm(re.sub(r"(?<![0-9])(?:0|[1-9][0-9]?)(?![0-9])", spoken, text))


def align(reference, heard):
    """Lexicographic minimum of (Levenshtein cost, deletion count)."""
    last = [(j, 0) for j in range(len(heard) + 1)]
    for i, x in enumerate(reference, 1):
        row = [(i, i)]
        for j, y in enumerate(heard, 1):
            row.append(min(
                (row[-1][0] + 1, row[-1][1]),
                (last[j][0] + 1, last[j][1] + 1),
                (last[j - 1][0] + (x != y), last[j - 1][1]),
            ))
        last = row
    return last[-1]


def recognize(pcm, first, second, decide):
    # Time the entire second call, even when the interactive path would give up.
    row = {"first": "", "second": "", "used": "", "decision": "keep"}
    if not pcm:
        return row
    for key, model in (("first", first), ("second", second)):
        start = perf_counter()
        try:
            text = model(pcm).strip()
            row[key + "_ms"] = (perf_counter() - start) * 1000
            if text.isprintable():
                row[key] = text
        except (OSError, RuntimeError, ValueError) as exc:
            row[key + "_failure"] = "timeout" if isinstance(exc, TimeoutError) else "error"
    return replay(row, decide)


def replay(row, decide, **options):
    """Apply another policy to the very same readings and measured time."""
    if row.get("outside"):
        return row
    row = dict(row, used=row["first"], decision="keep")
    if row["first"] and row["second"] and row["second_ms"] <= 2000:
        suggestion = decide(row["first"], row["second"], **options)
        if suggestion:
            row["decision"] = suggestion["decision"]
            row["used"] = suggestion["text"] if row["decision"] == "use" else ""
    return row


def pairs(texts, voices, rates, leads, first, second, decide, *, spoken=None):
    for (case, text), voice, rate in product(enumerate(texts, 1), voices, rates):
        timeout = False
        try:
            items = capture(text if spoken is None else spoken[case - 1], voice, rate)
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            timeout = isinstance(exc, (TimeoutError, subprocess.TimeoutExpired))
            items = []
        for lead in leads:
            key = f"{case}-{voice.split()[0]}-{rate}-{lead}"
            index = LEADS.index(lead)
            turns = items[index]["turns"] if index < len(items) else []
            pcm = base64.b64decode(turns[0]) if len(turns) == 1 else b""
            if len(pcm) > 12 * 32000:
                yield {"id": key, "outside": True}
                continue
            row = recognize(pcm, first, second, decide)
            yield dict(row, id=key, ref=text.replace("/", ""), capture_failed=not pcm, capture_timeout=timeout)


def metrics(rows, field):
    vals = [(r["ref"], r[field]) for r in rows]
    times = sorted(r[field + "_ms"] for r in rows if field + "_ms" in r)
    stats = {
        "total": len(vals),
        "missing": sum(not norm(x) for _, x in vals),
        "exact": sum(norm(a) == norm(b) for a, b in vals),
        "numeric": sum(bool(numbers(a)) for a, _ in vals),
        "numeric_ok": sum(numbers(a) == numbers(b) for a, b in vals if numbers(a)),
        "negated": sum(bool(NEGATIVE(a)) for a, _ in vals),
        "neg_lost": sum(not NEGATIVE(b) for a, b in vals if NEGATIVE(a)),
        "glyph_neg_lost": sum(not NEGATIVE(glyphs(b)) for a, b in vals if NEGATIVE(a)),
    }
    if field != "used":
        stats.update(
            timed=len(times),
            p95_ms=times[math.ceil(.95 * len(times)) - 1] if times else None,
            over_2s=sum(t > 2000 for t in times),
            exceptions=sum(field + "_failure" in r for r in rows),
            timeouts=sum(r.get(field + "_failure") == "timeout" for r in rows),
        )
    for prefix, normalizer in (("", norm), ("glyph_", glyphs)):
        chars = cost = deletions = 0
        for ref, text in vals:
            ref = normalizer(ref)
            errors, deleted = align(ref, normalizer(text))
            chars += len(ref)
            cost += errors
            deletions += deleted
        stats.update({prefix + "chars": chars, prefix + "errors": cost,
                      prefix + "cer": cost / chars if chars else None, prefix + "deletions": deletions})
    return stats


def a1(first, second, expected=48):
    """Require every case in the selected validation set to have paired timings."""
    return (
        first["timed"] == second["timed"] == expected
        and second["p95_ms"] <= 1500
        and second["errors"] < first["errors"]
        and second["deletions"] < first["deletions"]
        and second["glyph_errors"] <= first["glyph_errors"]
        and second["glyph_deletions"] <= first["glyph_deletions"]
        and second["numeric_ok"] >= first["numeric_ok"]
        and second["neg_lost"] <= first["neg_lost"]
    )


def regressions(rows, field):
    results = {"exact": [], "numeric": [], "negation": []}
    for row in rows:
        if field == "used" and row["decision"] != "use":
            continue  # A repeat is a missed first attempt, never an automatic write.
        ref, before, after = row["ref"], row["first"], row[field]
        if norm(ref) == norm(before) != norm(after):
            results["exact"].append(row["id"])
        if numbers(ref) == numbers(before) != numbers(after):
            results["numeric"].append(row["id"])
        if NEGATIVE(ref) and NEGATIVE(before) and not NEGATIVE(after):
            results["negation"].append(row["id"])
    return results


def report(samples):
    rows = [r for r in samples if not r.get("outside")]
    result = {
        "total": len(samples),
        "outside": [r["id"] for r in samples if r.get("outside")],
        "capture_failed": sum(r.get("capture_failed", False) for r in rows),
        "capture_timeout": sum(r.get("capture_timeout", False) for r in rows),
        "use": [r["id"] for r in rows if r["decision"] == "use"],
        "repeat": [r["id"] for r in rows if r["decision"] == "repeat"],
        "keep": sum(r["decision"] == "keep" for r in rows),
        "changed": [r["id"] for r in rows if r["first"] != r["second"]],
        "lost_first_exact": [r["id"] for r in rows if norm(r["ref"]) == norm(r["first"]) != norm(r["used"])],
        "second_regressions": regressions(rows, "second"),
        "used_regressions": regressions(rows, "used"),
    }
    for group, subset in (("all", rows), ("short", [r for r in rows if len(norm(r["ref"])) <= 10]),
                          ("long", [r for r in rows if len(norm(r["ref"])) > 10])):
        result[group] = {k: metrics(subset, k) for k in ("first", "second", "used")}
    delta = result["used_regressions"]
    result["a2_numbers_and_negation"] = not (delta["numeric"] or delta["negation"])
    return result


def transfer_report(first, second, decide):
    refs, traditional = zip(*TRANSFER, strict=True)
    mainland = list(pairs(refs, MAINLAND, RATES, (0,), first, second, decide))
    taiwan = list(pairs(refs, TW, RATES, (0,), first, second, decide, spoken=traditional))
    result = report(mainland + taiwan)
    result["regions"] = {"mainland": report(mainland), "taiwan": report(taiwan)}
    result["a1"] = a1(result["all"]["first"], result["all"]["second"], 96)
    return result


def preferred_report(first, second, decide):
    refs, traditional = zip(*PREFERRED, strict=True)
    mainland = ("Sandy (Chinese (China mainland))",)
    taiwan = ("Flo (Chinese (Taiwan))",)
    rows = list(pairs(refs, mainland, RATES, (0,), first, second, decide))
    rows.extend(pairs(refs, taiwan, RATES, (0,), first, second, decide, spoken=traditional))
    result = report([replay(row, decide, prefer=True) for row in rows])
    result["equivalent"] = report(rows)
    totals = result["all"]
    result["a1"] = a1(totals["first"], totals["second"], 64)
    result["a5"] = result["a2_numbers_and_negation"] and totals["used"]["exact"] > totals["first"]["exact"]
    return result


def main():
    from acoustic import decide, load_relistener
    from speech_server import load_decoder

    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--holdout", action="store_true", help="Run the frozen 48-case validation only")
    mode.add_argument("--transfer", action="store_true", help="Run the independent 96-case regional validation")
    mode.add_argument("--preferred", action="store_true", help="Compare both policies on the 64-case selection set")
    args = parser.parse_args()
    first, first_ms = timed(load_decoder)
    second, second_ms = timed(load_relistener)
    warm = bytes(16000)
    first(warm)
    second(warm)
    if args.preferred:
        result = preferred_report(first, second, decide)
        result["preferred"] = True
    elif args.transfer:
        result = transfer_report(first, second, decide)
        result["transfer"] = True
    else:
        inputs = (HOLDOUT, TW, RATES, (0,)) if args.holdout else (TEXTS, VOICES, RATES, LEADS)
        result = report(list(pairs(*inputs, first, second, decide)))
    result.update(holdout=args.holdout, load_ms={"first": first_ms, "second": second_ms})
    if args.holdout:
        result["a1"] = a1(result["all"]["first"], result["all"]["second"])
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
