"""Create a checked change to the current Spec from final local speech."""

import json
import re

from local_spec import card_payload, validate_notes
from project_model import FIELDS, _card
from serve import unique_fields

LABELS = ("类型", "目标", "行为", "限制", "验收", "回答")
PROMPT = """直接和对方用简洁中文对话，记录最新一句需求的增量。追问时用“你”，不向第三方建议询问用户。仅讨论，不能执行任务。
类型有六种：
追问：用户没说要改成怎样，回答问一个问题，例如“想改标题”需要追问具体标题。
咨询：用户聊天、提问或确认，只回答不记录。
限制：只提出不改什么，不改变行为。
修改：新需求、回答上轮追问。
补充：在之前的需求上增加细节，只写新增部分。
订正：用户改口，用新值替代冲突旧值。
没有变化的字段一律填空字符串，只输出 JSON。行为写实际修改效果，验收写能看到的结果。
示例
用户：改下导航
{"类型":"追问","目标":"修改导航","行为":"","限制":"","验收":"","回答":"想调整哪个导航项，改成什么样？"}
用户：把首页链接改为工作台
{"类型":"修改","目标":"修改首页链接","行为":"首页链接改为工作台","限制":"","验收":"看到工作台链接","回答":""}
用户：保留现在的字号
{"类型":"限制","目标":"","行为":"","限制":"保留现在的字号","验收":"","回答":""}
用户：不对，改成主页
{"类型":"订正","目标":"","行为":"首页链接改为主页","限制":"","验收":"看到主页链接","回答":""}
用户：点击后打开个人主页
{"类型":"补充","目标":"","行为":"点击后打开个人主页","限制":"","验收":"点击链接进入个人主页","回答":""}
用户：你觉得怎么样
{"类型":"咨询","目标":"","行为":"","限制":"","验收":"","回答":"主页简洁明了，便于用户找到入口。"}
示例结束。"""

TYPES = ("咨询", "追问", "修改", "订正", "补充", "限制")
BOUNDARY = re.compile(
    r"^(?:请|只要|但是|嗯|就|还有|记得|，|\s)*(?:保留|不改|不要改|别改|别动|不要动|保持|禁止)"
)
LIMIT = re.compile(
    r"长度限制|限制.{0,10}长度|字数上限|最大长度|字符上限|最多.{0,3}个字"
)
N = r"(?:[1-9][0-9]{0,4}|[一二三四五六七八九十百千两][零一二三四五六七八九十百千两]{0,6})"
COUNT = re.compile(rf"{N}\s*个?字(?:符)?")
UPPER = re.compile(
    rf"(?:不对[，, ]*)?(?:改成|改为|换成|调整为|先?限制为)?(?:最多允许|最多是?|不超过|上限[为是]?)?"
    rf"\s*(?P<limit>{N})\s*(?:个(?:字符?)?|字符?)?(?P<tail>[，,；。 ]*(?:超[过出限长]|多[了于]).+)?"
)
ASK_LIMIT = "最多允许多少个字符？"
DEFAULT = "不改无关功能"


BOUND = re.compile(rf"最多({N})个字符([，, ]*(?:超[过出限长]|多[了于])[^；。]*)?")


ASK_FIELD = "要修改哪一个长度上限？"
FIELD = r"[a-zA-Z0-9_\u4e00-\u9fff]{1,32}"
FIELD_CHANGE = re.compile(
    rf"(?:把|将)?(?P<name>{FIELD}?)(?:的?(?:字数|长度)?上限)?(?P<edit>(?:改成|改为|换成|调整为|限制为).+)"
)


def limit_question(raw, old):
    if not old["goal"]:
        return ASK_LIMIT  # the initial goal already records the subject
    name = re.fullmatch(
        rf"(?:请|再|另外|同时|也|帮我)*(?:给|为|把|限制)?({FIELD}?)(?:的|也)?(?:增加|加上|加个|加一个|设置|设个|加)?"
        r"(?:长度限制|字数上限|最大长度|字符上限|长度)",
        raw,
    )
    if name and name[1] not in ("加", "加个", "加一个", "设置", "增加", "再", "也"):
        return name[1] + ASK_LIMIT
    return ASK_FIELD if BOUND.search(old["behavior"]) else ASK_LIMIT


def upper_bound(raw, old):
    # A new question names its field. A correction must identify one
    # existing bound. Repeated numbers on different fields are independent.
    question = old["question"]
    pending = question.endswith(ASK_LIMIT)
    if question and not pending and question != ASK_FIELD:
        return None
    if not pending and not question and not BOUND.search(old["behavior"]):
        return None
    target = question.removesuffix(ASK_LIMIT) if pending else ""
    if re.search(r"别|不要|不想|不用|不需要|不是|取消|去掉", raw):
        return None
    named = FIELD_CHANGE.fullmatch(raw)
    if named and named["name"] not in ("不对", "先", "还是"):
        if COUNT.search(named["name"]):
            return None
        if target and target != named["name"]:
            return dict(old)
        target, raw = named["name"], named["edit"]
    elif question == ASK_FIELD:
        if re.fullmatch(FIELD, raw) and raw in old["behavior"] and not COUNT.search(raw):
            return dict(old, question=raw + ASK_LIMIT)
        return dict(old)
    bounds = list(BOUND.finditer(old["behavior"]))
    if not target and not pending and len(bounds) == 1:
        # Capture the explicit field, if any, even for a bare “改成十二个”.
        prefix = re.split(r"[，。；,;]", old["behavior"][:bounds[0].start()])[-1]
        if re.fullmatch(FIELD, prefix):
            target = prefix
    if target:
        matches = [m for m in bounds if re.split(r"[，。；,;]", old["behavior"][:m.start()])[-1] == target]
    else:
        matches = bounds
    current = matches[0] if len(matches) == 1 else None
    raw = re.sub(r"^超过上线(?=时|后|就|则)", "超过上限", raw)
    limit = UPPER.fullmatch(raw)
    if limit and len(COUNT.findall(raw)) <= 1:
        if len(matches) > 1 or (target and not matches and not pending):
            return dict(old, question=ASK_FIELD)
        if current and not pending and not COUNT.search(raw) and not re.search("最多|上限|改成|改为|调整为", raw):
            return None
        value = limit["limit"]
        tail = limit["tail"] or (current[2] if current else "")
    elif re.match(r"(?:超[过出限长]|多[了于])(?:上限)?(?:时|后|就|则|要|的)", raw):
        if not current:
            return dict(old, question=question or ASK_FIELD)
        value = current[1]
        tail = "，" + raw
    else:
        return None

    rule = target + "最多" + value + "个字符" + (tail or "")
    spec = dict(old, question="")
    if not current:
        spec["behavior"] = "；".join(filter(None, (old["behavior"], rule)))
        spec["acceptance"] = "；".join(filter(None, (old["acceptance"], "检查输入上限，" + rule)))
        return spec
    before = target + current[0]
    start = current.start() - len(target)
    spec["behavior"] = old["behavior"][:start] + rule + old["behavior"][current.end():]
    for key in ("goal", "acceptance"):
        field = old[key]
        if field.count(before) > 1:
            return dict(old, question="验收或目标中有重复的上限，具体要改哪一处？")
        if before in field:
            spec[key] = field.replace(before, rule, 1)
        elif not target and len(bounds) == 1 and len(COUNT.findall(field)) == 1:
            spec[key] = COUNT.sub(
                lambda m: m[0].replace(current[1], value, 1)
                if re.fullmatch(rf"{current[1]}\s*个?字符?", m[0]) else m[0], field
            )
    if rule not in spec["acceptance"]:
        spec["acceptance"] = append(spec["acceptance"], "检查输入上限，" + rule)
    return spec


COLOR = r"[深浅亮暗]?[红橙黄绿青蓝紫黑白灰粉棕金银]色"
ASK_COLOR = rf"想把哪个元素换成({COLOR})？"


def color_patch(raw, old):
    pending = re.fullmatch(ASK_COLOR, old["question"])
    change = re.fullmatch(
        rf"(?:不对[，, ]*)?(?:还是|就)?(?:改成|换成|改为|用)({COLOR})吧?", raw
    )
    if pending:
        # Bind the spoken element to exactly one clause, even when several
        # share a colour. An unrelated addition is handled by resolve().
        target = re.sub(r"^(?:只改|改|就|是)", "", raw)
        target = re.sub(rf"(?:改成|换成|改为)?{pending[1]}$", "", target)
        if not target or target not in old["behavior"]:
            return None
        after = pending[1]
    elif change and not old["question"]:
        target, after = "", change[1]
    else:
        return None

    focus = [
        clause for clause in re.split(r"[；。;,，]", old["behavior"])
        if target in clause and re.search(COLOR, clause)
    ]
    if not focus and not pending:
        return None
    ask = dict(old, question="想把哪个元素换成" + after + "？")
    if len(focus) != 1 or len(re.findall(COLOR, focus[0])) != 1 or re.search(r"[和与及、或]|都|一起", focus[0]):
        return ask
    before = re.search(COLOR, focus[0])[0]
    if before in old["non_goals"]:
        return dict(old, question="新颜色与保留项可能冲突，具体要改哪一处？")
    spec = dict(old, question="")
    for key in ("goal", "behavior", "acceptance"):
        parts = re.split(r"([；。;,，])", old[key])
        indices = [i for i, part in enumerate(parts) if target in part and before in part]
        if not indices and before in old[key] and old[key].count(before) == 1 and old["behavior"].count(before) == 1:
            indices = [next(i for i, part in enumerate(parts) if before in part)]
        if len(indices) > 1:
            return ask
        if indices:
            i = indices[0]
            if parts[i].count(before) != 1:
                return ask
            parts[i] = parts[i].replace(before, after, 1)
            spec[key] = "".join(parts)
    return spec


def dialogue_payload(turns, previous):
    req = json.loads(card_payload(turns))
    context = "；".join(
        previous[k]
        for k in FIELDS[:4]
        if previous and previous[k] and previous[k] != DEFAULT
    )
    text = (
        ("已知需求：" + context + "\n" if context else "")
        + ("上轮追问：" + previous["question"] + "\n" if previous and previous["question"] else "")
        + "用户：" + "。".join(turns)
    )
    req["messages"] = [
        {"role": "system", "content": PROMPT},
        {"role": "user", "content": text},
    ]
    schema = req["response_format"]["json_schema"]["schema"]
    schema.update(
        properties={
            key: {"type": "string", "maxLength": 64}
            if index
            else {"type": "string", "enum": list(TYPES)}
            for index, key in enumerate(LABELS)
        },
        required=list(LABELS),
    )
    return json.dumps(req).encode()


def append(before, extra):
    if not before or before in extra:
        return extra
    if not extra or extra in before:
        return before
    return before + "；" + extra


def resolve(content, turns, previous, scope):
    result = json.loads(content, object_pairs_hook=unique_fields)
    if (
        not isinstance(result, dict)
        or set(result) != set(LABELS)
        or not all(
            isinstance(v, str) and len(v) <= 64 and v.isprintable()
            for v in result.values()
        )
        or result["类型"] not in TYPES
    ):
        raise ValueError
    kind, answer = result["类型"], result["回答"].strip()
    old = previous or dict.fromkeys(FIELDS, "")
    delta = {
        k: result[label].strip() for k, label in zip(FIELDS, LABELS[1:], strict=True)
    }
    raw = "。".join(turns).strip().rstrip("。")
    corrected = upper_bound(raw, old) or color_patch(raw, old)
    if (
        re.fullmatch(ASK_COLOR, old["question"])
        and re.fullmatch("取消改色|颜色不改了?|不改颜色了?", raw)
        and all(old[k] for k in FIELDS[:4])
    ):
        kept = dict(old, question="", scope=scope)
        _card(kept, scope)
        return kept, "好，保留原来的颜色。"
    if re.fullmatch(
        r"(嗯|好|好的|可以|行|就这样|这样可以|没问题|对的|没错|谢谢|明白了|，|,| )+",
        raw,
    ):
        return None, "我先保留当前方案。"
    if re.fullmatch(r"(算了|别改了|我再想想|等等|我还没想好|等一下)[吧啊]?", raw):
        return None, "我会等你继续，当前方案不变。"
    if kind == "咨询" and not corrected:
        if re.search(r"确认|提交|执行|批准|已改|已经|开始编码", answer):
            return None, "我只负责讨论方案，编码和提交需要在页面单独批准。"
        return None, answer or "我先保留当前方案。"

    spec = {k: delta[k] or old[k] for k in FIELDS}
    ask = (answer or "具体希望改成什么样？") if kind == "追问" else ""
    addition = kind == "补充" or (kind in ("修改", "订正") and re.match(r"^(再|另外|同时|还有|顺便)", raw))
    if addition and old["behavior"]:
        for key in ("behavior", "acceptance"):
            spec[key] = append(old[key], delta[key])
        spec["goal"] = old["goal"] or delta["goal"]
        ask = old["question"] or ask
    if kind == "限制" or (BOUNDARY.match(raw) and not re.search(r"[，。、,；]", raw)):
        spec = dict(old)
        prior = "" if old["non_goals"] == DEFAULT else old["non_goals"]
        spec["non_goals"] = append(prior, raw)
        ask = old["question"]
    elif delta["non_goals"] and not re.search(
        "保持|保留|不改|不要|禁止|不动|别动|不变", raw
    ):
        spec["non_goals"] = old["non_goals"]
    # Do not let an inferred upper bound (or a stale copy in another field)
    # survive a question which the user has yet to answer.
    if corrected:
        spec, ask = corrected, corrected["question"]
    elif old["question"] and (addition or kind == "限制"):
        ask = old["question"]
    elif re.fullmatch(ASK_COLOR, old["question"]):
        spec = dict(old)
        ask = old["question"]
    elif (
        LIMIT.search(raw)
        and not COUNT.search(raw)
        and not re.search(r"下限|至少|最小|不要|去掉|取消", raw)
    ):
        spec = dict(old, goal=old["goal"] or raw)
        ask = limit_question(raw, old)
    elif old["question"].endswith(ASK_LIMIT) and not re.search(r"取消|去掉", raw):
        spec = dict(old)
        ask = old["question"]
    elif (
        old["question"]
        and "标题" in old["goal"]
        and not old["behavior"]
        and re.fullmatch(r"[a-zA-Z0-9\u4e00-\u9fff]{2,16}", raw)
        and not re.search(
            r"怎么|可以|不要|不改|不对|什么|换|吗|呢|保留|取消|算了|等等|再想|不确定|以后",
            raw,
        )
    ):
        title = re.sub("^(?:就叫|叫做|改成|改为|叫)", "", raw)
        if title:
            spec = dict(
                old, behavior="标题改为" + title, acceptance="显示标题“" + title + "”"
            )
            ask = ""
    elif (
        previous
        and delta["behavior"]
        and not delta["acceptance"]
        and kind != "限制"
        and not ask
    ):
        ask = "改完后，怎样验证这个效果？"
    spec["non_goals"] = spec["non_goals"] or DEFAULT
    if not ask and not all(spec[k] for k in FIELDS[:4]):
        ask = "想改成什么样，怎样判断改好了？"
    if previous and not ask and all(old[k] == spec[k] for k in FIELDS[:4]):
        ask = "方案没有变化，请再说一次需要改动的地方。"
    spec.update(question=ask, scope=scope)
    _card(spec, scope)
    return spec, ask or "草稿已更新。" + spec["behavior"][:80] + "。请核对。"


def clarify(stream, turns, previous, scope, turn):
    validate_notes(turns)
    if previous:
        _card(previous, scope)
    data = dialogue_payload(turns, previous)
    spec, answer = resolve("".join(stream(turn, data)), turns, previous, scope)
    return spec, answer, turn.usage
