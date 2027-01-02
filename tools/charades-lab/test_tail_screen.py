"""#107. No real devices, weights, private data or Qwen in these regressions."""

import copy
import threading
import unittest
from unittest.mock import Mock, patch

import acoustic


def measured(item):
    """One single-segment synthetic request with absolute times relative to dispatch."""
    wait, status = item["wait_ms"], item["status"]
    late = status == "timeout"
    release = wait + 20 if late else wait - 2
    end = max(release, wait) + .3
    failure = status if status in ("error", "rejected") else None
    trace = dict(status=status, wait_ms=wait, acquire_ms=.1, start_ms=.2, check_ms=wait-1,
                 budget_ms=2000, release_ms=release, released=True, occupancy_ms=release-.1,
                 worker_exited=True, drained=True, drain_start_ms=wait+.1, drain_end_ms=end,
                 drain_ms=end-wait-.1, cancel_ms=None, late=late, spans=[[160000, 1, release-1]],
                 failure=failure, failure_ms=release-1 if failure else None)
    if status == "busy":
        trace.update(acquire_ms=None, start_ms=None, check_ms=None, budget_ms=0, release_ms=None,
                     released=False, worker_exited=None, occupancy_ms=None, spans=[])
    if status == "missing":
        trace["spans"] = []
    item.update(trace=trace, final_matches=True, final_samples=160000, segment_samples=[160000])
    return item


class Scoring(unittest.TestCase):
    def setUp(self):
        import tail_score
        self.s = tail_score

    def test_frozen_screen_order_and_coverage(self):
        ids = list(self.s.PLAN)
        self.assertEqual((len(ids), len(set(ids))), (16, 16))
        self.assertEqual(ids[:4], ["F1-T-190", "F1-T-245", "F1-E-190", "F1-E-245"])
        self.assertEqual(ids[-1], "F4-E-245")
        for case, text in self.s.TEXTS.items():
            score = self.s.score(case, text.replace("/", ""))
            self.assertTrue(score["ok"] and all(score["checks"].values()))
            missing = self.s.score(case, None)
            self.assertEqual(missing["deletions"], score["chars"])
            self.assertFalse(any(missing["checks"].values()))

    def test_raw_numbers_before_punctuation_and_order(self):
        for key, source, printed in [("F3", "第一杯只倒七分满", "第1杯只倒7分满"),
                                     ("F4", "周三", "周3"), ("F4", "十五", "15"),
                                     ("V5", "十", "10"), ("V6", "十五", "15"), ("V8", "二十", "20")]:
            text = self.s.TEXTS[key].replace("/", "").replace(source, printed)
            with self.subTest(key=key, source=source):
                self.assertTrue(self.s.score(key, text)["ok"])
                for bad in ["-" + printed, printed + "%", "+" + printed]:
                    self.assertFalse(self.s.score(key, text.replace(printed, bad))["ok"])
        for raw in ("－15", "1.5", "1/5", "1–5", "1~5", "15％", "1，5", "一至五", "负十五", "15分钟"):
            with self.subTest(raw=raw):
                checks = self.s.score("V6", "备注最多" + raw + "个字符")["checks"]
                for k in ("head", "tail", "quantity"):
                    self.assertFalse(checks[k])
        for key, bad in (("F3", "第七杯只倒一分满"), ("F2", "回来时经过施工的路段"),
                         ("F1", "今天上午有雾，下午适合散步吗2")):
            self.assertFalse(self.s.score(key, bad)["ok"])

    def test_mistakes_in_one_field_must_not_mask_another(self):
        text = self.s.TEXTS["F4"].replace("/", "")
        for original, bad, correct in [("十五分钟", "十六分钟", True), ("十五分钟", "1.5分钟", True),
                                       ("周三", "周二", False), ("周三", "周٣", False)]:
            with self.subTest(bad=bad):
                result = self.s.score("F4", text.replace(original, bad))
                self.assertFalse(result["ok"])
                checks = result["checks"]
                self.assertFalse(checks["quantity"])
                self.assertEqual(checks["head"], correct)
                self.assertEqual(checks["part0"], correct)
                self.assertEqual(checks["part1"], not correct)
                self.assertTrue(checks["tail"])
        a, b = [self.s.row("F4-E-245", text, changed, "ok", 1000)
                for changed in (text.replace("十五", "十六"), text.replace("周三", "周二"))]
        totals = dict(cpu_s=1, rss_bytes=10, p95_ms=10, errors=1, deletions=0, timeouts=0)
        losses = self.s.regressions(totals, totals, [a], [b])
        self.assertIn("F4-E-245:head", losses)
        self.assertIn("F4-E-245:part0", losses)

    def test_mixed_digits_and_new_negations_are_not_silent_gains(self):
        for case, old, bad, field, part in [
                ("F3", "七", "٩7", 1, 3), ("F4", "十五", "٩15", 1, 1),
                ("F4", "十五", "0.15", 1, 1), ("F4", "十五", ".15", 1, 1),
                ("F3", "七", ".7", 1, 3), ("F4", "十五", "215", 1, 1),
                ("F4", "三", "3٣", 0, 0), ("F4", "三", "３", 0, 0)]:
            with self.subTest(bad=bad):
                text = self.s.TEXTS[case].replace("/", "").replace(old, bad)
                result = self.s.score(case, text)
                self.assertFalse(result["ok"])
                checks = result["checks"]
                self.assertFalse(checks["quantity"] or checks[f"field{field}"] or checks[f"part{part}"])
                self.assertTrue(checks[f"field{1-field}"])
                if case == "F4":
                    self.assertTrue(checks[f"part{1-part}"])
        for case in self.s.PARTS:
            for word in ("别", "禁止", "不", "没"):
                with self.subTest(case=case, word=word):
                    text = self.s.TEXTS[case].replace("/", "")
                    self.assertFalse(self.s.score(case, word + text)["checks"].get("negation", True))
        totals = dict(cpu_s=1, rss_bytes=10, p95_ms=10, errors=1, deletions=0, timeouts=0)
        a, b = [self.s.row("F3-T-190", "天气不好", self.s.TEXTS["F3"].replace("把茶叶", x+"把茶叶"),
                           "ok", 1000) for x in ("再", "不")]
        self.assertIn("F3-T-190:negation", self.s.regressions(totals, totals, [a], [b]))

    def test_environment_includes_runtime_and_rechecks_last_worker(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        import tail_screen as screen
        with patch.object(screen, "version", return_value="fixture"):
            files = screen.freeze_environment("fixture")["source"]
            self.assertTrue({"speech_server.py", "streaming_asr.py", "spoken_quantity.py",
                             "spoken_target.py", "voice_approval.py"}.issubset(files))
        with (TemporaryDirectory() as temp, patch.object(screen, "load"),
              patch.object(screen, "freeze_environment", side_effect=[{}]*13 + [{"changed": True}]),
              patch.object(screen.subprocess, "run"), patch.object(screen, "read_run", return_value={"rows":[]}),
              patch.object(screen, "choose", return_value={"winner":2}), patch("builtins.print")):
            target = Path(temp) / "screen"
            with self.assertRaisesRegex(ValueError, "Environment changed"):
                screen.screen(Path(temp), "fixture", target)
            self.assertFalse((target / "selection.json").exists())

    def test_whole_unit_and_raw_compatibility_marks(self):
        for case in ("V5", "V6", "V8"):
            original = self.s.TEXTS[case].replace("/", "")
            for wrong in ("字节", "字幅", "字符组", "字元", "字码", "字数", "字福", "字服"):
                with self.subTest(case=case, unit=wrong):
                    checks = self.s.score(case, original.replace("字符", wrong))["checks"]
                    self.assertFalse(checks["field0"] or checks["quantity"] or checks["quantity_ok"])
            for unit in ("个字", "字", "字符", "个字符"):
                actual = original.replace("个字符", unit).replace("，", "")
                self.assertTrue(self.s.score(case, actual)["ok"])
        for mark in ("﹪", "٪", "‱", "﹨", "％", "%", "⁄", "﹢", "－", "﹣", ".5", "½", "²"):
            with self.subTest(mark=mark):
                original = self.s.TEXTS["F4"].replace("/", "")
                score = self.s.score("F4", original.replace("周三", "周3"+mark))
                self.assertFalse(score["ok"])
                checks = score["checks"]
                self.assertFalse(checks["quantity"] or checks["field0"] or checks["part0"] or checks["head"])
                self.assertTrue(checks["part1"] and checks["field1"])
        for spaced in ("1 5", "十 五", "1\t5"):
            with self.subTest(spaced=spaced):
                item = self.s.score("F4", original.replace("十五", spaced))["checks"]
                self.assertTrue(item["field0"] and item["part0"])
                self.assertFalse(item["field1"] or item["part1"] or item["quantity"])
        self.assertTrue(self.s.score("F4", original.replace("十五", " 15 "))["ok"])
        for case in ("F3", "V6"):
            self.assertTrue(self.s.score(case, self.s.TEXTS[case]+".")["ok"])
        a = original.replace("周三", "周三的").replace("十五", "十六")
        b = original.replace("周三", "周3.5")
        old, new = [self.s.row("F4-E-245", "天气不好", x, "ok", 100) for x in (a, b)]
        totals = dict(cpu_s=1, rss_bytes=10, p95_ms=10, errors=2, deletions=0, timeouts=0)
        self.assertIn("F4-E-245:field0", self.s.regressions(totals, totals, [old], [new]))

    def test_wrong_weekday_blocks_an_otherwise_faster_configuration(self):
        original = self.s.TEXTS["F4"].replace("/", "")
        for a, b in [(original, original.replace("周三", "周3﹪")),
                     (original.replace("下午", "上午"), original.replace("周三", "周三个")),
                     (original.replace("下午", "上午").replace("十五", "十六"),
                      original.replace("下午", "上午").replace("周三", "周三半")),
                     (original.replace("周三", "周三的").replace("十五", "十六"),
                      original.replace("周三", "周3.5")),
                     (original.replace("下午", "上午").replace("十五", "十六"),
                      original.replace("下午", "上午").replace("周三", "周二"))]:
            with self.subTest(candidate=b):
                runs = {}
                for r in (1, 2):
                    for t in self.s.CONFIGS:
                        wait = 1700 if t == 2 else 1800
                        rows = []
                        for key in self.s.PLAN:
                            ref = self.s.TEXTS[key[:2]].replace("/", "")
                            first = second = ref
                            if key == "F4-E-245":
                                first, second = "天气不好", b if t == 2 else a
                            item = self.s.row(key, first, second, "ok", wait)
                            rows.append(measured(item))
                        runs[r, t] = dict(rows=rows if r == 1 else rows[::-1], cpu_s=1, rss_bytes=10)
                result = self.s.choose(runs)
                self.assertIsNone(result["winner"])
                for r in (1, 2):
                    self.assertIn(f"R{r}:F4-E-245:field0", result["excluded"][2])

    def test_fields_survive_unrelated_word_errors_without_accepting_bad_values(self):
        for suffix in ("上午", "晚上", "有读书会", "，早上", "的下午"):
            with self.subTest(suffix=suffix):
                original = self.s.TEXTS["F4"].replace("/", "").replace("下午", suffix)
                checks = self.s.score("F4", original)["checks"]
                self.assertTrue(checks["field0"] and checks["quantity"] and checks["part1"])
                self.assertFalse(checks["part0"])
                for changed in ("周四", "周3.5", "周3﹪", "周3到5", "周三十", "周3点5"):
                    self.assertFalse(self.s.score("F4", original.replace("周三", changed))["checks"]["field0"])

    def test_raw_field_boundaries_before_normalization(self):
        for mark in "‐‑‒–—―〜〰﹏﹘～∓∼⧸÷⁓":
            for case, original, changed, field in [
                    ("F3", "七", mark + "7", 1),
                    ("F4", "十五", mark + "15", 1),
                    ("F4", "周三", "周3" + mark + "5", 0)]:
                with self.subTest(case=case, changed=changed):
                    self.assert_bad_field(case, original, changed, field)
        for raw in ("周三半", "周3分之一", "周三成", "周三百分之五", "周三又二分之一",
                    "周三分，之一", "周三又、二分之一"):
            with self.subTest(raw=raw):
                self.assert_bad_field("F4", "周三", raw, 0)
        for raw in ("十五分钟半", "15分钟半", "百分之15分钟", "千分之十五分钟",
                    "三分之15分钟", "零下15分钟", "正十五分钟", "半15分钟",
                    "负，15分钟", "正。15分钟", "∓、15分钟", "百分之，15分钟",
                    "负：15分钟", "﹏“15分钟", "百，分，之15分钟"):
            with self.subTest(raw=raw):
                self.assert_bad_field("F4", "十五分钟", raw, 1)
        self.assert_bad_field("F3", "第一杯", "第一杯半", 0)
        self.assert_bad_field("F3", "七分满", "百分之七分满", 1)

    def test_pauses_and_unrelated_words_leave_the_value_intact(self):
        ref = self.s.TEXTS["F4"].replace("/", "")
        for pause in ("，", "、", ", ", " ", "。", "；"):
            with self.subTest(pause=pause):
                text = ref.replace("十五", pause + "15").replace("周三", "周3" + pause)
                self.assertTrue(self.s.score("F4", text)["ok"])
        self.assertTrue(self.s.score("F4", ref.replace("周三", "周三又有事"))["checks"]["field0"])

    def assert_bad_field(self, case, original, changed, field):
        text = self.s.TEXTS[case].replace("/", "").replace(original, changed)
        result = self.s.score(case, text)
        checks = result["checks"]
        self.assertFalse(result["ok"] or checks["quantity"] or checks[f"field{field}"])
        self.assertTrue(checks[f"field{1-field}"])
        if case == "F4":
            self.assertFalse(checks[f"part{field}"])
            self.assertTrue(checks[f"part{1-field}"])
        else:
            self.assertFalse(checks["part3"] or checks["tail"])

    def test_route_same_means_exact_readings_even_when_norm_matches(self):
        f1 = self.s.TEXTS["F1"]
        f4 = self.s.TEXTS["F4"].replace("/", "").replace("十五", "15")
        for case, a, b in [("F1", f1, f1.replace("，", "")), ("F1", f1, f1.replace("，", "， ")),
                           ("F4", f4, f4.replace("15", "-15"))]:
            self.assertEqual(self.s.norm(a), self.s.norm(b))
            for first, second in ((a, a), (a, b), (b, a)):
                with self.subTest(case=case, first=first, second=second):
                    item = measured(self.s.row(case + "-T-190", first, second, "ok", 1000))
                    self.s.verify_record(item)
                    self.assertEqual(item["same_text"], first == second)
                    for route in item["paths"].values():
                        self.assertEqual(route["choice"], "same" if first == second else "conflict")
                    self.assertEqual(item["first"]["ok"] == item["second"]["ok"],
                                     case == "F1" or first == second)
                    item["same_text"] = not item["same_text"]
                    with self.assertRaises(ValueError):
                        self.s.verify_record(item)

    def test_routing_failures_stop_the_entire_screen(self):
        text = self.s.TEXTS["F1"]
        for failure in ("control_or_action", "unexpected_call", "unexpected_text", "incomplete", "missing"):
            for path in ("Chat", "Notes"):
                with self.subTest(path=path, failure=failure):
                    outcomes = [("same", text)] * 2
                    outcomes[int(path == "Notes")] = (failure, None)
                    with patch.object(self.s, "route", side_effect=outcomes), self.assertRaises(ValueError):
                        self.s.row("F1-T-190", text, text, "ok", 100)

    def test_adjacent_qualifiers_and_unicode_values(self):
        for extra in ("负数", "正数", "负", "負", "至少", "小于", "约", "将近", "不超过",
                      "至多", "最多", "大于", "高于", "上限为", "拾至", "Ⅳ至", "٣到"):
            with self.subTest(prefix=extra):
                self.assert_bad_field("F4", "十五", extra + "十五", 1)
                self.assert_bad_field("F3", "七", extra + "7", 1)
        for extra in ("以内", "以上", "左右", "起", "又半", "到廿", "到٣", "至Ⅳ", "到半"):
            with self.subTest(suffix=extra):
                self.assert_bad_field("F4", "十五分钟", "15分钟" + extra, 1)
                self.assert_bad_field("F3", "七分满", "七分满" + extra, 1)
        for raw in ("周三个", "周三倍", "周三点半", "Ⅳ周三", "周三…Ⅳ", "周三至拾", "周三又半",
                    "零下周三", "周三分钟", "周三点钟"):
            with self.subTest(weekday=raw):
                self.assert_bad_field("F4", "周三", raw, 0)

    def test_unrelated_word_errors_and_dashes_are_local(self):
        for case in ("F3", "F4"):
            ref = self.s.TEXTS[case].replace("/", "")
            for dash in ("—", "‐", "–"):
                with self.subTest(case=case, dash=dash):
                    result = self.s.score(case, ref.replace("，", dash, 1))
                    self.assertEqual(result["errors"], 0)
                    self.assertTrue(result["ok"] and result["checks"]["quantity"])
            for a, b in (("开场前", "开课前"), ("楼下", "楼上"), ("图书馆", "读书馆"),
                         ("放凉", "放量"), ("茶壶", "水壶")):
                if a in ref:
                    checks = self.s.score(case, ref.replace(a, b))["checks"]
                    self.assertTrue(checks["field0"] and checks["field1"] and checks["quantity"])

    def test_raw_decimal_marks_and_bounded_weekday_and_ordinal(self):
        import unicodedata

        for dot in (".", "․", "﹒", "．"):
            self.assertEqual(unicodedata.normalize("NFKC", dot), ".")
            for case, token, number in (("F3", "七", "7"), ("F4", "十五", "15")):
                with self.subTest(case=case, code=hex(ord(dot))):
                    self.assert_bad_field(case, token, dot + number, 1)
                    ref = self.s.TEXTS[case].replace("/", "")
                    plain, marked = (self.s.score(case, ref.replace(token, n)) for n in (number, dot + number))
                    self.assertEqual(plain["errors"], marked["errors"])
                    self.assertTrue(plain["ok"])
                    self.assert_bad_field(case, token, dot + "，" + number, 1)
        for case, token in (("F3", "七"), ("F4", "十五")):
            ref = self.s.TEXTS[case].replace("/", "")
            with self.subTest(case=case, pause="…"):
                self.assertTrue(self.s.score(case, ref.replace(token, "…" + token))["ok"])
        for case, token, end in (("F3", "第一杯", "第二杯"), ("F4", "周三", "周五")):
            for suffix in ("点五", "點五", "点半", "點半", "点钟", "點鐘", "分半", "分钟", "分鐘",
                           "秒", "刻鐘", "小时", "小時", "毫秒", "天半", "左右", "以前", "前后",
                           "以后", "起", "以上", "上下", "到" + end, "至" + end, "，到、" + end):
                with self.subTest(case=case, suffix=suffix):
                    self.assert_bad_field(case, token, token + suffix, 0)
            for amount in ("约", "大约", "大概", "至少", "不超过", "差不多", "正數", "負数", end + "至"):
                with self.subTest(case=case, prefix=amount):
                    self.assert_bad_field(case, token, amount + token, 0)
        for suffix in ("", "的", "又有事", "上午", "下午", "早上", "晚上", "有读书会"):
            with self.subTest(suffix=suffix):
                self.assertTrue(self.s.score("F4", "周三" + suffix)["checks"]["field0"])
        for case, token, other in (("F3", "第一杯", "第1杯"), ("F4", "周三", "周3")):
            ref = self.s.TEXTS[case].replace("/", "")
            for pause in ("，", "。", "、", " "):
                with self.subTest(case=case, pause=pause):
                    self.assertTrue(self.s.score(case, ref.replace(token, pause + other + pause))["ok"])

    def test_phrase_punctuation_is_not_part_of_the_quantity(self):
        pairs = []
        for case, target, wrong, amount, changed in (
                ("F3", "第一杯", "第二杯", "七分满", "八分满"),
                ("F4", "周三", "周二", "十五分钟", "十六分钟")):
            ref = self.s.TEXTS[case].replace("/", "").replace("冲泡，", "冲泡")
            for pause in "，,。．.、；;：:！!？?…·“”‘’「」『』《》〈〉【】（）()[]{}'\"":
                value = ref.replace(target, pause + target)
                with self.subTest(case=case, pause=pause):
                    sc = self.s.score(case, value)
                    self.assertEqual(sc["errors"], 0)
                    self.assertTrue(sc["ok"] and sc["checks"]["field0"])
                if pause in "，：:·":
                    pairs.append((case, "field0", value.replace(amount, changed), value.replace(target, wrong)))
            for opening, closing in (("“", "”"), ("《", "》"), ("(", ")"), ("【", "】"), ('"', '"')):
                for token in (target, amount):
                    with self.subTest(case=case, token=token, quote=opening):
                        self.assertTrue(self.s.score(case, ref.replace(token, opening + token + closing))["ok"])
            for separator in ("：", ":", "·", "…", "、", "”", "）"):
                with self.subTest(case=case, separator=separator):
                    self.assert_bad_field(case, target, target[0] + separator + target[1:], 0)
                    self.assert_bad_field(case, amount, amount[0] + separator + amount[1:], 1)
                for mark in ("-", "﹪", "–", ".", "․", "﹒", "．", "٫", "\u0609", "\u060a", "٬", "*"):
                    with self.subTest(case=case, separator=separator, mark=mark):
                        self.assert_bad_field(case, amount, mark + separator + amount, 1)
        self.assert_replay_excludes(pairs)

    def test_middle_dots_only_veto_a_bare_amount(self):
        pairs = []
        for case, target, value, ascii_value in (
                ("F3", "第一杯", "七", "7"), ("F4", "周三", "十五", "15")):
            ref = self.s.TEXTS[case].replace("/", "")
            for dot in ("·", "・", "‧", "\uff65", "\u0387", "\u2e31"):
                for gap in ("", "，", " ", " ， "):
                    with self.subTest(case=case, pause=dot + gap):
                        self.assertTrue(self.s.score(case, ref.replace(target, dot + gap + target))["ok"])
                    for number in (value, ascii_value):
                        base = ref.replace(value, number)
                        candidate = ref.replace(value, dot + gap + number)
                        pairs.append((case, "field1", base, candidate))
                        with self.subTest(case=case, prefix=dot + gap, number=number):
                            self.assert_bad_field(case, value, dot + gap + number, 1)
        self.assert_replay_excludes(pairs)

    def test_modified_weekday_ordinal_and_decimal_block_fast_replay(self):
        f3, f4 = (self.s.TEXTS[c].replace("/", "") for c in ("F3", "F4"))
        old = f4.replace("下午", "上午").replace("十五", "十六")
        pairs = [("F4", "field0", old, f4.replace("周三", "周三" + unit))
                 for unit in ("點五", "點半", "分半", "小时", "分鐘")]
        pairs += [("F4", "field0", f4.replace("下午", "晚上"), f4.replace("下午", modifier))
                  for modifier in ("左右", "以前")]
        pairs += [
            ("F4", "field0", old.replace("上午", "上午吗"), f4.replace("下午", "到周五")),
            ("F4", "field0", f4.replace("下午", "上午"), f4.replace("周三", "约周三")),
            ("F3", "field0", f3.replace("只倒七", "只慢慢地倒八"), f3.replace("第一杯", "第一杯到第二杯")),
            ("F3", "field0", f3.replace("只倒", "只慢慢倒"), f3.replace("第一杯", "第一杯左右")),
        ]
        for ref, case, token, number in ((f3, "F3", "七", "7"), (f4, "F4", "十五", "15")):
            pairs += [(case, "field1", ref.replace(token, number), ref.replace(token, dot + number))
                      for dot in ("․", "﹒")]
        self.assert_replay_excludes(pairs)

    def test_field_and_operator_losses_survive_jsonl_replay(self):
        f3, f4 = (self.s.TEXTS[c].replace("/", "") for c in ("F3", "F4"))
        a = f4.replace("周三", "周二").replace("开场前", "开课前")
        pairs = [("F4", "field1", a, f4.replace("十五", prefix + "十五"))
                 for prefix in ("负数", "正数", "至少", "小于", "约")]
        pairs += [("F3", "negation", f3.replace("把茶叶", "然后把茶叶"), f3.replace("把茶叶", op + "把茶叶"))
                  for op in ("避免", "拒绝", "跳过", "取消", "停止")]
        self.assert_replay_excludes(pairs)

    def assert_replay_excludes(self, pairs):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tail_screen import read_run

        template = self.fast_candidate(1700)
        for case, field, old, new in pairs:
            key = case + "-E-245"
            with self.subTest(candidate=new), TemporaryDirectory() as tmp:
                scores = [self.s.score(case, text) for text in (old, new)]
                self.assertGreaterEqual(scores[0]["errors"], scores[1]["errors"])
                self.assertTrue(all(s["deletions"] == 0 for s in scores))
                runs = copy.deepcopy(template)
                replay = {}
                for (r, t), run in runs.items():
                    rows = run["rows"]
                    idx = next(i for i, x in enumerate(rows) if x["id"] == key)
                    item = self.s.row(key, "天气不好", new if t == 2 else old, "ok", rows[idx]["wait_ms"])
                    self.assertEqual({p["choice"] for p in item["paths"].values()}, {"conflict"})
                    rows[idx] = measured(item)
                    path = Path(tmp) / f"R{r}-{t}.jsonl"
                    header = dict(phase=f"R{r}", threads=t, planned=[x["id"] for x in rows])
                    path.write_text("\n".join(map(json.dumps, [header, *rows, dict(cpu_s=1, rss_bytes=10)])))
                    replay[r, t] = read_run(path, header["phase"], t)
                outcome = self.s.choose(runs)
                self.assertEqual(outcome, self.s.choose(replay))
                self.assertIsNone(outcome["winner"])
                for r in (1, 2):
                    self.assertIn(f"R{r}:{key}:{field}", outcome["excluded"][2])

    def fast_candidate(self, fast=1570):
        runs = {}
        for r in (1, 2):
            for t in self.s.CONFIGS:
                wait = fast if t == 2 else 1800
                rows = []
                for k in self.s.PLAN:
                    text = self.s.TEXTS[k[:2]].replace("/", "")
                    rows.append(measured(self.s.row(k, text, text, "ok", wait)))
                runs[r,t] = dict(rows=rows if r == 1 else rows[::-1], cpu_s=1, rss_bytes=10)
        return runs

    def test_selection_rechecks_target_stratum_across_both_rounds(self):
        runs = self.fast_candidate()
        for n in (48000, 127999, 128000, 192000, 192001):
            with self.subTest(samples=n):
                for run in runs.values():
                    for item in run["rows"]:
                        size = n if item["id"] == "F4-E-245" else 48000
                        lengths = [size] if size <= 192000 else [144000, size - 144000]
                        item.update(final_samples=size, segment_samples=lengths)
                        item["trace"].update(budget_ms=2000 * len(lengths),
                                             spans=[[k, i, i + 1] for i, k in enumerate(lengths, 1)])
                if n in (128000, 192000):
                    self.assertEqual(self.s.choose(runs)["winner"], 2)
                else:
                    with self.assertRaisesRegex(ValueError, "target coverage"):
                        self.s.choose(runs)

    def test_inconsistent_or_missing_evidence_stops_even_a_fast_winner(self):
        runs = self.fast_candidate()
        self.assertEqual(self.s.choose(runs)["winner"], 2)
        for change in (dict(release_ms=3000, late=True, occupancy_ms=2999.9),
                       dict(worker_exited=None), dict(failure="error", failure_ms=500),
                       dict(drain_end_ms=1570), dict(check_ms=.01), dict(late=True),
                       dict(occupancy_ms=0), dict(spans=[]), dict(budget_ms=4000),
                       dict(spans=[[159999, 1, 1567]]), dict(start_ms=float("nan"))):
            with self.subTest(change=change):
                altered = copy.deepcopy(runs)
                altered[1, 2]["rows"][0]["trace"].update(change)
                with self.assertRaises(ValueError):
                    self.s.choose(altered)
        for field in ("final_matches", "final_samples", "segment_samples", *runs[1,2]["rows"][0]["trace"]):
            with self.subTest(missing=field):
                altered = copy.deepcopy(runs)
                row = altered[1, 2]["rows"][0]
                (row if field in row else row["trace"]).pop(field)
                with self.assertRaises(ValueError):
                    self.s.choose(altered)

    def test_wait_budget_starts_at_slot_and_failures_keep_distinct_evidence(self):
        key = "F1-T-190"
        text = self.s.TEXTS["F1"]
        timely = measured(self.s.row(key, text, text, "ok", 2002))
        timely["trace"].update(acquire_ms=3, start_ms=3, check_ms=2002, occupancy_ms=1997,
                               spans=[[160000, 4, 1999]])
        self.s.verify_record(timely)
        for status, wait in (("timeout", 2005), ("error", 20), ("busy", 5), ("rejected", 2001)):
            item = measured(self.s.row(key, text, None, status, wait))
            self.s.verify_record(item)
            if status == "error":
                item["trace"].update(worker_exited=None, spans=[], failure_ms=18, check_ms=.2)
                self.s.verify_record(item)

    def test_inconsistent_synchronous_dispatch_or_score_cannot_flip_selection(self):
        runs = {}
        for r in (1, 2):
            for t in self.s.CONFIGS:
                rows = []
                for key in self.s.PLAN:
                    text = self.s.TEXTS[key[:2]].replace("/", "")
                    wait = 1570 if t == 2 else 1800
                    if key == "F4-T-190":
                        item = self.s.row(key, text, None, "error", 1500)
                    elif key == "F1-T-190":
                        changed = text + ("啊啊" if (r, t) == (1, 2) else "啊")
                        item = self.s.row(key, changed, changed, "ok", wait)
                    else:
                        item = self.s.row(key, text, text, "ok", wait)
                    rows.append(measured(item))
                runs[r,t] = dict(rows=rows if r == 1 else rows[::-1], cpu_s=1, rss_bytes=10)
        self.assertIsNone(self.s.choose(runs)["winner"])
        damaged = copy.deepcopy(runs)
        bad = next(x for x in damaged[1,2]["rows"] if x["id"] == "F4-T-190")
        bad["second"] = bad["first"]
        with self.subTest(case="failure with perfect score"), self.assertRaises(ValueError):
            self.s.choose(damaged)
        item = measured(self.s.row("F1-T-190", self.s.TEXTS["F1"], None, "timeout", 2005))
        self.s.verify_record(item)  # Real worker drains later.
        t = item["trace"]
        t.update(worker_exited=None, spans=[], failure="error", check_ms=.2, failure_ms=2006,
                 release_ms=2006, occupancy_ms=2005.9)
        with self.subTest(case="synchronous release after return"), self.assertRaises(ValueError):
            self.s.verify_record(item)
        t.update(failure_ms=2004, release_ms=2004, occupancy_ms=2003.9, late=False)
        self.s.verify_record(item)

    def test_consistency_of_present_scores_paths_and_counts(self):
        text = self.s.TEXTS["F1"]
        for status in ("timeout", "error", "busy", "missing", "rejected", "ok"):
            record = measured(self.s.row("F1-T-190", text, text if status == "ok" else None,
                                         status, 2005 if status == "timeout" else 1000))
            self.s.verify_record(record)
            for change in (dict(chars=12), dict(errors=-1), dict(deletions=14), dict(errors=0.5),
                           dict(ok=not record["second"]["ok"]), dict(checks={})):
                with self.subTest(status=status, change=change), self.assertRaises(ValueError):
                    altered = copy.deepcopy(record)
                    altered["second"].update(change)
                    self.s.verify_record(altered)
            for path in ("Chat", "Notes"):
                for choice, outcome in [("same" if status != "ok" else "fallback", "ok"),
                                        (record["paths"][path]["choice"], "wrong"),
                                        ("conflict", "repeat")]:
                    with self.subTest(status=status, path=path, choice=choice), self.assertRaises(ValueError):
                        altered = copy.deepcopy(record)
                        altered["paths"][path] = dict(choice=choice, outcome=outcome)
                        self.s.verify_record(altered)
            with self.subTest(status=status, replace=True), self.assertRaises(ValueError):
                record["second"] = self.s.score("F1", None if status == "ok" else text)
                self.s.verify_record(record)

    def test_id_gate_and_ties(self):
        def sample(key):
            case = key[:2]
            text = self.s.TEXTS[case].replace("/", "")
            return self.s.row(key, text, text, "ok", 1000)

        runs = {}
        for r in (1, 2):
            for t in (4, 2, 3, 6):
                rows = [sample(k) for k in self.s.PLAN]
                if r == 2:
                    rows.reverse()
                for row in rows:
                    row["wait_ms"] = {4: 1000, 2: 960, 3: 940, 6: 980}[t]
                    measured(row)
                runs[r, t] = dict(rows=rows, cpu_s=100, rss_bytes=100000)
        self.assertEqual(self.s.choose(runs)["winner"], 2)
        unsafe = copy.deepcopy(runs)
        unsafe[1, 3]["rows"][0]["paths"]["Notes"] = {"choice":"control_or_action", "outcome":"lost"}
        with self.assertRaises(ValueError):
            self.s.choose(unsafe)
        mismatch = copy.deepcopy(runs)
        for (r, t), run in mismatch.items():
            for item in run["rows"]:
                item["wait_ms"] = 1700 if t == 2 else 1800
                measured(item)
                if t == 2:
                    item["trace"]["wait_ms"] = 1790
        with self.assertRaises(ValueError):
            self.s.choose(mismatch)
        for field in ({"check_ms": 1801}, {"worker_exited": False}, {"acquire_ms": .1, "released": False}):
            with self.subTest(trace=field):
                damaged = copy.deepcopy(runs)
                damaged[1, 4]["rows"][0]["trace"].update(field)
                with self.assertRaises(ValueError):
                    self.s.choose(damaged)
        for key, value in (("cpu_s", 105.0001), ("rss_bytes", 100000 + 16 * 2**20 + 1)):
            failed = copy.deepcopy(runs)
            failed[1, 2][key] = value
            self.assertEqual(self.s.choose(failed)["winner"], 3)
        for status in ("busy", "error", "missing", "rejected", "timeout"):
            failed = copy.deepcopy(runs)
            first = self.s.TEXTS["F1"]
            failed[1, 2]["rows"][0] = measured(self.s.row("F1-T-190", first, None, status,
                                                           2004 if status == "timeout" else 960))
            self.assertEqual(self.s.choose(failed)["winner"], 3)
        for r in (1, 2):
            for t in (4, 2, 3, 6):
                item = runs[r, t]["rows"][0]
                k = item["id"]
                status = "timeout" if t == 4 else "rejected"
                runs[r, t]["rows"][0] = self.s.row(k, self.s.TEXTS[k[:2]].replace("/", ""),
                                                   None, status, 2004 if t == 4 else 1500)
                measured(runs[r, t]["rows"][0])
        self.assertIsNone(self.s.choose(runs)["winner"])
        runs[1, 4]["rows"].pop()
        with self.assertRaises(ValueError):
            self.s.choose(runs)


class Observation(unittest.TestCase):
    def setUp(self):
        import tail_measure
        self.m = tail_measure

    def test_cancel_during_accounting_never_delivers(self):
        now, cancel = [0], threading.Event()
        listener = self.m.Observed(lambda _: "标题", clock=lambda: now[0])
        real = self.m.stratum
        def interrupted(pcm):
            now[0] = .8
            cancel.set()
            return real(pcm)
        with patch.object(self.m, "stratum", interrupted):
            self.assertIsNone(listener.read(b"12", "标题", cancel, long=True))
        info = listener.finish()
        self.assertEqual(info["status"], "cancelled")
        self.assertEqual(info["cancel_ms"], 800)

    def test_equal_timestamps_follow_observed_event_order(self):
        start = threading.Thread.start
        for first in ("error", "cancelled"):
            with self.subTest(first=first):
                cancel = threading.Event()
                def decode(_):
                    if first == "cancelled":
                        cancel.set()
                    raise RuntimeError
                def stall(thread):
                    start(thread)
                    thread.join(timeout=1)
                    cancel.set()
                listener = self.m.Observed(decode, clock=lambda: .5)
                with patch.object(threading.Thread, "start", stall):
                    self.assertIsNone(listener.read(b"12", "标题", cancel, long=True))
                info = listener.finish()
                self.assertEqual(info["status"], first)
                self.assertEqual(info["cancel_ms"], info["failure_ms"])

    def test_cleanup_verification_obeys_its_own_limit(self):
        join = threading.Thread.join
        for delay in (44.999, 45, 45.001):
            with self.subTest(delay=delay):
                now = [0]
                listener = self.m.Observed(lambda _: "标题", clock=lambda: now[0])
                self.assertEqual(listener.read(b"12", "标题", threading.Event(), long=True), "标题")
                def stall(thread, timeout):
                    join(thread, timeout)
                    now[0] += delay
                with patch.object(threading.Thread, "join", stall):
                    info = listener.finish()
                self.assertEqual(info["drained"], delay <= 45)
                self.assertTrue(info["worker_exited"])

    def test_untrusted_trace_cannot_enter_selection(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tail_screen import read_run
        with TemporaryDirectory() as scratch:
            path = Path(scratch) / "R1-2.jsonl"
            key = "F1-T-190"
            for wait in (1790, None, float("nan"), True):
                with self.subTest(wait=wait):
                    record = dict(id=key, status="ok", wait_ms=1700,
                                  trace=dict(status="ok", drained=True, wait_ms=wait))
                    batch = [dict(phase="R1", threads=2, planned=[key]), record,
                             dict(cpu_s=1, rss_bytes=2)]
                    path.write_text("\n".join(map(json.dumps, batch)))
                    with self.assertRaises(ValueError):
                        read_run(path, "R1", 2)

    def test_late_thread_start_failure_and_invalid_input(self):
        now = [0]
        def fail(thread):
            now[0] = 2.001
            raise RuntimeError
        listener = self.m.Observed(Mock(), clock=lambda: now[0])
        with patch.object(threading.Thread, "start", fail):
            self.assertIsNone(listener.read(b"12", "标题", threading.Event(), long=True))
        self.assertEqual(listener.finish()["status"], "timeout")
        for bad in (b"", b"1", bytes(self.m.MAX_PCM+2)):
            with self.subTest(length=len(bad)):
                self.assertIsNone(listener.read(bad, "标题", threading.Event(), long=True))
                self.assertEqual(listener.finish()["status"], "not_dispatched")

    def test_vad_bytes_and_strata(self):
        for n, target, count in [(127999, False, 1), (128000, True, 1),
                                 (192000, True, 1), (192001, False, 2)]:
            info = self.m.stratum(bytes(n * 2))
            self.assertEqual((info["samples"], info["target"], info["segments"]), (n, target, count))
        for bad in (b"", b"x", bytes(self.m.MAX_PCM + 2)):
            with self.assertRaises(ValueError):
                self.m.stratum(bad)
        source = b"\x00\x20" * 160000 + bytes(84000)
        audio, stats = self.m.vad(source, paced=False, feed=lambda b: None)
        self.assertEqual(len(audio), 2 * 162560)
        self.assertEqual(audio, source[:len(audio)])
        self.assertEqual(stats["packets"], (202000 + 127) // 128)
        with self.assertRaises(ValueError):
            self.m.vad(source, paced=False, feed=lambda b: None, expected=bytes(len(audio)))

    def test_screen_uses_final_not_caption_or_unsafe_input(self):
        from tail_screen import trial
        from tail_score import TEXTS, verify_record
        import json

        original = TEXTS["F1"]
        source = b"\x00\x20" * 16000 + bytes(84000)
        expected = source[:2 * 18560]
        for result, status in [(original, "ok"), ("确认编码", "rejected"), (TimeoutError(), "error")]:
            listener = self.m.Observed(Mock(side_effect=[result]))
            record = trial("F1-T-190", source, expected, lambda: lambda _: "批准运行",
                           lambda _: original, listener, paced=False)
            self.assertEqual(record["status"], status)
            verify_record(record)
            for name in ("worker_exited", "check_ms", "final_matches"):
                damaged = copy.deepcopy(record)
                (damaged if name in damaged else damaged["trace"]).pop(name)
                with self.assertRaises(ValueError):
                    verify_record(damaged)
            self.assertTrue(record["final_matches"])
            self.assertEqual(record["final_samples"], len(expected)//2)
            self.assertTrue(record["trace"]["drained"])
            for path in record["paths"].values():
                self.assertEqual(path["choice"], "same" if status == "ok" else "fallback")
            self.assertNotIn(original, json.dumps(record, ensure_ascii=False))
        for mismatch in (expected[:-2], expected[2:], expected[:-2] + b"12"):
            decode = Mock()
            with self.assertRaises(ValueError):
                trial("F1-T-190", source, mismatch, lambda: lambda _: "临时",
                      decode, self.m.Observed(decode), paced=False)
            decode.assert_not_called()

    def test_actual_deadline_not_request_time(self):
        for elapsed, expected in [(1.999, "ok"), (2, "timeout"), (2.001, "timeout")]:
            at = [0.0]
            def decode(_):
                at[0] += elapsed
                return "标题"
            listener = self.m.Observed(decode, clock=lambda: at[0])
            acquire = listener.slot.acquire
            def delayed(*args, **kwargs):
                at[0] = .003
                return acquire(*args, **kwargs)
            with patch.object(listener.slot, "acquire", delayed):
                value = listener.read(bytes(2), "标题", threading.Event(), long=True)
            info = listener.finish()
            self.assertEqual(info["status"], expected)
            self.assertEqual(value is not None, expected == "ok")
            self.assertGreater(info["wait_ms"], 2000)
            self.assertTrue(info["drained"])

    def test_read_back_observed_timeout_and_busy_after_cleanup(self):
        from tail_score import TEXTS, row, verify_record

        first = TEXTS["F1"]
        now = [0.]
        def late(_):
            now[0] = 2.001
            return first

        for status in ("timeout", "busy"):
            with self.subTest(status=status):
                listener = self.m.Observed(late, clock=lambda: now[0])
                if status == "busy":
                    listener.slot.acquire()
                try:
                    self.assertIsNone(listener.read(bytes(320000), first, threading.Event(), long=True))
                finally:
                    if status == "busy":
                        listener.slot.release()
                trace = listener.finish()
                self.assertEqual(trace["status"], status)
                result = row("F1-T-190", first, None, status, trace["wait_ms"])
                result.update(trace=trace, final_matches=True, final_samples=160000, segment_samples=[160000])
                verify_record(result)

    def test_worker_start_error_and_early_failure_before_delayed_wakeup(self):
        decoder = Mock()
        listener = self.m.Observed(decoder)
        with patch.object(threading.Thread, "start", side_effect=RuntimeError):
            self.assertIsNone(listener.read(b"12", "标题", threading.Event(), long=True))
        decoder.assert_not_called()
        with self.subTest(start=False):
            self.assertEqual(listener.finish()["status"], "error")
        start = threading.Thread.start
        for when, outcome, expected in [(1.999, TimeoutError(), "error"), (1.999, "", "rejected"),
                                         (1.999, "确认编码", "rejected"), (1.999, "标题", "timeout"),
                                         (2.001, TimeoutError(), "timeout"), (2, "", "timeout")]:
            with self.subTest(when=when, outcome=outcome):
                now = [0]
                def decode(_):
                    now[0] = when
                    if isinstance(outcome, Exception):
                        raise outcome
                    return outcome
                def stall(thread):
                    start(thread)
                    thread.join(timeout=1)
                    now[0] = 2.001
                listener = self.m.Observed(decode, clock=lambda: now[0])
                with patch.object(threading.Thread, "start", stall):
                    self.assertIsNone(listener.read(b"12", "标题", threading.Event(), long=True))
                info = listener.finish()
                self.assertEqual(info["status"], expected)
                self.assertTrue(info["drained"])

    def test_slot_release_before_first_decode_is_not_worker_exit(self):
        for reason in ("cancelled", "timeout"):
            with self.subTest(reason=reason):
                self._pause_after_release(reason)

    def _pause_after_release(self, reason):
        cancel, released, leave = threading.Event(), threading.Event(), threading.Event()
        decoder = Mock()
        now = [0]
        listener = self.m.Observed(decoder, clock=lambda: now[0])
        start = threading.Thread.start
        def hold(thread):
            run = thread.run
            def pause():
                if reason == "cancelled":
                    cancel.set()
                else:
                    now[0] = 2.001
                run()
                released.set()
                leave.wait(3)
            thread.run = pause
            start(thread)
        try:
            with patch.object(threading.Thread, "start", hold):
                self.assertIsNone(listener.read(b"12", "标题", cancel, long=True))
            self.assertTrue(released.wait(1))
            decoder.assert_not_called()
            info = listener.finish(limit=.01)
            self.assertFalse(info["drained"])
            self.assertEqual(info["status"], reason)
            self.assertTrue(info["released"])
            self.assertFalse(info["worker_exited"])
        finally:
            leave.set()
        info = listener.finish(limit=1)
        self.assertTrue(info["drained"] and info["worker_exited"])
        self.assertGreaterEqual(info["drain_end_ms"], info["drain_start_ms"])

    def test_later_cancellation_preserves_first_failure_and_blocks_consumption(self):
        start = threading.Thread.start
        for when, value, stop, expected in [
                (2.001, "标题", 2.011, "timeout"), (.5, TimeoutError(), .6, "error"),
                (.5, "", .6, "rejected"), (.5, "标题", .6, "cancelled"),
                (.5, TimeoutError(), 2.011, "error"),
                (1.999, "标题", 2.011, "timeout")]:
            with self.subTest(when=when, expected=expected):
                now, cancel = [0], threading.Event()
                def decode(_):
                    now[0] = when
                    if isinstance(value, Exception):
                        raise value
                    return value
                def stall(thread):
                    start(thread)
                    thread.join(timeout=1)
                    now[0] = stop
                    cancel.set()
                listener = self.m.Observed(decode, clock=lambda: now[0])
                with patch.object(threading.Thread, "start", stall):
                    self.assertIsNone(listener.read(b"12", "标题", cancel, long=True))
                info = listener.finish()
                self.assertEqual(info["status"], expected)
                self.assertEqual(info.get("cancel_ms"), stop * 1000)
                self.assertTrue(info["drained"])

    def test_rejection_early_exception_and_cross_segment_controls(self):
        for parts, expected in [(["", "标题"], "rejected"), (["标题", ""], "rejected"),
                                (["标题", TimeoutError()], "error"), (["请确认", "编码"], "rejected"),
                                (["一二", "三四"], "rejected"), (["二", "十个字符"], "ok"),
                                (["十个", "字符"], "ok"), (["不", "改后端"], "ok"),
                                (["搜索", "框"], "ok")]:
            with self.subTest(expected=expected):
                listener = self.m.Observed(Mock(side_effect=parts))
                result = listener.read(bytes(384002), "标题", threading.Event(), long=True)
                info = listener.finish()
                self.assertEqual(info["status"], expected)
                self.assertEqual(result, "".join(parts) if expected == "ok" else None)
                self.assertTrue(info["drained"])
                self.assertEqual(info["budget_ms"], 4000)

    def test_cancel_late_return_busy_and_actual_release(self):
        release, started, cancel = threading.Event(), threading.Event(), threading.Event()
        def decode(data):
            if data == b"12":
                started.set()
                release.wait(3)
                return "旧句子"
            return "新句子"
        listener = self.m.Observed(decode)
        with patch.object(acoustic, "WAIT", .05):
            self.assertIsNone(listener.read(b"12", "标题", cancel, long=True))
        self.assertTrue(started.wait(1))
        try:
            pending = listener.finish(limit=.01)
            self.assertEqual(pending["status"], "timeout")
            self.assertFalse(pending["drained"])
            self.assertIsNone(listener.read(b"34", "新句", cancel, long=True))
            self.assertEqual(listener.finish(limit=.01)["status"], "busy")
        finally:
            release.set()
        self.assertTrue(listener.slot.acquire(timeout=1))
        listener.slot.release()
        self.assertEqual(listener.read(b"34", "新句", cancel, long=True), "新句子")
        self.assertEqual(listener.finish()["status"], "ok")
        def interrupt(_):
            cancel.set()
            return "标题"
        listener = self.m.Observed(interrupt)
        self.assertIsNone(listener.read(bytes(384002), "标题", cancel, long=True))
        self.assertEqual(listener.finish()["status"], "cancelled")
