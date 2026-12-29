"""Read the admitted Git snapshot. Only the tool's own parser runs here."""

import json
import re
import subprocess
import threading
from html.parser import HTMLParser
from pathlib import PurePosixPath

from locator import sources
from project_git import checked, git, require, source_text
from project_vite import RUNNER, check_runtime
from provider import environment
from stack_start import configure_discovered

METHODS = {"GET", "POST", "PATCH", "DELETE"}
SEGMENT = r"(?:[A-Za-z0-9_-]+|:[a-zA-Z_][a-zA-Z0-9_]*)"
API = re.compile(rf"/api(?:/{SEGMENT})+")
PAGE = re.compile(rf"/(?:{SEGMENT}(?:/{SEGMENT})*)?")
UNRESOLVED = "无法确认 Hono 路由与前端调用。请检查启动入口和工具依赖，或手动配置联调。"


class ModuleEntry(HTMLParser):
    def __init__(self):
        super().__init__()
        self.entries = []

    def handle_starttag(self, tag, attrs):
        if tag != "script":
            return
        options = dict(attrs)
        require(len(options) == len(attrs), UNRESOLVED)
        if options.get("type") == "module":
            src = options.get("src") or ""
            require(re.fullmatch(r"(?:\./|/)?src/[\w./-]+\.[jt]sx?", src), UNRESOLVED)
            self.entries.append(src.removeprefix("./").removeprefix("/"))


def module_entry(project, files):
    index = (PurePosixPath(project.vite) / "index.html").as_posix()
    parser = ModuleEntry()
    parser.feed(
        source_text(git(project.root, "cat-file", "blob", f"{project.base}:{index}"))
    )
    parser.close()
    require(len(parser.entries) == 1, UNRESOLVED)
    name = parser.entries[0]
    require(not {"", ".", ".."}.intersection(name.split("/")), UNRESOLVED)
    path = (PurePosixPath(project.vite) / name).as_posix()
    require(path in files, UNRESOLVED)
    return path


def validate_routes(routes, files):
    require(isinstance(routes, list) and 1 <= len(routes) <= 64, UNRESOLVED)
    seen, linked = set(), False
    for item in routes:
        require(isinstance(item, dict) and set(item) == {"method", "path", "callers"})
        method, path, callers = item["method"], item["path"], item["callers"]
        require(isinstance(method, str) and method in METHODS)
        require(isinstance(path, str) and len(path) <= 180 and API.fullmatch(path))
        require((method, path) not in seen, UNRESOLVED)
        seen.add((method, path))
        require(isinstance(callers, list) and len(callers) <= 16)
        for caller in callers:
            require(isinstance(caller, dict) and set(caller) == {"file", "page"})
            require(isinstance(caller["file"], str) and caller["file"] in files)
            page = caller["page"]
            require(isinstance(page, str) and len(page) <= 180 and PAGE.fullmatch(page))
            linked = True
    require(linked, UNRESOLVED)


@checked
def inspect_routes(project):
    api = project.stack.api_entry
    files = {
        k: v
        for k, v in sources(project, api, threading.Event())
        if not k.endswith(".css")
    }
    entry = module_entry(project, files)
    files[api] = source_text(project.stack.entries[api])
    config = project.stack.entries.get("vite.config.mjs", b"").decode()
    node = check_runtime(stack=True)
    script = RUNNER.with_name("inspect_routes.mjs")
    payload = json.dumps(
        {
            "files": files,
            "api": api,
            "vite": project.vite,
            "entry": entry,
            "config": config,
        },
        ensure_ascii=False,
    )
    result = subprocess.run(
        [node, "--max-old-space-size=384", str(script)],
        cwd=script.parent,
        env=environment(script.parent),
        input=payload.encode(),
        timeout=10,
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    require(result.returncode == 0 and len(result.stdout) < 512 * 1024, UNRESOLVED)
    routes = json.loads(result.stdout)
    validate_routes(routes, files.keys() - {api})
    return entry, routes


def discover(project):
    startup = configure_discovered(project)
    entry, routes = inspect_routes(project)
    project.check()
    project.discovery = {"startup": f"{startup} · {entry}", "routes": routes}
