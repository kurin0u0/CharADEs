"""Rebuild a static srcdoc from selected text only. Always embed with sandbox=""."""

import posixpath
import re
from html import escape
from html.parser import HTMLParser

from provider import LabError

# fmt: off
STRUCTURE = {
    "main", "header", "footer", "nav", "section", "article", "aside", "address",
    "h1", "h2", "h3", "h4", "h5", "h6", "hgroup", "div", "p", "span", "details", "summary",
    "ul", "ol", "li", "dl", "dt", "dd", "figure", "figcaption", "blockquote", "pre", "code",
    "b", "strong", "i", "em", "u", "s", "small", "sub", "sup", "mark", "abbr", "kbd", "samp",
    "time", "cite", "q", "bdi", "bdo", "del", "ins", "var", "ruby", "rt", "rp", "button", "label",
    "output", "table", "caption", "colgroup", "thead", "tbody", "tfoot", "tr", "th", "td",
}
VOID = {"br", "wbr", "hr", "col"}
SKIP = {
    "script", "title", "iframe", "object", "audio", "video", "svg",
    "math", "template", "noscript", "textarea", "select", "canvas",
}
# fmt: on


def _attrs(tag, attrs):
    result = []
    for name, value in attrs:
        if name in {"class", "id", "lang", "dir"}:
            result.append(f' {name}="{escape(value or "")}"')
        elif name == "hidden" or (tag == "details" and name == "open"):
            result.append(" " + name)
    return "".join(result)


class _Page(HTMLParser):
    # These subtrees are discarded. Treat tag-like text inside them as data even
    # on Python versions that do not yet special-case title and textarea.
    CDATA_CONTENT_ELEMENTS = (
        *HTMLParser.CDATA_CONTENT_ELEMENTS,
        "title",
        "textarea",
        "iframe",
        "noscript",
    )

    def __init__(self, entry, sheets):
        super().__init__()
        self.directory = posixpath.dirname(entry)
        self.pending = sheets
        self.styles = []
        self.body = []
        self.root = {"html": "", "body": ""}
        self.skip = []

    def _link(self, attrs):
        href = (attrs.get("href") or "").split("#")[0].split("?")[0]
        if not href or ":" in href or href.startswith("//"):
            return
        if "stylesheet" not in (attrs.get("rel") or "").lower().split():
            return
        # A link is only an ordering hint. Never resolve a URL or read a file.
        path = posixpath.normpath(posixpath.join(self.directory, href)).lstrip("/")
        if path not in self.pending and href.startswith("/"):
            # A nested site can serve its HTML directory as its own document root.
            path = posixpath.normpath(posixpath.join(self.directory, href[1:]))
        if path in self.pending:
            self.styles.append(self.pending.pop(path))

    def handle_starttag(self, tag, attrs):
        if tag in SKIP or tag == "style":
            self.skip.append(tag)
        elif self.skip:
            return
        elif tag == "link":
            self._link(dict(attrs))
        elif tag in self.root:
            self.root[tag] = _attrs(tag, attrs)
        elif tag in STRUCTURE or tag in VOID:
            self.body.append(f"<{tag}{_attrs(tag, attrs)}>")

    def handle_endtag(self, tag):
        if self.skip:
            if tag == self.skip[-1]:
                self.skip.pop()
        elif tag in STRUCTURE:
            self.body.append(f"</{tag}>")

    def handle_data(self, data):
        if self.skip == ["style"]:
            self.styles.append(data)
        elif not self.skip:
            self.body.append(escape(data, quote=False))


def render_preview(sources: dict[str, str], nonce: str) -> str:
    entries = [path for path in sources if path.endswith(".html")]
    if not entries:
        return ""
    if len(entries) != 1 or not isinstance(nonce, str) or not re.fullmatch("[0-9a-f]{32}", nonce):
        raise LabError("预览入口或样式授权无效。")
    entry = entries[0]
    page = _Page(entry, {path: text for path, text in sources.items() if path.endswith(".css")})
    try:
        page.feed(sources[entry])
        page.close()
    except (AssertionError, ValueError) as exc:
        raise LabError("无法解析预览页面。") from exc

    policy = f"default-src 'none'; style-src 'nonce-{nonce}'; base-uri 'none'; form-action 'none'"
    # Escape raw-text delimiters. The CSP blocks network requests, including escaped CSS URLs.
    styles = []
    for sheet in (*page.styles, *page.pending.values()):
        css = sheet.replace("<", r"\3c ")
        styles.append(f'<style nonce="{nonce}">{css}</style>')
    return (
        f"<!doctype html><html{page.root['html']}><head>"
        f'<meta http-equiv="Content-Security-Policy" content="{policy}">'
        f"{''.join(styles)}</head><body{page.root['body']}>{''.join(page.body)}</body></html>"
    )
