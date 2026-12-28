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


@dataclass(frozen=True)
class Stack:
    packages: list[str]
    deps: Path
    entries: dict[str, bytes]
    installed: dict[Path, tuple]

    def verify(self, root):
        for name, data in self.entries.items():
            require(_read(root / name, len(data)) == data, "全栈入口已改变，请检查项目。")
        # Detect directory replacements and package manifest changes, not package content integrity.
        for path, identity in self.installed.items():
            require(path.resolve(strict=True) == path and fingerprint(path) == identity, BAD_LOCK)


@checked
def configure_stack(project):
    """Called after configure() has validated the selected application path."""
    root = project.root / project.vite
    deps = root / "node_modules"
    require(deps.is_dir() and deps.resolve() == deps, "请预装可信项目的本地 npm 依赖。")
    require(not any("node_modules" in Path(p).parts for p in project.tracked), BAD_LOCK)
    entries = {}
    for name in ("package.json", "package-lock.json", "vite.config.mjs", "api/index.mjs"):
        path = root / name
        relative = path.relative_to(project.root).as_posix()
        require(relative in project.tracked, "全栈项目缺少已跟踪的清单、锁文件、配置或 API。")
        data = _read(path, MANIFEST_LIMIT if name.endswith(".json") else LIMIT)
        require(data == git(project.root, "cat-file", "blob", f"{project.base}:{relative}"))
        entries[relative] = data

    manifest = _json(entries[(Path(project.vite) / "package.json").as_posix()])
    lock = _json(entries[(Path(project.vite) / "package-lock.json").as_posix()])
    require(lock.get("lockfileVersion") == 3 and not manifest.get("workspaces"), BAD_LOCK)
    packages = _mapping(lock.get("packages"))
    top = _mapping(packages.get(""))
    direct = {}
    for field in ("dependencies", "devDependencies"):
        names = _mapping(manifest.get(field, {}))
        require(names == top.get(field, {}) and direct.keys().isdisjoint(names), BAD_LOCK)
        direct.update(names)
    require(direct and not manifest.get("optionalDependencies"), BAD_LOCK)
    installed = {deps: fingerprint(deps)}
    for name, spec in direct.items():
        require(PACKAGE.fullmatch(name) and name != "node_modules", BAD_LOCK)
        record = _mapping(packages.get("node_modules/" + name))
        require(not record.get("link") and _matches(spec, record.get("version")), BAD_LOCK)
        folder = deps / name
        path = folder / "package.json"
        require(folder.resolve(strict=True) == folder and folder.is_dir(), BAD_LOCK)
        installed[folder] = fingerprint(folder)
        installed[path] = fingerprint(path)
        local = _json(_read(path))
        require(local.get("name") == name and local.get("version") == record["version"], BAD_LOCK)
    stack = Stack(list(direct), deps, entries, installed)
    stack.verify(project.root)
    project.stack = stack
