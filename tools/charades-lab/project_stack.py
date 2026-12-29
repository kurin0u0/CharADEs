"""Read-only admission checks for an explicitly trusted npm app. No package execution."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from project_git import LIMIT, checked, fingerprint, git, require

PACKAGE = re.compile(r"(?:@[a-z0-9][a-z0-9_.-]*/)?[a-z0-9][a-z0-9_.-]*")
VERSION = re.compile(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")
MANIFEST_LIMIT = 8 * 1024 * 1024
BAD_LOCK = "请核对 npm 直接依赖、package-lock.json v3 和已安装版本。"
SEGMENT = r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*"


def _mapping(value):
    require(isinstance(value, dict), BAD_LOCK)
    return value


def _object(pairs):
    value = dict(pairs)
    require(len(value) == len(pairs), BAD_LOCK)
    return value


def _json(data):
    return _mapping(json.loads(data.decode("utf-8"), object_pairs_hook=_object))


def _matches(spec, version):
    """Bounded subset of npm semver: exact releases and simple ^x.y.z / ~x.y.z."""
    if not isinstance(spec, str) or not isinstance(version, str) or not VERSION.fullmatch(version):
        return False
    if spec == version:
        return True
    if not spec.startswith(("^", "~")) or not VERSION.fullmatch(spec[1:]):
        return False
    lower = tuple(map(int, spec[1:].split(".")))
    actual = tuple(map(int, version.split(".")))
    # A caret fixes through the first nonzero component, a tilde fixes major and minor.
    fixed = 2 if spec[0] == "~" else next((i + 1 for i, n in enumerate(lower) if n), 3)
    return actual >= lower and actual[:fixed] == lower[:fixed]


def _read(path, limit=MANIFEST_LIMIT):
    require(path.resolve(strict=True) == path and path.is_file())
    with path.open("rb") as source:
        data = source.read(limit + 1)
    require(0 < len(data) <= limit and b"\0" not in data)
    return data


def tracked_bytes(project, relative, limit=LIMIT):
    require(relative in project.tracked, "全栈项目缺少已跟踪的清单、锁文件、配置或 API。")
    data = _read(project.root / relative, limit)
    require(data == git(project.root, "cat-file", "blob", f"{project.base}:{relative}"))
    return data


@dataclass(frozen=True)
class Stack:
    packages: list[str]
    deps: Path
    entries: dict[str, bytes]
    installed: dict[Path, tuple]
    api_entry: str = ""
    workspace: bool = False
    nested_deps: Path | None = None

    def verify(self, root, expected=None):
        for name, data in self.entries.items():
            # Only the task gets this override. The source always uses the committed blob.
            if name == self.api_entry and expected is not None:
                data = expected[name]
            require(_read(root / name, len(data)) == data, "全栈入口已改变，请检查项目。")
        # Detect directory replacements and package manifest changes, not package content integrity.
        for path, identity in self.installed.items():
            require(path.resolve(strict=True) == path and fingerprint(path) == identity, BAD_LOCK)


def _direct(manifest, locked):
    direct = {}
    for field in ("dependencies", "devDependencies"):
        names = _mapping(manifest.get(field, {}))
        require(names == locked.get(field, {}) and direct.keys().isdisjoint(names), BAD_LOCK)
        direct.update(names)
    require(
        not manifest.get("optionalDependencies") and not locked.get("optionalDependencies"), BAD_LOCK
    )
    return direct


def _package(name, spec, folder, record, installed):
    require(not record.get("link") and _matches(spec, record.get("version")), BAD_LOCK)
    path = folder / "package.json"
    require(folder.resolve(strict=True) == folder and folder.is_dir(), BAD_LOCK)
    installed[folder] = fingerprint(folder)
    installed[path] = fingerprint(path)
    local = _json(_read(path))
    require(local.get("name") == name and local.get("version") == record["version"], BAD_LOCK)


def _workspace(project, api_entry, discovered):
    filename = SEGMENT if discovered else "index"
    match = re.fullmatch(rf"({SEGMENT})/src/{filename}\.(?:ts|js|mjs)", api_entry)
    require(
        match and re.fullmatch(SEGMENT, project.vite) and match[1].lower() != project.vite.lower(),
        "拆分项目需指定两个不同的工作区与一个 src/index.ts、js 或 mjs 后端入口。",
    )
    return match[1]


def _check_workspace(root, directory, manifest, locked, packages):
    name = manifest.get("name")
    require(
        isinstance(name, str) and PACKAGE.fullmatch(name) and not manifest.get("workspaces"), BAD_LOCK
    )
    require(
        locked.get("name", directory) == name and locked.get("version") == manifest.get("version"),
        BAD_LOCK,
    )
    key = "node_modules/" + name
    link = root / key
    if key in packages or link.is_symlink() or link.exists():
        record = _mapping(packages.get(key))
        require(record.get("link") is True and record.get("resolved") == directory, BAD_LOCK)
        require(link.is_symlink() and link.resolve(strict=True) == root / directory, BAD_LOCK)


@checked
def configure_stack(project, *, api_entry="", discovered=False):
    """Called after configure() has validated the selected application path."""
    require(isinstance(api_entry, str))
    single = (Path(project.vite) / "api/index.mjs").as_posix()
    server = _workspace(project, api_entry, discovered) if api_entry and api_entry != single else ""
    root = project.root if server else project.root / project.vite
    deps = root / "node_modules"
    require(deps.is_dir() and deps.resolve() == deps, "请预装可信项目的本地 npm 依赖。")
    require(not any("node_modules" in Path(p).parts for p in project.tracked), BAD_LOCK)
    entries = {}

    def tracked(name):
        path = root / name
        relative = path.relative_to(project.root).as_posix()
        data = tracked_bytes(project, relative, MANIFEST_LIMIT if name.endswith(".json") else LIMIT)
        entries[relative] = data
        return data

    manifest = _json(tracked("package.json"))
    lock = _json(tracked("package-lock.json"))
    require(lock.get("lockfileVersion") == 3, BAD_LOCK)
    packages = _mapping(lock.get("packages"))
    top = _mapping(packages.get(""))
    manifests = {"": manifest}
    installed = {deps: fingerprint(deps)}
    nested = None
    if server:
        tracked(api_entry)
        workspaces = manifest.get("workspaces")
        require(
            workspaces in ([project.vite, server], [server, project.vite])
            and top.get("workspaces") == workspaces,
            BAD_LOCK,
        )
        require(all(top.get(key) == manifest.get(key) for key in ("name", "version")), BAD_LOCK)
        for directory in workspaces:
            child = _json(tracked(directory + "/package.json"))
            _check_workspace(root, directory, child, _mapping(packages.get(directory)), packages)
            manifests[directory] = child
        candidate = root / server / "node_modules"
        if candidate.exists() or candidate.is_symlink():
            require(candidate.is_dir() and candidate.resolve(strict=True) == candidate, BAD_LOCK)
            nested = candidate
            installed[nested] = fingerprint(nested)
    else:
        require(not manifest.get("workspaces") and not top.get("workspaces"), BAD_LOCK)
        tracked("vite.config.mjs")
        tracked("api/index.mjs")

    names = {}
    for directory, owner in manifests.items():
        for name, spec in _direct(owner, packages[directory]).items():
            require(PACKAGE.fullmatch(name) and name != "node_modules", BAD_LOCK)
            key = "node_modules/" + name
            if directory:
                local = directory + "/" + key
                # Never silently fall back to a hoisted package in place of a nested direct dependency.
                if local in packages or (root / local).exists() or (root / local).is_symlink():
                    require(directory == server and nested, BAD_LOCK)
                    key = local
            _package(name, spec, root / key, _mapping(packages.get(key)), installed)
            names[name] = None
    require(names, BAD_LOCK)
    stack = Stack(list(names), deps, entries, installed, api_entry, bool(server), nested)
    stack.verify(project.root)
    project.stack = stack
