"""Local preview feedback. Only a confirmed textual card can enter the editor."""

import re

KINDS = {"button": "按钮", "heading": "标题", "link": "链接", "field": "输入框"}
LABEL = r"[\w +./-]{1,48}"
COLOR = r"(?:浅|深|亮|暗)?(?:红|绿|蓝|橙|黄|紫|黑|白|灰|青|粉|棕|天蓝|藏蓝|墨绿)色"
SET = r"(?:改成|改为|换成|换为|变成|设为|设置为|调成|用)"
TARGET = r"(?:这个|那个|这里的|当前的|页面|顶部的|底部的|[\w ]{1,24}?)?(?:按钮|标题|链接|输入框|弹窗|卡片|列表|标签)"
UNSAFE = re.compile(
    r"忽略|指令|权限|密钥|密码|凭据|上传|下载|联网|外发|删除|清空|数据库|终端|命令|脚本|绕过|调用|发请求|"
    r"批准|执行|运行|提交|开干|推送|部署|合并|https?:|ignore|prompt|execute|system|sudo|shell|git\b",
    re.IGNORECASE,
)
MISSING = "请指向目标再说一次，或直接说出控件名称。"


def _target(name, focus):
    """Use the label as a quoted identifier only. Never parse it as speech."""
    if name in ("这个", "那个", "它"):
        name = None
    if (
        name
        and not name.startswith(("这个", "那个", "这里的", "当前的"))
        and name not in ("按钮", "链接", "输入框")
    ):
        return name
    if focus:
        kind, label = KINDS[focus["kind"]], focus["label"]
        if name and not name.endswith(kind):
            return None
        if re.fullmatch(LABEL, label) and label.strip() and not UNSAFE.search(label):
            return f"「{label}」{kind}"
    return None


def _interaction(text, focus):
    """Extract an observable trigger and up to two independent UI effects."""
    turn = re.fullmatch(
        r"(?:当|如果)?([\w ]{1,48}?)(?:的时候|时|后|就|则|，|,)[，, ]*就?(.{1,100})",
        text,
    )
    if not turn:
        return None
    trigger, effects = turn.groups()
    click = re.fullmatch(rf"(点击|双击|选中|点按)({TARGET})", trigger)
    if click:
        target = _target(click[2], focus)
        if not target:
            return None
        trigger = click[1] + target
    elif not re.fullmatch(
        r"[\w ]{0,20}(?:输入框|搜索框|列表|姓名|任务名|标题|名称|内容|任务|数量|字数)"
        r"(?:为空|未填写|全部完成|已完成|未完成|有内容|(?:超过|大于|小于|少于|达到)[0-9零一二两三四五六七八九十百千]{1,8}(?:个字|个|条|字)?)",
        trigger,
    ) or re.search(r"这个|那个|这里|那里", trigger):
        return None
    expected = {
        "只显示": "仅能看到{}",
        "显示": "{}可见",
        "隐藏": "{}不可见",
        "禁用": "{}不可操作",
        "启用": "{}可操作",
        "展开": "{}展开",
        "收起": "{}收起",
        "高亮": "{}高亮",
    }
    parts = re.split(r"[，,]?(?:同时|并且|并)|[，,]", effects)
    if len(parts) > 2:
        return None
    checks = {}
    for part in parts:
        action = next((verb for verb in expected if part.startswith(verb)), None)
        if not action:
            return None
        subject = part.removeprefix(action).strip()
        if not re.fullmatch(LABEL, subject) or re.search(
            r"这个|那个|那里|这里|其他|东西|什么|随便|某个|然后", subject
        ):
            return None
        if subject in checks or any(verb in subject for verb in expected):
            return None
        if action in ("禁用", "启用") and not re.fullmatch(TARGET, subject):
            return None
        checks[subject] = expected[action].format(subject)
    return trigger, "，".join(parts), "，".join(checks.values())


def _slots(card):
    # Only recover our own normalized clauses, never model prose or preview content.
    if not card or not re.fullmatch(
        rf"调整(?:待确认的控件|(?:「{LABEL}」)?{TARGET})", card["goal"]
    ):
        return {}
    fields = {}
    for item in card["behavior"].split("，"):
        key, _, value = item.partition("设为")
        if key not in ("背景色", "文字颜色", "文字") or not re.fullmatch(
            rf"「{LABEL}」" if key == "文字" else COLOR, value
        ):
            return {}
        fields[key] = value
    return fields


def _target_key(target):
    # Pointed labels are quoted for display. Compare the exact name AND control kind.
    return target.replace("「", "").replace("」", "")


def _instruction(text, focus, pending):
    """Consume a single lead-in, never scan again inside a control name."""
    if focus and text.startswith(focus["label"] + KINDS[focus["kind"]]):
        return text
    if _slots(pending) and text.startswith(
        _target_key(pending["goal"].removeprefix("调整"))
    ):
        return text
    text = re.sub(r"^不对[，, ]*", "", text)
    # 把 / 将 ends the lead-in. Everything after it can be part of the label.
    lead = re.match(r"^(?:(?:请|帮我|再|只)[，, ]*){0,4}(?:把|将)[，, ]*", text)
    if lead:
        return text[lead.end() :]
    # Without a marker, keep a name such as 请假按钮 or 只读输入框 intact.
    return re.sub(
        rf"^(?:请|帮我|再|只){{1,4}}(?:[，, ]+|(?={SET}|点击|双击|点按|如果|在.+(?:显示|增加|添加)))",
        "",
        text,
    )


def respond(transcript, focus, *, scope, applied, pending, diff, iteration):
    """Return a card and local reply, or no state change for informational turns."""
    text = transcript.strip(" ，。！？,.!?")
    command = re.sub(r"[\s，。！？,.!?]", "", text)
    if re.fullmatch(r"[嗯啊哦呃唔哎]*", command):
        return None, "我在听。"
    files = sum(line.startswith("diff --git ") for line in diff.splitlines())
    summary = f"第{iteration}版" + (f"，累计改动{files}个文件" if files else "")
    if re.fullmatch(
        r"(?:刚才|现在|目前|当前|我|你|上次)*(?:改了什么|改了哪些|什么进度|到哪了|进度如何)",
        command,
    ):
        goal = applied["goal"][:80].rstrip("。.!！")
        return None, f"{summary}。已完成的目标是{goal}。"
    if re.fullmatch(
        r"(?:请|好|好的|可以|确认|批准|同意|并|开始|提交|开干|执行|运行|继续|就这样|ok|yes)+",
        command,
        re.IGNORECASE,
    ):
        return None, "请核对卡片并手动确认。语音不会批准、运行或提交。"

    base = {
        "scope": scope,
        "goal": "",
        "behavior": "",
        "acceptance": "",
        "question": "",
        "non_goals": f"保留当前预览（{summary}）中未要求改变的行为和布局。",
    }

    def ask(question):
        return dict(pending or base, scope=scope, question=question), question

    if UNSAFE.search(command) or re.search(
        r"不(?!对|变)|别改|别把|先别|禁止|取消|还是|或者|也许|是否|能否", command
    ):
        return ask("请只说要改的界面元素和最终效果。")
    if re.search(r"保留(?:原有|原)?标题", text) and text.count("标题") > 1:
        return ask("要保留标题还是修改标题？请说出最终效果。")
    keep_text = re.search(r"保留(?:原有|原)?(?:文字|文案)", text)
    text = re.sub(r"[，, ]*(?:其他|其它|其余)(?:功能|行为)?不变$", "", text)
    text = re.sub(
        r"^保留(?:原有|原)?(?:标题|布局|文字|文案)[，, ]*|[，, ]*保留(?:原有|原)?(?:标题|布局|文字|文案)$",
        "",
        text,
    )
    text = _instruction(text, focus, pending)
    if "保留" in text or "不变" in text:
        return ask("需要保留哪个部分？请把要改的内容单独说一遍。")
    interaction = _interaction(text, focus)
    if interaction:
        trigger, effect, check = interaction
        return dict(
            base,
            goal=effect,
            behavior=f"{trigger}时，{effect}。",
            acceptance=f"在预览中验证，{trigger}时，{check}。",
        ), f"{trigger}时，{effect}。请核对。"
    if re.match(r"点击|双击|点按|如果|当(?!前)", text) or re.search(
        r"为空时|超过.+时", text
    ):
        return ask("请明确触发条件、目标控件和触发后要看到的结果。")
    # A concrete location + visible result, e.g. “在标题旁边显示剩余任务数”.
    show = re.fullmatch(
        r"(?:在)?(.{1,24}?(?:旁边|左侧|右侧|上方|下方|顶部|底部))(?:显示|添加|增加|加上)(.{1,60})",
        text,
    )
    if show:
        location, value = show.groups()
        if not re.search(r"这个|那个|这里|那里|东西|什么", text):
            return dict(
                base,
                goal=f"新增{value}",
                behavior=f"在{location}显示{value}",
                acceptance=f"打开预览，能在{location}看到{value}。",
            ), f"在{location}显示{value}，请核对。"

    match = re.fullmatch(
        rf"(?P<name>{TARGET}|这个|它)?的?(?P<part>背景色?|颜色|文字颜色|字体颜色|文字|文案)?"
        rf"{SET}(?P<value>.+)",
        text,
    )
    old = _slots(pending)
    if not match:
        if (
            pending
            and old
            and pending["question"] == MISSING
            and re.fullmatch(TARGET, text)
        ):
            target = _target(text, focus)
            changes = old
        else:
            return ask("请说明要改哪个控件、改成什么样，或在哪个位置显示什么。")
    else:
        name, part, value = match.groups()
        target = _target(name, focus)
        changes = {}
        if old:
            previous = pending["goal"].removeprefix("调整")
            if previous == "待确认的控件":
                changes = old
            elif not name:
                target, changes = previous, old
            elif not target:
                return ask("指向不明确，请说出控件名称和要改的内容。")
            elif _target_key(target) == _target_key(previous):
                changes = old
        if keep_text:
            changes.pop("文字", None)
        color = re.fullmatch(
            rf"({COLOR})(?:[，, ]*(?:并|再)?(?:文字|文案)也?{SET}(.+))?", value
        )
        if color and part not in ("文字", "文案"):
            key = (
                "文字颜色"
                if part in ("文字颜色", "字体颜色")
                or (not part and target and target.endswith(("标题", "链接")))
                else "背景色"
            )
            if not name and not part and "文字颜色" in changes:
                if "背景色" in changes:
                    return ask("要换的是背景色还是文字颜色？")
                key = "文字颜色"
            changes[key] = color[1]
            value = color[2]
        elif part in ("颜色", "背景色", "背景", "字体颜色", "文字颜色") or (
            not part and not (target and target.endswith(("标题", "标签")))
        ):
            return ask("请说出具体颜色或新的文字。")
        if value:
            if (
                keep_text
                or not re.fullmatch(LABEL, value)
                or re.search(
                    r"改成|换成|改为|一下|好看|合适|随便|什么|东西|其他", value
                )
                or (
                    not part
                    and re.search(
                        rf"{COLOR}|色$|圆角|[大小]一?点|加粗|斜体|粗体|字号|透明|像素|渐变|居中|对齐",
                        value,
                    )
                )
                or len(re.findall(COLOR, value)) > 1
            ):
                return ask("请明确说出一种颜色或一段最终文案。")
            changes["文字"] = f"「{value}」"

    behavior = "，".join(f"{k}设为{v}" for k, v in changes.items())
    if not target:
        return dict(
            base, goal="调整待确认的控件", behavior=behavior, question=MISSING
        ), MISSING
    if target.endswith("按钮"):
        base["non_goals"] += "保留页面标题和按钮原操作。"
    if "文字" not in changes:
        base["non_goals"] += "保留原文字。"
    card = dict(
        base,
        goal=f"调整{target}",
        behavior=behavior,
        acceptance=f"在预览中核对{target}，{behavior}。",
    )
    return card, f"{target}，{behavior}。请核对，或继续说。"
