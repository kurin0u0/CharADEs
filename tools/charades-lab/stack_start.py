"""Infer a supported local preview from committed declarations. Never invoke npm scripts."""

import re
import tomllib

from project_git import checked, require
from project_stack import SEGMENT, _json, _mapping, tracked_bytes
from project_vite import configure

LAYOUT = "自动发现需要单包或两个不同的 npm 工作区，以及 React、Vite 和 Hono。"
ENTRY = "无法确认唯一的后端入口，请核对 package.json、开发脚本与 Wrangler 配置。"
SCRIPT = "未识别开发脚本，请手动指定可信的预览入口。"
FRONTEND = {"vite", "react", "react-dom"}


def _packages(manifest):
    return (
        _mapping(manifest.get("dependencies", {})).keys()
        | _mapping(manifest.get("devDependencies", {})).keys()
    )


def _dev(manifest):
    scripts = _mapping(manifest.get("scripts", {}))
    command = scripts.get("dev", scripts.get("start", ""))
    require(isinstance(command, str), SCRIPT)
    return command.strip()


def _declared(manifest):
    for key in ("main", "module"):
        if key in manifest:
            yield manifest[key]
    if "exports" not in manifest:
        return
    target = manifest["exports"]
    if isinstance(target, dict) and "." in target:
        target = target["."]
    if isinstance(target, str):
        yield target
        return
    require(
        isinstance(target, dict) and target.keys() <= {"types", "import", "default", "node"}, ENTRY
    )
    runtime = target.keys() - {"types"}
    require(runtime, ENTRY)
    for key in runtime:
        yield target[key]


def _server(project, directory, manifest, evidence):
    require("hono" in _packages(manifest), LAYOUT)
    paths = list(_declared(manifest))
    sources = ["package.json"] if paths else []
    config = directory + "/wrangler.toml"
    require(
        not any(directory + "/wrangler." + ext in project.tracked for ext in ("json", "jsonc")),
        ENTRY,
    )
    if config in project.tracked:
        data = evidence[config] = tracked_bytes(project, config)
        paths.append(tomllib.loads(data.decode("utf-8")).get("main"))
        sources.append("wrangler.toml")

    script = _dev(manifest)
    if script == "wrangler dev":
        require(config in evidence and "wrangler" in _packages(manifest), ENTRY)
        tool = "Wrangler"
    elif script:
        direct = re.fullmatch(r"(node(?: --watch)?|tsx(?: watch)?) (\S+)", script)
        require(direct, SCRIPT)
        tool = direct[1].split()[0]
        require(tool != "tsx" or tool in _packages(manifest), ENTRY)
        sources.append("开发脚本")
        paths.append(direct[2])
    else:
        tool = "Web API"

    require(paths and all(isinstance(path, str) for path in paths), ENTRY)
    names = {path.removeprefix("./") for path in paths}
    require(len(names) == 1, ENTRY)
    name = names.pop()
    require(
        re.fullmatch(rf"src/{SEGMENT}\.(ts|js|mjs)", name) and not name.endswith(".d.ts"), ENTRY
    )
    return directory + "/" + name, f"{directory} · {tool}（{'、'.join(sources)}）"


@checked
def configure_discovered(project):
    """Resolve exactly one pair and reuse Vite and npm admission before enabling it."""
    project.check()
    require(not project.symlinks, LAYOUT)
    root = _json(tracked_bytes(project, "package.json"))
    require(not {"wrangler.toml", "wrangler.json", "wrangler.jsonc"} & project.tracked, ENTRY)
    evidence = {}
    if "workspaces" in root:
        dirs = root["workspaces"]
        require(
            isinstance(dirs, list)
            and len(dirs) == 2
            and all(
                isinstance(d, str)
                and re.fullmatch(SEGMENT, d)
                and any(name.startswith(d + "/src/") for name in project.files)
                for d in dirs
            )
            and dirs[0].lower() != dirs[1].lower(),
            LAYOUT,
        )
        manifests = {d: _json(tracked_bytes(project, d + "/package.json")) for d in dirs}
        clients = [d for d in dirs if FRONTEND <= _packages(manifests[d])]
        require(len(clients) == 1, LAYOUT)
        directory = clients[0]
        require(_dev(manifests[directory]) in ("vite", "vite dev"), SCRIPT)
        server = next(d for d in dirs if d != directory)
        api, backend = _server(project, server, manifests[server], evidence)
        startup = f"npm workspaces · {directory} · Vite / {backend}"
    else:
        directory, api = ".", "api/index.mjs"
        require(FRONTEND | {"hono"} <= _packages(root), LAYOUT)
        require(
            all(
                isinstance(name, str) and name.removeprefix("./") == api for name in _declared(root)
            ),
            ENTRY,
        )
        script = _dev(root)
        require(script in ("vite", "vite dev", "node dev.mjs", "node ./dev.mjs"), SCRIPT)
        startup = "npm 单包 · Vite / api/index.mjs"
        if script.startswith("node "):
            evidence["dev.mjs"] = tracked_bytes(project, "dev.mjs")
            startup += "（dev.mjs）"

    configure(project, directory, stack=True, api_entry=api, discovered=True)
    # Pin additional startup declarations in both the source and the task.
    project.stack.entries.update(evidence)
    project.check()
    return startup
