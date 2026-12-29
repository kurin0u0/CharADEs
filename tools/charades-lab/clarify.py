"""Create a checked change to the current Spec from final local speech."""

import json
import re

from local_spec import card_payload, validate_notes
from project_model import FIELDS, _card
from provider import Cancelled
from realtime import review_only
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
这是中文语音定稿，可能有停顿、语气词或同音字。先结合上轮追问理解这一句，再提取有依据的变更。
“它”“那个”只能指向追问里明确的对象。答位置时，行为和验收都写清对象和原话中的位置。
不能编造数字、单位或替用户二选一。否定、撤回和“别动”的内容必须保留。信息不足只追问缺少的一项。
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
上轮追问：导出按钮放在哪里？
用户：我想让它在右上角就好
{"类型":"修改","目标":"","行为":"导出按钮放在右上角","限制":"","验收":"导出按钮在右上角","回答":""}
用户：嗯，把按钮换成绿色，字号别动
{"类型":"修改","目标":"调整按钮颜色","行为":"按钮换成绿色","限制":"字号别动","验收":"按钮显示绿色","回答":""}
示例结束。"""

TYPES = ("咨询", "追问", "修改", "订正", "补充", "限制")
BOUNDARY = re.compile(
    r"^(?:请|只要|但是|嗯|就|还有|记得|，|\s)*(?:保留|不改|不要改|别改|别动|不要动|保持|禁止)"
)
LIMIT = re.compile(
    r"长度限制|字数限制|长数限制|限制.{0,10}长度|字数上限|最大长度|字符上限|最多.{0,3}个字"
)
N = r"(?:[1-9][0-9]{0,4}|[一二三四五六七八九十百千两][零一二三四五六七八九十百千两]{0,6})"
COUNT = re.compile(rf"{N}\s*个?字(?:符)?")
UPPER = re.compile(
    rf"(?:不对[，, ]*)?(?:改成|改为|换成|调整为|先?限制为)?"
    rf"(?:最多允许|最多是?|不超过|上限[为是]?|(?:长度限制|最大长度|字数上限|字符上限)[为是]?[，,]?)?"
    rf"\s*(?P<limit>{N})\s*(?:个(?:字符?)?|字符?)?(?P<tail>[，,；。 ]*(?:超[过出限长]|多[了于]).+)?"
)
ASK_LIMIT = "最多允许多少个字符？"
DEFAULT = "不改无关功能"
ASK_CONSTRAINT = "具体要取消哪条限制？请说出完整的保留项。"
REVOKE = re.compile(
    r"^(?:请)?(?:取消|撤销|去掉|解除)[“「]?([^，。；,;”」]*?)[”」]?(?:这条|的)?限制(?:[，。；,; ]+|$)"
)
NEGATOR = r"别|不要|不用|不想|不能|暂不|禁止|不许|不得|无需|不必|勿|不"
WITHDRAW = re.compile(
    rf"(?:我|还是|就|请|先|暂时|现在|那)*(?:算了|(?:算了)?先?(?:{NEGATOR})"
    r"再?(?:改动?|修改|动|调整|更改)了?)[吧啊]?"
)


def spoken_clauses(raw):
    """Keep coordinated objects together unless there is an independent edit."""
    for clause in re.split(r"[，,。；;]", raw):
        parts = clause.split("、")
        # A shared negation covers the whole list (不要把标题、按钮改成绿色).
        # Only detach an edit from a negation with its own named object.
        if len(parts) > 1 and DENIED_EDIT.search(clause) and not any(
            keep_clause(p) and protected_subject(p.strip()) for p in parts
        ):
            yield clause
        elif len(parts) > 1 and any(
            not keep_clause(part) and not WITHDRAW.fullmatch(part.strip()) and re.search(EDIT, part)
            for part in parts
        ):
            yield from parts
        else:
            yield clause


def withdrawn(raw):
    # Check raw speech independently of edit detection. Even a trailing
    # effect without a verb can contain a complete cancellation.
    units = [p.strip() for p in re.split(r"[，,。；;]", raw) if p.strip()]
    if any(WITHDRAW.fullmatch(p) for p in units):
        return True
    parts = [p.strip() for c in units for p in c.split("、") if p.strip()]
    stops = [p for p in parts if WITHDRAW.fullmatch(p)]
    if not stops:
        return False
    # A coordinated prohibition (标题别改、别动) can stand alone.
    # Only a bare verb can share an object. Markers of cancellation,
    # hesitation or completion (算了, 先别改, 还是不改了) always win.
    if any(p not in {"别改", "别动", "不要改", "不要动", "不改", "不动"} for p in stops):
        return True
    others = [p for p in parts if p not in stops]
    return not others or not all(keep_clause(p) for p in others)


BOUND = re.compile(rf"最多({N})个字符([，, ]*(?:超[过出限长]|多[了于])[^；。]*)?")


ASK_FIELD = "要修改哪一个长度上限？"
FIELD = r"[a-zA-Z0-9_\u4e00-\u9fff]{1,32}"
FIELD_CHANGE = re.compile(
    rf"(?:把|将)?(?P<name>{FIELD}?)(?:的?(?:字数|长度)?上限)?(?P<edit>(?:改成|改为|换成|调整为|限制为).+)"
)


def conversational(raw):
    """Strip only complete discourse markers, never edit the transcript."""
    return re.sub(r"^(?:[嗯哦啊呃诶，, ]|那个(?:[，, ]|(?=[一二三四五六七八九十两0-9]))|我觉得啊?[，, ]*|我[想说]的是)+", "", raw)


def limit_question(raw, old):
    name = re.fullmatch(
        rf"(?:请|再|另外|同时|也|帮我)*(?:给|为|把|限制)?({FIELD}?)(?:的|也)?(?:增加|加上|加个|加一个|设置|设个|加)?"
        r"(?:长度限制|字数限制|长数限制|字数上限|最大长度|字符上限|长度)",
        conversational(raw).removesuffix("吧"),
    )
    if name and name[1] not in ("加", "加个", "加一个", "设置", "增加", "再", "也"):
        return name[1] + ASK_LIMIT
    return ASK_FIELD if BOUND.search(old["behavior"]) else ASK_LIMIT


WAITING = "随后确认"
PENDING_EFFECT = "超限处理待订正为「"
EFFECT_REPLY = "」。请说“验收改为”并复述对应的新验收，或说“取消本次订正”。"
STATUS = re.compile(r"(?<!\d)[1-5][0-9]{2}(?!\d)")


def confirm_effect(raw, old):
    """Require a spoken, matching replacement before changing either field."""
    if raw == "取消本次订正":
        return dict(old, question="")
    rule = old["question"].removeprefix(PENDING_EFFECT).removesuffix(EFFECT_REPLY)
    reply = re.fullmatch(r"验收(?:条件)?(?:改为|改成)[，, ]*(.+)", raw)
    bounds = list(BOUND.finditer(old["behavior"]))
    if not reply or len(bounds) != 1 or not bounds[0][2]:
        return dict(old)
    before = bounds[0][0]
    prior = STATUS.findall(bounds[0][2])
    proposed = STATUS.findall(rule)
    if len(prior) != 1 or len(proposed) != 1 or prior == proposed:
        return dict(old)
    src, dst = prior[0], proposed[0]
    # A change of status alone can be proven by substitution. A different
    # limit, ambiguous check or additional change needs further clarification.
    if (not rule.endswith(before.replace(src, dst))
            or old["behavior"].count(src) != 1 or old["acceptance"].count(src) != 1
            or src in old["goal"] or src in old["non_goals"]):
        return dict(old)
    if STATUS.findall(reply[1]) != proposed or not re.search(r"超[过出限长]|HTTP", reply[1]):
        return dict(old)
    original = reply[1].replace(dst, src)
    if original not in re.split(r"[；;。]", old["acceptance"]) or STATUS.findall(original) != prior:
        return dict(old)
    return dict(old, behavior=old["behavior"].replace(src, dst),
                acceptance=old["acceptance"].replace(original, reply[1]), question="")


def split_limits(question):
    first, _, others = question.partition(WAITING)
    queue = others.removesuffix("的上限。").split("、") if others else []
    if not first.endswith(ASK_LIMIT) or not all(re.fullmatch(FIELD, item) for item in queue):
        return question, []
    return first, queue


def join_limits(question, queue):
    return question + (WAITING + "、".join(queue) + "的上限。" if queue else "")


INITIAL_LIMIT = re.compile(
    rf"(?P<topic>{FIELD}?(?:长度限制|字数限制|字数上限|最大长度|字符上限))"
    r"(?:在|为|是|[，, ]+)?(?P<answer>.+)"
)
# Short answers are interpreted only in a known character-limit context.
# The model does not supply the field, number, unit or overflow suffix.
SHORT_LIMIT = re.compile(
    rf"(?:我想|我希望)?(?:就|那|还是|先|就先)?(?:给它|把它)?"
    rf"(?P<edit>改成|改为|换成|调整为|定在|定为|限制在|限制为|按|用|是)?"
    rf"(?:最多(?:允许|是)?|上限[为是]?|(?:长度|字数)限制[为是在]?)?"
    rf"(?:不要超过|不超过)?\s*(?P<value>{N})\s*(?P<unit>个?\s*(?:字[符福服]?|紫符)?)"
    rf"(?:以内)?(?:就行了?|就可以了?|就好|就够了?|走|好了)?[吧啊呀]?"
)
EDIT = r"改成|改为|换成|变成|调整为?|增加|新增|添加|设为"
DENIED_EDIT = re.compile(rf"(?:{NEGATOR})[^，,。；;]*(?:{EDIT})")
# Only detach a named, independent UI constraint from a numeric answer.
OTHER_PROPERTY = r"(?:字号|字体|颜色|布局|样式|接口|输入|按钮颜色|背景色)"
PROPERTY = rf"(?:输入框|{OTHER_PROPERTY}|标题|按钮|搜索框|列表|菜单|导航|图标)"
PROPERTIES = rf"{PROPERTY}(?:、{PROPERTY})*"
SEPARATE = re.compile(
    rf"(?:保留|保持|别动|别改|不改|不要动|不要改){PROPERTIES}|"
    rf"{PROPERTIES}(?:别动|不变|保持不变|不要动|别改)"
)
KEEP_END = re.compile(r"[\w 、]{1,64}(?:别动|不变|不要动|保持不变|别改)")
UNCLEAR = re.compile(r"还没|或者|不确定|左右|大概|也许|差不多|至少|下限|吗|[？?]|保留收入")
# Prevent a concatenation or an approximation (十一二、十二三) being
# interpreted as one value. Unsupported numbers require a clearer reply.
DIGIT = "[一二三四五六七八九两]"
TENS = rf"{DIGIT}十{DIGIT}?"
HUNDREDS = rf"{DIGIT}百(?:零{DIGIT}|{TENS})?"
EXACT_COUNT = re.compile(
    rf"[1-9][0-9]{{0,4}}|{DIGIT}|十{DIGIT}?|{TENS}|{HUNDREDS}|{DIGIT}千(?:零(?:{DIGIT}|{TENS})|{HUNDREDS})?"
)


def bound_subject(old, match):
    return re.split(r"[，。；,;]", old["behavior"][:match.start()])[-1]


def statement(text):
    # An explicit obligation is not a ban. Never apply this to controls.
    return re.sub(r"^(?:(?:不得不|不能不) *|不对(?:[，, ]+|$))", "", text.strip())


def keep_clause(text):
    line = statement(text)
    if line.startswith("不对") and (UPPER.fullmatch(line) or re.fullmatch(rf"不对(?:改成|换成|改为){COLOR}吧?", line)):
        return False
    return BOUNDARY.match(line) or KEEP_END.fullmatch(line) or DENIED_EDIT.search(line)


# A property without its owner (e.g. 颜色) is not a distinct object.
# This vocabulary limits automatic merging, not free-form conversation.
ELEMENT = r"(?:标题|按钮|输入框|搜索框|列表|菜单|导航|图标)"


def protected_subject(line):
    """Require a named object. '别改成绿色' by itself supplies none."""
    line = re.sub(r"^(?:我|请|先|就|再|暂时|现在|也|同时|另外|顺便|还是)*", "", line)
    # A pronoun, connector or colour value cannot establish that the
    # protected object differs from the one being changed. Unknowns ask.
    name = rf"({OTHER_PROPERTY}|{ELEMENT}|文字|前端|后端|间距|边框|文案)"
    forms = (
        rf"(?:{NEGATOR})(?:把|将){name}(?:{EDIT}|改|动).*",
        rf"(?:保留|保持|别动|别改|不要动|不要改|不改|不要调整|禁止调整){name}",
        rf"{name}(?:别动|不变|保持不变|不要动|别改)",
        rf"{name}(?:{NEGATOR})(?:再)?(?:{EDIT}).*",
    )
    for form in forms:
        match = re.fullmatch(form, line)
        if match:
            return match[1]
    return ""


def ground_mixed_edit(changes, denied, delta):
    """Match the entire proposal to a single affirmative clause."""
    if len(changes) != 1 or re.search("不|别|没|禁止|或", changes[0]):
        return False
    verb = r"改成|改为|换成|变成|调整为?|设为"
    positive = re.sub(r"^(?:把|将)?(?:那个|这个)?", "", changes[0])
    change = re.split(verb, positive, maxsplit=1)
    if len(change) == 2:
        subject, value = change
        if not re.fullmatch(ELEMENT, subject) or not re.fullmatch(FIELD, value):
            return False
    else:
        verb = r"加|增加|新增|添加"
        addition = re.fullmatch(rf"(?:再|另外|同时)?(?:{verb})({ELEMENT})", positive)
        if not addition:
            return False
        subject, value = "", addition[1]
    # A title and a button can share a colour. Same-subject conflicts,
    # missing objects and claims beyond the spoken change need a question.
    for clause in denied:
        protected = protected_subject(clause)
        if (not protected or protected in (subject or value) or (subject or value) in protected
                or (protected == "颜色" and re.search(COLOR, value))):
            return False
    behavior = re.fullmatch(rf"(?:把|将)?{subject}(?:{verb})?{value}[。]?", delta["behavior"])
    check = re.fullmatch(
        rf"(?:看到|看见|检查|确认)?(?:{subject})?(?:显示|为|变成|是|{verb})?{value}(?:的?{subject})?[。]?",
        delta["acceptance"],
    )
    if not (behavior and check):
        return False
    # Only the accepted change may supply a new goal. The original
    # constraint clauses are collected verbatim below.
    if delta["goal"]:
        delta["goal"] = changes[0]
    delta["non_goals"] = ""
    return True


def spoken_limit(raw, old):
    """Return a form accepted by upper_bound, or leave the utterance alone."""
    question, _ = split_limits(old["question"])
    pending = question.endswith(ASK_LIMIT)
    bounds = list(BOUND.finditer(old["behavior"]))
    if UNCLEAR.search(raw) or (not pending and (question or not bounds)):
        return raw
    target = question.removesuffix(ASK_LIMIT) if pending else ""
    if not pending and len(bounds) == 1:
        target = bound_subject(old, bounds[0])
    # Only strip independent restrictions. A withdrawal or a constraint
    # about this same bound must never disappear during normalization.
    parts = list(spoken_clauses(raw))
    while len(parts) > 1 and SEPARATE.fullmatch(parts[-1].strip()):
        if target and any(name in target or target in name for name in re.findall(PROPERTY, parts[-1])):
            return raw
        parts.pop()
    line = conversational("，".join(parts))
    head, sep, effect = line.partition("，")
    if sep and not re.match("超[过出限长]|多[了于]", effect):
        # A pause can separate a filler or correction from the number.
        if not re.fullmatch("不对|我?刚才?说错了|我?说错了|那|就|那个|我想的是", head):
            return raw
        head, sep, effect = effect.partition("，")
    head = re.sub(r"^(?:不对|我?刚才?说错了|我?说错了)", "", head)
    if target and head.startswith(target):
        head = head[len(target):].removeprefix("呢")
    match = SHORT_LIMIT.fullmatch(head)
    if not match or (sep and not re.match("超[过出限长]|多[了于]", effect)):
        return raw
    # A number by itself is an answer only while that question is open.
    if not pending and not (match["edit"] or "字" in match["unit"] or "上限" in head or "最多" in head):
        return raw
    return ("改成" if not pending else "") + match["value"] + "个字符" + sep + effect


def upper_bound(raw, old):
    # A new question names its field. A correction must identify one
    # existing bound. Repeated numbers on different fields are independent.
    question, queue = split_limits(old["question"])
    pending = question.endswith(ASK_LIMIT)
    if question and not pending and question != ASK_FIELD:
        return None
    bounds = list(BOUND.finditer(old["behavior"]))
    if not pending and not bounds:
        return None

    target = question.removesuffix(ASK_LIMIT) if pending else ""
    if UNCLEAR.search(raw) or re.search(r"别|不要|不想|不用|不需要|不是|取消|去掉", raw):
        return None
    # “长度限制为…” is a bare answer, not a field named “长度”.
    named = None if UPPER.fullmatch(raw) else FIELD_CHANGE.fullmatch(raw)
    if named and named["name"] not in ("不对", "先", "还是"):
        if COUNT.search(named["name"]):
            return None
        if target and target != named["name"]:
            return dict(old)
        target, raw = named["name"], named["edit"]
    elif question == ASK_FIELD:
        if re.fullmatch(FIELD, raw) and sum(bound_subject(old, m) == raw for m in bounds) == 1:
            return dict(old, question=raw + ASK_LIMIT)
        return dict(old)
    if not target and not pending and len(bounds) == 1:
        # Capture the explicit field, if any, even for a bare “改成十二个”.
        prefix = bound_subject(old, bounds[0])
        if re.fullmatch(FIELD, prefix):
            target = prefix
    if target:
        matches = [m for m in bounds if bound_subject(old, m) == target]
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
        if not EXACT_COUNT.fullmatch(value) or re.search(rf"{N}\s*个", limit["tail"] or ""):
            return None
        tail = limit["tail"] or (current[2] if current else "")
    elif re.match(r"(?:超[过出限长]|多[了于])(?:上限)?(?:时|后|就|则|要|的)", raw):
        if not current:
            return dict(old, question=question or ASK_FIELD)
        value = current[1]
        tail = "，" + raw
    else:
        return None

    rule = target + "最多" + value + "个字符" + (tail or "")
    next_question = join_limits(queue[0] + ASK_LIMIT, queue[1:]) if queue else ""
    spec = dict(old, question=next_question)
    if not current:
        spec["behavior"] = "；".join(filter(None, (old["behavior"], rule)))
        spec["acceptance"] = "；".join(filter(None, (old["acceptance"], "检查输入上限，" + rule)))
        return spec
    before = target + current[0]
    start = current.start() - len(target)
    spec["behavior"] = old["behavior"][:start] + rule + old["behavior"][current.end():]
    old_effect = (current[2] or "").lstrip("，,；。 ")
    new_effect = (tail or "").lstrip("，,；。 ")
    for key in ("goal", "acceptance"):
        field = old[key]
        if old_effect and old_effect != new_effect:
            # Acceptance may repeat just the overflow effect, without the
            # subject and numeric bound. Never append a competing outcome.
            hits = field.count(old_effect)
            if hits > 1 or (before not in field and (
                (hits == 1 and len(bounds) != 1) or
                (hits == 0 and (key == "acceptance" or re.search(r"超[过出限长]|返回|HTTP", field)))
            )):
                return dict(old, question=old["question"] or PENDING_EFFECT + rule + EFFECT_REPLY)
            if hits == 1 and before not in field:
                field = field.replace(old_effect, new_effect, 1)
                spec[key] = field
        if field.count(before) > 1:
            return dict(old, question="验收或目标中有重复的上限，具体要改哪一处？")
        if before in field:
            spec[key] = field.replace(before, rule, 1)
        elif current[1] != value:
            previous = [m for m in COUNT.finditer(field)
                        if re.fullmatch(rf"{current[1]}\s*个?字符?", m[0])]
            if not previous:
                continue
            if len(bounds) != 1 or len(previous) != 1:
                return dict(old, question="旧验收中的字数对应哪一项？请明确新的验收条件。")
            at = previous[0].start()
            spec[key] = field[:at] + value + field[at + len(current[1]):]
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
    context = "\n".join(
        label + "：" + previous[k]
        for k, label in zip(FIELDS[:4], LABELS[1:5], strict=True)
        if previous and previous[k] and previous[k] != DEFAULT
    )
    text = (
        ("已知需求\n" + context + "\n" if context else "")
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


def merge_constraints(*groups):
    """Deduplicate whole restrictions. A shared prefix does not imply equal scope."""
    clauses = (s.strip() for group in groups for s in group.split("；"))
    return "；".join(dict.fromkeys(filter(None, clauses)))


def append(before, extra):
    if not before or before in extra:
        return extra
    if not extra or extra in before:
        return before
    return before + "；" + extra


WHERE = re.compile("哪里|什么位置|哪边|哪儿")
POSITION = re.compile(r"[左右][上下]角|[左右前后上下][方侧边面]|顶部|底部|中间|中央|居中")
SUBJECT = re.compile(
    rf"^(?:请问[，, ]*)?(?:你希望|你想|您想)?(?:把|将)?({FIELD}?)"
    r"(?:要|应该|需要|希望|想|放在|显示在|放到|放置|摆在|位于|改成|改为|在哪里|是什么|叫什么)"
)


def place_phrase(line, direction):
    """Include a reference element, e.g. 列表 in 列表下方."""
    prefix = line[:line.index(direction)]
    marker = re.search(r"(?:在|于|到)([a-zA-Z0-9_\u4e00-\u9fff]{0,12})$", prefix)
    suffix = re.match(r"的[\w]{1,16}?(?:里|内|中)(?=[吧呀啊。，,；;]|就好|$)", line.split(direction, 1)[1])
    return (marker[1] if marker else "") + direction + (suffix[0] if suffix else "")


def grounded_place(raw, delta):
    directions = POSITION.findall(raw)
    if len(directions) != 1 or UNCLEAR.search(raw) or re.search(r"不|别|还是|或|没|禁止", raw):
        return False
    direction, = directions
    # Require identical, complete place phrases in the utterance and
    # both proposed fields. Allow a bare "列表下方" without a leading 在.
    spoken = re.sub(r"(?:就好|就行|就可以|即可)?[吧啊呀]?$", "", conversational(raw))
    place = place_phrase(spoken, direction)
    if not re.search(r"在|于|到", spoken.split(direction, 1)[0]):
        place = re.sub(r"^(?:就)?(?:放|摆)?", "", spoken)
    if not spoken.endswith(place):
        return False
    return all(
        POSITION.findall(delta[k]) == directions and place_phrase(delta[k], direction) == place
        for k in ("behavior", "acceptance")
    )


def revise_clauses(raw, old, delta):
    """Replace only clauses unambiguously named by the speaker.

    A model delta is not a complete Spec. In a multi-part card, prefer
    asking for the subject to silently dropping a different requirement.
    """
    subject = re.fullmatch(
        rf"(?:不对[，, ]*)?(?:把|将)?({FIELD}?)(?:改为|换成|改成|调整为|设为|改成了).+", raw
    )
    target = subject[1] if subject else ""
    fields = ("behavior", "acceptance")
    question = old["question"]
    named = SUBJECT.match(question)
    location = bool(WHERE.search(question))
    multiple = any(re.search(r"[；;。]", old[k].rstrip("。")) for k in fields)
    if not multiple and not (location and named):
        if question and target and named and target != named[1]:
            return dict(old)
        return None
    ask = dict(old, question=question or "具体要把哪一项改成什么？")
    if not all(delta[k] for k in fields):
        return ask
    if question and (not target or (location and named and named[1] == target)):
        # Only the named subject at the start of the question is eligible.
        # A shared verb such as 显示 can also occur in a different clause.
        if not named or not all(named[1] in delta[k] for k in fields):
            return dict(old)
        spec = dict(old, question="")
        for key in fields:
            parts = re.split(r"([；;。])", old[key])
            indices = [i for i, part in enumerate(parts) if named[1] in part]
            if len(indices) != 1:
                return dict(old)
            i = indices[0]
            extra = delta[key].rstrip("。")
            if not location:
                # A value answer replaces the identified property. Appending
                # it could leave two conflicting labels on an approvable card.
                pieces = re.split(r"([，,])", parts[i])
                hits = [j for j, value in enumerate(pieces) if named[1] in value]
                if len(hits) != 1 or not extra:
                    return dict(old)
                pieces[hits[0]] = extra
                parts[i] = "".join(pieces)
                spec[key] = "".join(parts)
                continue
            if not re.search("角|边|侧|方|面|顶部|底部|中间|中央|居中|内|外|旁|左|右|上|下", raw):
                return dict(old)
            positions = POSITION.findall(parts[i])
            if positions:
                proposed = POSITION.findall(extra)
                if len(positions) != 1 or len(proposed) != 1 or proposed[0] not in raw:
                    return dict(old)
                new_place = place_phrase(extra, proposed[0])
                if new_place not in raw:
                    return dict(old)
                parts[i] = parts[i].replace(place_phrase(parts[i], positions[0]), new_place, 1)
            elif re.search("位于|放在|置于|坐标|位置|在", parts[i]):
                return dict(old)
            elif parts[i] in extra:
                parts[i] = extra
            elif extra not in parts[i]:
                parts[i] += "，" + extra
            spec[key] = "".join(parts)
        return spec
    if not target:
        return ask
    answered = named and named[1] == target
    spec = dict(old, question="" if answered else question)
    for key in fields:
        parts = re.split(r"([；;。])", old[key])
        indices = [i for i, part in enumerate(parts) if target in part]
        if len(indices) != 1 or target not in delta[key]:
            return ask
        parts[indices[0]] = delta[key].rstrip("。")
        spec[key] = "".join(parts)
    if target in old["goal"] and target in delta["goal"]:
        # Keep independent objectives that share the goal field.
        parts = re.split(r"([；;。])", old["goal"])
        indices = [i for i, part in enumerate(parts) if target in part]
        if len(indices) == 1 and len(parts) > 1:
            parts[indices[0]] = delta["goal"].rstrip("。")
            spec["goal"] = "".join(parts)
    return spec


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
    (utterance,) = turns
    raw = utterance.strip().rstrip("。")
    if review_only(raw):
        return None, old["question"] or "方案不变，请查看屏幕上的下一步提示。"
    revoke = REVOKE.match(raw)
    if revoke:
        # A constraint may be removed only by naming one whole clause.
        # Never delegate permission changes to the model.
        if old["non_goals"] in ("", DEFAULT):
            return None, "当前没有单独的保留项可取消，方案不变。"
        parts = old["non_goals"].split("；")
        name = revoke[1]
        if not name or name == DEFAULT or parts.count(name) != 1:
            ask = old["question"] or ASK_CONSTRAINT
            return dict(old, question=ask, scope=scope), ASK_CONSTRAINT
        parts.remove(name)
        previous_ask = "" if old["question"] == ASK_CONSTRAINT else old["question"]
        old = dict(old, non_goals="；".join(parts) or DEFAULT, question=previous_ask)
        raw = raw[revoke.end():].strip()
        delta["non_goals"] = ""
        if name in delta["goal"]:
            delta["goal"] = ""
        if not raw:
            if not previous_ask and not all(old[k] for k in FIELDS[:4]):
                previous_ask = "具体要改成什么样？"
            kept = dict(old, question=previous_ask, scope=scope)
            _card(kept, scope)
            return kept, previous_ask or "已更新草稿中的保留项，请核对。"
    elif old["question"] == ASK_CONSTRAINT:
        if WITHDRAW.fullmatch(raw) or re.fullmatch(r"不取消了?|不撤销了?|保留原限制|保留原样", raw):
            ask = "" if all(old[k] for k in FIELDS[:4]) else "具体要改成什么样？"
            return dict(old, question=ask, scope=scope), ask or "保留原有限制，方案不变。"
        return dict(old), ASK_CONSTRAINT
    if old["question"].startswith(PENDING_EFFECT) and old["question"].endswith(EFFECT_REPLY):
        confirmed = confirm_effect(raw, old)
        _card(confirmed, scope)
        if raw == "取消本次订正":
            return confirmed, "已取消本次订正，保留原超限处理。"
        return confirmed, confirmed["question"] or "已同步订正超限处理和验收，请核对。"
    if withdrawn(raw):
        return None, "我会等你继续，当前方案不变。"
    source = raw
    if not previous and (initial := INITIAL_LIMIT.fullmatch(conversational(raw))) and re.search(N, initial["answer"]):
        # Bind a complete first request exactly as if answering a follow-up.
        # Exclude the value from the goal so it can be corrected later.
        topic, source = initial.groups()
        ask = limit_question(topic, old)
        old = dict(old, goal=topic, non_goals=DEFAULT, question=ask, scope=scope)
        _card(old, scope)
        if re.search(r"别|不|下限|取消|去掉|还是|或者|[和与及]", topic) or ask == ASK_LIMIT:
            return None, "请明确要限制哪个字段，是否设置上限。"
    question, queue = split_limits(old["question"])
    interpreted = spoken_limit(source, old)
    if source != raw and not UPPER.fullmatch(interpreted):
        return old, question
    missing_limit = (
        LIMIT.search(interpreted) and not COUNT.search(interpreted) and not UPPER.fullmatch(interpreted)
        and not re.search(r"下限|至少|最小|不要|去掉|取消", raw)
    )
    if missing_limit and question:
        # Never persist a generated number for a second, unanswered request.
        new_question = limit_question(raw, old)
        if not question.endswith(ASK_LIMIT) or not new_question.endswith(ASK_LIMIT):
            return None, "新限制尚未记入，请先回答：" + question
        name = new_question.removesuffix(ASK_LIMIT)
        if not name:
            return None, "请先明确字段。当前问题是：" + question
        if name not in queue and new_question != question:
            queue.append(name)
        waiting = dict(old, question=join_limits(question, queue), scope=scope)
        _card(waiting, scope)
        return waiting, waiting["question"]
    bound = upper_bound(interpreted, old)
    if (bound == old and not old["question"] and UPPER.fullmatch(interpreted)
            and not any(keep_clause(c) and c.strip() not in old["non_goals"].split("；") for c in spoken_clauses(raw))):
        return None, "这个上限已经记下，请查看屏幕上的下一步提示。"
    color = re.sub("^那(?=还是)", "", conversational(raw))
    corrected = bound or color_patch(color, old)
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
    if re.fullmatch(r"(我再想想|等等|我还没想好|等一下)[吧啊]?", raw):
        return None, "我会等你继续，当前方案不变。"
    if not corrected and not missing_limit and not revoke:
        clauses = [line for c in spoken_clauses(raw) if (line := statement(c))]
        denied = [c for c in clauses if keep_clause(c)]
        changes = [c for c in clauses if not keep_clause(c)]
        if denied and not changes and (kind == "限制" or BOUNDARY.match(denied[0])):
            # A pure restriction uses only the speaker's words. Ignore
            # every suggested field, including an expanded negative goal.
            delta = dict.fromkeys(FIELDS, "")
            kind = "限制"
        elif (denied or kind == "限制") and not ground_mixed_edit(changes, denied, delta):
            if question:
                return dict(old), old["question"]
            ask = "请分别说明要修改的对象和需要保留的内容。"
            return dict(old, question=ask, scope=scope), ask
        elif kind == "限制":
            # A mixed instruction mislabelled by the model has now passed
            # the same full-field check as an explicit affirmative edit.
            kind = "修改"
        # A guessed delta must not leak into an unfinished numeric card,
        # even if the model calls it an addition or a correction.
        if question.endswith(ASK_LIMIT) and (not keep_clause(raw) or re.search(N, raw)):
            return dict(old), old["question"]
        bounds = list(BOUND.finditer(old["behavior"]))
        if not question and bounds and not re.search(r"(?:加|增加|添加|新增)一个", raw) and re.search(
            rf"{N}\s*(?:个|字|岁)|说错了|(?:改为|改成|换成|上限)\s*{N}|保留收入", raw
        ):
            target = bound_subject(old, bounds[0])
            ask = target + ASK_LIMIT if len(bounds) == 1 else ASK_FIELD
            return dict(old, question=ask), ask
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
    if kind == "限制" and not (revoke and delta["behavior"]):
        spec = dict(old)
        prior = "" if old["non_goals"] == DEFAULT else old["non_goals"]
        spec["non_goals"] = merge_constraints(prior, *spoken_clauses(raw))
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
    elif missing_limit:
        spec = dict(old, goal=old["goal"] or raw)
        ask = limit_question(raw, old)
    elif question.endswith(ASK_LIMIT) and not re.search(r"取消|去掉", raw):
        spec = dict(old)
        ask = old["question"]
    elif (
        old["question"]
        and "标题" in old["goal"]
        and not old["behavior"]
        and not (delta["behavior"] and delta["acceptance"])
        and re.fullmatch(r"[a-zA-Z0-9\u4e00-\u9fff]{2,16}", raw)
        and not re.search(
            r"怎么|可以|不要|不改|不对|什么|换|吗|呢|保留|取消|算了|等等|再想|不确定|以后",
            raw,
        )
    ):
        title = re.sub("^(?:把?标题)?(?:就叫|叫做|改成|改为|叫|设为|写成|是)", "", raw)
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
    if (previous and not corrected and WHERE.search(question) and POSITION.search(raw)
            and not re.match("再|另外|同时|还有|顺便", raw)):
        if not grounded_place(raw, delta):
            return dict(old), old["question"]
        focused = revise_clauses(raw, old, delta)
        if focused:
            spec, ask = focused, focused["question"]
    if (previous and not corrected and not addition and not ask
            and kind in ("订正", "修改") and old["behavior"] and delta["behavior"]):
        revision = revise_clauses(raw, old, delta)
        if revision:
            spec, ask = revision, revision["question"]
    # A mixed utterance may change a behavior and add a separate constraint.
    # Model fields are deltas, never authority to erase prior restrictions.
    prior = old["non_goals"] if old["non_goals"] != DEFAULT else ""
    constraints = spec["non_goals"] if spec["non_goals"] != DEFAULT else ""
    if not corrected and delta["non_goals"] and re.search("保持|保留|不改|不要|禁止|不动|别动|不变", raw):
        constraints = merge_constraints(constraints, delta["non_goals"])
    # Even if the model extracts just the new behavior, retain separately
    # spoken restrictions in the same turn.
    spoken = (c for c in spoken_clauses(raw) if keep_clause(c))
    spec["non_goals"] = merge_constraints(prior, constraints, *spoken) or DEFAULT
    if not ask and not all(spec[k] for k in FIELDS[:4]):
        ask = "想改成什么样，怎样判断改好了？"
    if previous and not ask and all(old[k] == spec[k] for k in FIELDS[:4]):
        ask = "方案没有变化，请再说一次需要改动的地方。"
    spec.update(question=ask, scope=scope)
    _card(spec, scope)
    return spec, ask or "草稿已更新。" + spec["behavior"][:80] + "。请查看屏幕上的方案和下一步提示。"


def clarify(stream, turns, previous, scope, turn):
    validate_notes(turns)
    if previous:
        _card(previous, scope)
    # One batch is one atomic project revision. Parse each utterance against
    # the preceding card and publish only after the last one has succeeded.
    updated = None
    last_limit = ""
    usage = {"input_tokens": 0, "output_tokens": 0}
    for text in turns:
        if turn.cancelled.is_set():
            raise Cancelled()
        context = updated or previous
        # An immediate correction in this batch refers to the short answer
        # just given. Never carry this inference into a later request.
        question = context["question"] if context else ""
        raw = text.strip().rstrip("。")
        if last_limit and UPPER.fullmatch(spoken_limit(raw, dict(context, question=last_limit))):
            # The next question has not been shown yet. Replay the field
            # and its pending queue, not the answer, for this correction.
            question = last_limit
            context = dict(context, question=question)
        data = dialogue_payload([text], context)
        turn.usage = None
        content = "".join(stream(turn, data))
        spec, answer = resolve(content, [raw], context, scope)
        last_limit = ""
        if updated and withdrawn(raw):
            # Withdrawal takes precedence over every outstanding question.
            updated = None
            answer = "本批修改已撤回，当前方案不变。"
        elif spec is not None:
            first, _ = split_limits(question)
            if first.endswith(ASK_LIMIT) and UPPER.fullmatch(spoken_limit(raw, context)) and spec["question"] != question:
                last_limit = question
            elif (change := FIELD_CHANGE.fullmatch(raw)) and UPPER.fullmatch(change["edit"]) and not spec["question"]:
                last_limit = change["name"] + ASK_LIMIT
            updated = spec
        elif updated:
            answer = updated["question"] or "本批草稿已更新。" + updated["behavior"][:80] + "。请查看屏幕上的方案和下一步提示。"
        if usage is not None and turn.usage is not None:
            for key in usage:
                usage[key] += turn.usage[key]
        else:
            usage = None
    return updated, answer, usage
