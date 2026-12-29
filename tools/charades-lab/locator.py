"""Resolve a spoken target against the configured Vite baseline, entirely locally."""
import posixpath
import re
from dataclasses import dataclass
from io import BytesIO

from local_spec import validate_notes
from project_git import git, require, source_text, validate_selection
from provider import Cancelled


@dataclass(frozen=True)
class Location:
    # Only unresolved choices need the original request across turns.
    notes: tuple = ()
    candidates: tuple = ()
    reasons: tuple = ()

    def public(self):
        def rows(entries):
            return [{"file": name, "reason": reason} for name, reason in entries]
        return {"candidates": rows(self.candidates), "reasons": rows(self.reasons)}


CHOICE = re.compile(r"(?:请)?(?:选|选择|就选)?第?([一二三123])个?(?:文件)?")
REPLY = "请看候选列表，说出序号，比如“选第一个”。也可以说“取消选择”。"
STYLE = re.compile("样式|颜色|[红绿蓝黄紫白黑灰橙粉]色|背景|字号|字体|间距|边距|圆角|排版|布局|宽度|高度|css")
PRESERVE = re.compile("保留|保持|不变|原样|不要|不改|不动|别改|别动")
IMPORT = re.compile(
    r"""(?:^|;)[ \t]*(?:import|export)\s+(?!type\b)(?:[^;"'\n]{1,200}\bfrom\s*)?["'](\.{1,2}/[\w./-]+)["']""",
    re.MULTILINE,
)
EXTENSIONS = (".js", ".jsx", ".ts", ".tsx")
CLASS = re.compile(r"""\bclassName\s*=\s*["']([\w -]+)["']""")
SELECTOR = re.compile(r"\.([a-zA-Z_][\w-]*)")
COMPONENT = re.compile(r"\bexport\s+(?:default\s+)?(?:function|class|const)\s+([A-Z]\w+)")
PAIRS = re.compile(r"(?=([\u4e00-\u9fff]{2}))")
# Use only UI text, common accessibility attributes and names for matching.
# Nothing extracted from the repository goes into the prompt or a reason.
LABELS = re.compile(r"""(?:>|\b(?:placeholder|aria-label|title|alt)\s*=\s*['"])([^<>{}"']{2,80})(?=[<"'])""")
ELEMENTS = (
    ("按钮", "<button"), ("输入框", "<input"), ("表单", "<form"),
    ("标题", "<h1"), ("导航", "<nav"), ("列表", "<ul"),
)


def sources(project, api, cancel):
    project.check()
    names = [path for path in project.files if path != api and not path.endswith(".d.ts")]
    # configure() limits these blobs to 500 files, 64 KiB each and 8 MiB total.
    # Use committed blobs, not working-tree contents or imports on disk.
    request = "".join(f"{project.base}:{name}\n" for name in names).encode()
    stream = BytesIO(git(project.root, "cat-file", "--batch", data=request))
    for name in names:
        if cancel.is_set():
            raise Cancelled()
        _, kind, size = stream.readline().split()
        require(kind == b"blob" and size.isdigit())
        text = source_text(stream.read(int(size)))
        require(stream.read(1) == b"\n")
        yield name, text


def imports(name, source, allowed):
    """Resolve static relative references in memory. Never open an imported path."""
    result = set()
    for rel in IMPORT.findall(source):
        path = posixpath.normpath(posixpath.join(posixpath.dirname(name), rel))
        if path in allowed:
            result.add(path)
        else:
            options = {path + suffix + ext for suffix in ("", "/index") for ext in EXTENSIONS}
            matches = options & allowed
            if len(matches) == 1:
                result.update(matches)
    return result


def reachable(vite, graph):
    prefix = posixpath.normpath(posixpath.join(vite, "src/main"))
    queue = {prefix + ext for ext in EXTENSIONS}.intersection(graph)
    visited = set()
    if len(queue) == 1:
        while queue:
            name = queue.pop()
            visited.add(name)
            queue.update(graph[name] - visited)
    return visited


def stylesheet(name, sources, graph, active):
    direct = {path for path in graph[name] if path.endswith(".css")}
    if len(direct) == 1:
        return direct.pop(), "组件直接导入的样式表"
    if direct or name not in active:
        return None
    classes = {value for group in CLASS.findall(sources[name]) for value in group.split()}
    linked = [
        path for path in active if path.endswith(".css")
        and classes.intersection(SELECTOR.findall(sources[path]))
    ]
    if len(linked) == 1:
        return linked[0], "入口依赖中的样式表与组件类名匹配"
    return None


def match(path, text, query, words, pairs):
    filename = posixpath.basename(path).lower()
    if filename in words:
        return 4, "口述点名了文件"
    if path.endswith(".css"):
        return None
    stem = filename.rsplit(".", 1)[0]
    names = {name.lower() for name in COMPONENT.findall(text)} | {stem}
    overlap = names & words
    partial = False
    for label in LABELS.findall(text):
        label = label.strip().lower()
        if len(label) >= 2 and (label in words if label.isascii() and label.isalnum() else label in query):
            return 3, "页面文案或输入提示与需求匹配"
        partial |= bool(pairs.intersection(PAIRS.findall(label)))
    # Generic architectural terms such as API may just qualify a UI request.
    if overlap - {"api", "app", "main", "index", "client", "server"}:
        return 2, "口述点名了文件或组件"
    if partial or overlap:
        return 1, "文案或名称部分匹配，请核对"
    if any(word in query and tag in text for word, tag in ELEMENTS):
        return 1, "包含提到的页面元素，请核对"
    return None


def route_hints(project, target, words):
    """Use names and paths already in the local map, never user-supplied filenames."""
    routes = getattr(project, "discovery", {}).get("routes", ())
    paths = set(re.findall(r"/[a-z0-9_:/-]+", target))
    named = re.search(r"接口|路由|请求|页面|\bapi\b", target)
    methods = words & {"get", "post", "patch", "delete"}
    hints = {}
    for route in routes:
        if methods and route["method"].lower() not in methods:
            continue
        path = route["path"].lower()
        parts = set(path.split("/")[2:]) - {"api"}
        hit = path in paths or ((named or methods) and parts & words)
        for caller in route["callers"]:
            if hit:
                hints[caller["file"]] = "调用 " + route["method"] + " " + route["path"]
            elif caller["page"].lower() in paths:
                hints[caller["file"]] = "页面路由 " + caller["page"] + " 的调用方"
    return hints


def locate(project, api, pending, notes, cancel):
    """Return (new location, clarification input, question). No authority to write."""
    first = re.sub(r"[\s。！,.，!]", "", notes[0])
    choice = CHOICE.fullmatch(first)
    picked = None
    if first == "取消选择":
        return Location(), [], "已取消文件选择，请重新描述需求。"
    if pending.candidates:
        index = "一二三123".index(choice[1]) % 3 if choice else -1
        if not 0 <= index < len(pending.candidates):
            return pending, [], "这句没有加入需求。" + REPLY
        picked = pending.candidates[index]
        notes = [*pending.notes, *notes[1:]]
        validate_notes(notes)
    elif choice:
        return Location(), [], "还没有候选文件，请先描述要修改的页面或功能。"

    query = " ".join(notes).lower()
    # A proposed new label is not evidence of the existing target.
    target = re.split("改成|换成|改为|替换为|设为|调整为", query, maxsplit=1)[0]
    words = set(re.findall(r"[a-z0-9_-][a-z0-9_.-]+", target))
    hints = route_hints(project, target, words)
    pairs = set(PAIRS.findall(target))
    files = dict(sources(project, api, cancel))
    hits, graph, allowed = [], {}, set(files)
    for name, text in files.items():
        if cancel.is_set():
            raise Cancelled()
        graph[name] = imports(name, text, allowed) if not name.endswith(".css") else set()
        if picked and name != picked[0]:
            continue
        result = match(name, text, target, words, pairs)
        if name in hints and (not result or result[0] <= 3):
            result = 3, hints[name]
        if result:
            hits.append((result[0], name, result[1]))
    if not hits:
        return Location(), [], "没找到相关文件，请带上当前页面的文字或组件名，重新说一遍需求。"
    score = max(item[0] for item in hits)
    active = reachable(project.vite, graph)
    # Aliases and lazy imports may be missing. Reachability only orders ties.
    top = [(name, why) for rank, name, why in hits if rank == score]
    top.sort(key=lambda hit: (hit[0] not in active, hit[0]))
    if not picked and (len(top) > 1 or score == 1):
        return Location(tuple(notes), tuple(top[:3])), [], REPLY
    name, reason = picked or top[0]
    reasons = [(name, reason)]
    style = any(STYLE.search(s) and not PRESERVE.search(s) for s in re.split("[,，。；;]", query))
    if style and not name.endswith(".css"):
        sheet = stylesheet(name, files, graph, active)
        if sheet:
            reasons.append(sheet)
    if api:
        reason = "项目启动时指定的联调 API 入口"
        if discovery := getattr(project, "discovery", None):
            reason = "从项目启动声明识别的后端入口"
            related = [r for r in discovery["routes"] if any(c["file"] == name for c in r["callers"])]
            if related:
                reason += f"，与此文件关联 {len(related)} 条路由"
        reasons.append((api, reason))
    validate_selection([path for path, _ in reasons], project.files)
    return Location(reasons=tuple(reasons)), notes, ""
