"""One worktree per approved scope, with a cumulative preview and one final commit."""

import os
import re
import secrets
import stat
import subprocess
import tempfile
from functools import wraps
from pathlib import Path

from provider import ExitUnconfirmed, LabError, environment

EXCLUDED = {"data", "recordings", "traces", "node_modules", "vendor", "dist", "build"}
SENSITIVE = re.compile(r"secret|credential|password|token|private_key", re.IGNORECASE)
LIMIT = 65536
DIFF = ("diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--no-color", "--text")
OPTIONS = (
    "core.hooksPath=" + os.devnull,
    "core.fsmonitor=false",
    "gc.auto=0",
    "core.autocrlf=false",
    "diff.autoRefreshIndex=false",
    "commit.gpgSign=false",
)
LOCAL_ERRORS = (OSError, subprocess.SubprocessError, ValueError, RuntimeError)


def checked(operation):
    """Keep raw terminal output, filenames and OS errors out of responses."""

    @wraps(operation)
    def run(*args, **kwargs):
        try:
            return operation(*args, **kwargs)
        except LOCAL_ERRORS as exc:
            raise LabError("文件或 Git 操作失败。请在本机检查仓库和任务目录。") from exc

    return run


def require(ok, message="仓库或任务状态已改变，请手动检查。"):
    if not ok:
        raise LabError(message)


def git(root, *args, data=None):
    env = environment(Path(os.devnull))
    env.update(
        GIT_AUTHOR_NAME="CharADEs",
        GIT_AUTHOR_EMAIL="charades@example.invalid",
        GIT_COMMITTER_NAME="CharADEs",
        GIT_COMMITTER_EMAIL="charades@example.invalid",
        GIT_CEILING_DIRECTORIES=str(root.parent),
        GIT_NO_REPLACE_OBJECTS="1",
        GIT_NO_LAZY_FETCH="1",
        GIT_ATTR_NOSYSTEM="1",
        GIT_LITERAL_PATHSPECS="1",
        LC_ALL="C",
    )
    return subprocess.run(
        ["git", *(item for setting in OPTIONS for item in ("-c", setting)), *args],
        cwd=root,
        env=env,
        check=True,
        capture_output=True,
        input=data or b"",
        timeout=10,
    ).stdout


def identity(root):
    require(root.resolve(strict=True) == root)
    require(git(root, "rev-parse", "--show-toplevel") == os.fsencode(root) + b"\n")
    names = git(root, "config", "--name-only", "-z", "--list").lower().split(b"\0")
    require(
        not any(
            name.startswith((b"filter.", b"submodule.", b"extensions.partialclone")) for name in names
        ),
        "暂不支持 Git filters、submodule 或 partial clone。",
    )
    ref = git(root, "symbolic-ref", "HEAD").decode().rstrip("\n")
    require(ref.startswith("refs/heads/"))
    require(git(root, "symbolic-ref", "--no-recurse", "HEAD") == (ref + "\n").encode())
    return ref, git(root, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()


def eligible(name):
    return (
        len(name) <= 180
        and re.fullmatch(r"[A-Za-z0-9_./ -]+\.(py|js|mjs|cjs|html|css|jsx|ts|tsx)", name)
        and not SENSITIVE.search(name)
        and all(not p.startswith((".", "-")) and p.lower() not in EXCLUDED for p in name.split("/"))
    )


def source_text(data):
    require(0 < len(data) <= LIMIT and b"\0" not in data, "只支持 1–65536 字节的 UTF-8 源文件。")
    return data.decode("utf-8")


class Project:
    @checked
    def __init__(self, repo: Path, worktrees: Path | None = None, *, web=False, dynamic=False):
        self.root = repo.resolve(strict=True)
        self.directory = fingerprint(self.root)[:3]
        self.worktrees = (
            worktrees or Path.home() / "Library/Application Support/CharADEs/worktrees"
        ).resolve()
        require(not self.worktrees.is_relative_to(self.root), "任务目录必须位于项目之外。")
        self.ref, self.base = identity(self.root)
        self.files = []
        self.tracked = set()
        self.symlinks = False
        self.stack = None
        entries = git(self.root, "ls-tree", "-rlz", self.base).split(b"\0")[:-1]
        for entry in entries:
            metadata, raw = entry.split(b"\t", 1)
            mode, kind, _, size = metadata.split()
            require(kind == b"blob", "暂不支持含 submodule 的项目。")
            name = os.fsdecode(raw)
            self.tracked.add(name)
            self.symlinks |= mode == b"120000"
            if not dynamic and name.endswith((".jsx", ".ts", ".tsx")):
                continue
            if not (web or dynamic) and name.endswith((".html", ".css")):
                continue
            if (
                mode == b"100644"
                and 0 < int(size) <= LIMIT
                and (dynamic or len(self.files) < 500)
                and eligible(name)
            ):
                self.files.append(name)
        self.check()

    @checked
    def check(self):
        require(fingerprint(self.root)[:3] == self.directory)
        require(identity(self.root) == (self.ref, self.base), "源分支或 HEAD 已改变。")
        staged = git(self.root, "ls-files", "-v", "--stage", "-z").split(b"\0")[:-1]
        require(
            all(row.startswith((b"H 100644 ", b"H 100755 ", b"H 120000 ")) for row in staged),
            "不支持 submodule、冲突或隐藏修改的 index。",
        )
        require(
            not git(
                self.root, "status", "--porcelain", "--untracked-files=all", "--ignore-submodules=all"
            ),
            "请先保存源仓库的暂存、修改和未跟踪文件。",
        )

        if self.stack:
            self.stack.verify(self.root)

    def task(self, file: str | list[str]):
        single = isinstance(file, str)
        names = [file] if single else file
        validate_selection(names, self.files)
        if self.stack and self.stack.api_entry:
            require(self.stack.api_entry in names and len(names) >= 2, "请同时选择 API 入口和前端源码。")
        return Task(self, tuple(names), single)


def validate_selection(names, candidates):
    require(
        isinstance(names, list)
        and 1 <= len(names) <= 4
        and all(isinstance(name, str) and name in candidates for name in names)
        and len(set(names)) == len(names)
        and sum(name.endswith(".html") for name in names) <= 1,
        "请选择 1–4 个不同的候选文件，最多一个 HTML。",
    )


def fingerprint(path):
    return _stamp(path.lstat())


def _stamp(info):
    return info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size, info.st_ctime_ns


def inventory(root):
    """Git status alone misses ignored files, empty directories and some mode changes."""
    entries = {}

    def visit(directory):
        for path in directory.iterdir():
            name = str(path.relative_to(root))
            item = fingerprint(path)
            if stat.S_ISDIR(item[2]):
                entries[name] = item[:3]
                visit(path)
            else:
                entries[name] = item

    visit(root)
    return entries


class Task:
    def __init__(self, project, names, single):
        self.project, self.files, self.single = project, names, single
        self.file = names[0]
        identifier = secrets.token_hex(12)
        self.path = project.worktrees / identifier
        self.parent = self.link = None
        if project.stack:
            self.path /= "repo"
        self.branch = f"feat/voice-{identifier}-astra"
        self.ref = "refs/heads/" + self.branch
        self.can_discard = False
        self.started = False
        self.preview = None

    def _verify_parent(self):
        if not self.project.stack:
            return
        parent = self.path.parent
        require(parent.resolve(strict=True) == parent and fingerprint(parent)[:3] == self.parent)
        expected = {"repo"}
        if self.link is not None:
            expected.add("node_modules")
            link = parent / "node_modules"
            require(fingerprint(link) == self.link and link.readlink() == self.project.stack.deps)
        require({entry.name for entry in parent.iterdir()} == expected, "任务父目录已改变，请保留现场。")

    def _change_link(self, create):
        # Anchor the mutation to the original directory even if its name is replaced.
        fd = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            require(_stamp(os.fstat(fd))[:3] == self.parent)
            name = "node_modules"
            if create:
                os.symlink(self.project.stack.deps, name, dir_fd=fd)
                self.link = _stamp(os.stat(name, dir_fd=fd, follow_symlinks=False))
            else:
                require(_stamp(os.stat(name, dir_fd=fd, follow_symlinks=False)) == self.link)
                os.unlink(name, dir_fd=fd)
                self.link = None
        finally:
            os.close(fd)
        self._verify_parent()

    @checked
    def link_stack(self):
        require(self.project.stack and self.can_discard)
        self.can_discard = False
        self.project.check()
        self._verify()
        if self.link is None:
            self._change_link(create=True)
        self.can_discard = True

    @checked
    def unlink_stack(self):
        if self.parent is None:
            return
        allowed = self.can_discard
        self.can_discard = False
        self.project.stack.verify(self.path, self.expected)
        self._verify_parent()
        if self.link is not None:
            self._change_link(create=False)
        self.can_discard = allowed

    def _verify(self):
        self._verify_parent()
        if self.project.stack:
            self.project.stack.verify(self.path, self.expected)
        require(fingerprint(self.path)[:3] == self.directory)
        require(inventory(self.path) == self.entries and inventory(self.admin) == self.metadata)
        require(identity(self.path) == (self.ref, self.project.base))
        require(self.index.read_bytes() == self.index_bytes)
        for name, data in self.expected.items():
            path = self.path / name
            require(path.resolve() == path and stat.S_ISREG(path.lstat().st_mode))
            require(path.read_bytes() == data)

    def _texts(self):
        texts = {name: source_text(data) for name, data in self.expected.items()}
        return texts[self.file] if self.single else texts

    @checked
    def start(self):
        require(not self.started)
        self.project.check()
        self.original = {}
        for name in self.files:
            source = self.project.root / name
            require(source.resolve(strict=True) == source and source.is_file())
            data = git(self.project.root, "cat-file", "blob", f"{self.project.base}:{name}")
            source_text(data)
            require(source.read_bytes() == data)
            self.original[name] = data
        self.started = True
        require(self.path.resolve() == self.path)
        require(not git(self.project.root, "for-each-ref", "--format=%(refname)", self.ref))
        if self.project.stack:
            self.path.parent.mkdir(parents=True, mode=0o700)
            self.parent = fingerprint(self.path.parent)[:3]
        self.path.mkdir(parents=True, mode=0o700)
        self.directory = fingerprint(self.path)[:3]
        # A conditional include can enable a filter on the new branch only.
        git(
            self.project.root,
            "worktree",
            "add",
            "--no-checkout",
            "-b",
            self.branch,
            self.path,
            self.project.base,
        )
        require(identity(self.path) == (self.ref, self.project.base))
        git(self.path, "read-tree", self.project.base)
        git(self.path, "checkout-index", "--all", "--index")
        self.project.check()
        self.entries = inventory(self.path)
        files = {name for name, item in self.entries.items() if not stat.S_ISDIR(item[2])}
        require(files == self.project.tracked | {".git"})
        directories = {str(p) for name in files for p in Path(name).parents if p != Path(".")}
        require(self.entries.keys() == files | directories)
        self.admin = Path(os.fsdecode(git(self.path, "rev-parse", "--absolute-git-dir").rstrip(b"\n")))
        self.metadata = inventory(self.admin)
        self.index = self.admin / "index"
        self.index_bytes = self.index.read_bytes()
        self.expected = self.original.copy()
        require(not git(self.path, "status", "--porcelain", "--untracked-files=all", "--ignored"))
        self._verify()
        self.can_discard = True
        return self._texts()

    @checked
    def current(self):
        require(self.can_discard, "当前任务不可恢复。")
        self.can_discard = False
        self.project.check()
        self._verify()
        require(self._diff() == self.preview)
        self.can_discard = True
        return self._texts()

    def _diff(self):
        changed = {name for name in self.files if self.expected[name] != self.original[name]}
        # --name-status can report a reverted file solely because its stat cache is stale.
        stats = git(self.path, *DIFF, "--numstat", "-z", self.project.base).split(b"\0")[:-1]
        require({row.split(b"\t", 2)[-1] for row in stats} == {n.encode() for n in changed})
        if not changed:
            return None
        try:
            git(self.path, *DIFF, "--check", self.project.base)
        except subprocess.CalledProcessError as exc:
            raise LabError("git diff --check 未通过，请检查多余空白或冲突标记。") from exc
        patch = git(self.path, *DIFF, self.project.base)
        require(b"\n@@ " in patch, "无法生成完整文本 Diff。")
        return patch.decode("utf-8")

    def _replace(self, name, data):
        target = self.path / name
        require(target.resolve() == target and fingerprint(target) == self.entries[name])
        # Close before rename. The context also removes the temporary file if rename fails.
        with tempfile.NamedTemporaryFile(dir=target.parent, delete_on_close=False) as pending:
            pending.write(data)
            os.fchmod(pending.fileno(), stat.S_IMODE(target.lstat().st_mode))
            pending.close()
            os.replace(pending.name, target)
        self.expected[name] = data
        self.entries[name] = fingerprint(target)

    @checked
    def apply(self, text: str | dict[str, str], *, publish=None):
        self.current()
        updates = {self.file: text} if self.single else text
        require(
            isinstance(updates, dict) and updates and updates.keys() <= self.expected.keys(),
            "请只修改本轮选中的文件。",
        )
        changes = {}
        for name, value in updates.items():
            require(isinstance(value, str), "修改内容必须是文本。")
            data = value.encode("utf-8")
            source_text(data)
            require(data != self.expected[name], "本轮没有实际改动。")
            changes[name] = data
        require(self.expected | changes != self.original, "累计变化不能为空。")

        self.can_discard = False
        previous = self.expected.copy()
        publishing = False
        try:
            for name, data in changes.items():
                self._replace(name, data)
            patch = self._diff()
            if publish is not None:
                self.project.check()
                self._verify()
                publishing = True
                # Use the bytes actually written, not the caller's mutable input mapping.
                publish({name: data.decode("utf-8") for name, data in changes.items()})
        except ExitUnconfirmed:
            # The publisher may still be accessing these files. No further writes are safe.
            self.can_discard = False
            raise
        except Exception:  # Restore proven writes even when the preview bridge failed.
            # Roll back only a known partial write. Ownership or recovery failure stays frozen.
            self.project.check()
            self._verify()
            for name in reversed(changes):
                if previous[name] != self.expected[name]:
                    self._replace(name, previous[name])
            self._verify()
            require(self._diff() == self.preview)
            # Once publication started the in-memory version may have changed.
            self.can_discard = not publishing
            raise
        self._verify()
        self.preview = patch
        self.can_discard = True
        return self.preview

    @checked
    def commit(self):
        require(self.link is None, "请先关闭全栈预览。")
        require(self.can_discard and self.preview is not None, "仅允许提交已预览的改动。")
        self.current()
        self.can_discard = False
        project = self.project
        git(self.path, "add", "--", *self.files)
        for name, data in self.expected.items():
            require(git(self.path, "cat-file", "blob", ":" + name) == data)
        tree = git(self.path, "write-tree").decode().strip()
        require(git(self.path, *DIFF, project.base, tree) == self.preview.encode("utf-8"))
        label = self.file if len(self.files) == 1 else "project preview"
        subject = f"feat: update {label}-astra"
        sha = git(self.path, "commit-tree", tree, "-p", project.base, "-m", subject).decode().strip()
        require(
            git(self.path, "cat-file", "commit", sha).startswith(
                f"tree {tree}\nparent {project.base}\nauthor ".encode()
            )
        )
        require(identity(self.path) == (self.ref, project.base) and inventory(self.path) == self.entries)
        project.check()
        self._verify_parent()
        # Publish the exact, verified tree only if both refs are still at the approved base.
        transaction = f"verify {project.ref} {project.base}\nupdate {self.ref} {sha} {project.base}\n"
        git(self.path, "update-ref", "--no-deref", "--stdin", data=transaction.encode())
        require(identity(self.path) == (self.ref, sha) and not git(self.path, "status", "--porcelain"))
        return sha

    @checked
    def discard(self):
        require(self.link is None, "请先关闭全栈预览。")
        require(self.can_discard, "无法安全清理，请手动检查。")
        self.current()
        self.can_discard = False
        for name, data in self.original.items():
            if data != self.expected[name]:
                self._replace(name, data)
        self._verify()
        require(self._diff() is None)
        self._verify_parent()
        git(self.project.root, "worktree", "remove", self.path)
        git(self.project.root, "update-ref", "--no-deref", "-d", self.ref, self.project.base)
        if self.parent is not None:
            parent = self.path.parent
            require(parent.resolve(strict=True) == parent and fingerprint(parent)[:3] == self.parent)
            parent.rmdir()
            self.parent = None
