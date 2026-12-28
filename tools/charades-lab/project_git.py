"""Single-file worktrees for a trusted local project. No model or shell commands."""

import os
import re
import secrets
import stat
import subprocess
import tempfile
from functools import wraps
from pathlib import Path

from provider import LabError, environment

EXCLUDED = {"data", "recordings", "traces", "node_modules", "vendor", "dist", "build"}
SENSITIVE = re.compile(r"secret|credential|password|token|private_key", re.IGNORECASE)
LIMIT = 65536
DIFF = ("diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--no-color")
OPTIONS = (
    "core.hooksPath=" + os.devnull,
    "core.fsmonitor=false",
    "gc.auto=0",
    "core.autocrlf=false",
    "commit.gpgSign=false",
)


def checked(operation):
    """Keep raw terminal output, filenames and OS errors out of responses."""

    @wraps(operation)
    def run(*args, **kwargs):
        try:
            return operation(*args, **kwargs)
        except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as exc:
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
        and re.fullmatch(r"[A-Za-z0-9_./ -]+\.(py|js|mjs|cjs)", name)
        and not SENSITIVE.search(name)
        and all(not p.startswith((".", "-")) and p.lower() not in EXCLUDED for p in name.split("/"))
    )


def source_text(data):
    require(0 < len(data) <= LIMIT and b"\0" not in data, "只支持 1–65536 字节的 UTF-8 源文件。")
    return data.decode("utf-8")


class Project:
    @checked
    def __init__(self, repo: Path, worktrees: Path | None = None):
        self.root = repo.resolve(strict=True)
        self.directory = fingerprint(self.root)[:3]
        self.worktrees = (
            worktrees or Path.home() / "Library/Application Support/CharADEs/worktrees"
        ).resolve()
        require(not self.worktrees.is_relative_to(self.root), "任务目录必须位于项目之外。")
        self.ref, self.base = identity(self.root)
        self.files = []
        self.tracked = set()
        entries = git(self.root, "ls-tree", "-rlz", self.base).split(b"\0")[:-1]
        for entry in entries:
            metadata, raw = entry.split(b"\t", 1)
            mode, kind, _, size = metadata.split()
            require(kind == b"blob", "暂不支持含 submodule 的项目。")
            name = os.fsdecode(raw)
            self.tracked.add(name)
            if mode == b"100644" and 0 < int(size) <= LIMIT and len(self.files) < 500 and eligible(name):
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

    def task(self, file: str):
        require(file in self.files, "请选择列表内的源文件。")
        return Task(self, file)


def fingerprint(path):
    info = path.lstat()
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
    def __init__(self, project, file):
        self.project, self.file = project, file
        identifier = secrets.token_hex(12)
        self.path = project.worktrees / identifier
        self.branch = f"feat/voice-{identifier}-astra"
        self.ref = "refs/heads/" + self.branch
        self.target = self.path / file
        self.can_discard = False
        self.started = False
        self.preview = None

    def _verify(self):
        self.can_discard = False
        require(fingerprint(self.path)[:3] == self.directory)
        require(inventory(self.path) == self.entries and inventory(self.admin) == self.metadata)
        require(identity(self.path) == (self.ref, self.project.base))
        require(
            self.index.read_bytes() == self.index_bytes and self.target.read_bytes() == self.expected
        )
        self.can_discard = True

    @checked
    def start(self):
        require(not self.started)
        self.project.check()
        source = self.project.root / self.file
        require(source.resolve(strict=True) == source and source.is_file())
        self.original = git(self.project.root, "cat-file", "blob", f"{self.project.base}:{self.file}")
        text = source_text(self.original)
        require(source.read_bytes() == self.original)
        self.started = True
        require(self.path.resolve() == self.path)
        require(not git(self.project.root, "for-each-ref", "--format=%(refname)", self.ref))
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
        require(self.target.resolve() == self.target and stat.S_ISREG(self.target.lstat().st_mode))
        self.admin = Path(os.fsdecode(git(self.path, "rev-parse", "--absolute-git-dir").rstrip(b"\n")))
        self.metadata = inventory(self.admin)
        self.index = self.admin / "index"
        self.index_bytes = self.index.read_bytes()
        self.expected = self.original
        require(not git(self.path, "status", "--porcelain", "--untracked-files=all", "--ignored"))
        self._verify()
        return text

    def _replace(self, data):
        self.can_discard = False
        with tempfile.NamedTemporaryFile(dir=self.target.parent, delete=False) as pending:
            pending.write(data)
            os.fchmod(pending.fileno(), stat.S_IMODE(self.target.lstat().st_mode))
        os.replace(pending.name, self.target)
        self.expected = data
        self.entries[self.file] = fingerprint(self.target)
        self._verify()

    @checked
    def apply(self, text: str):
        require(self.can_discard and self.preview is None)
        self._verify()
        data = text.encode("utf-8")
        source_text(data)
        require(data != self.original, "没有实际改动。")
        self._replace(data)
        try:
            git(self.path, *DIFF, "--check", self.project.base)
        except subprocess.CalledProcessError as exc:
            raise LabError("git diff --check 未通过，请检查多余空白或冲突标记。") from exc
        require(
            git(self.path, *DIFF, "--name-status", "-z", self.project.base)
            == b"M\0" + self.file.encode() + b"\0"
        )
        patch = git(self.path, *DIFF, self.project.base)
        require(b"\n@@ " in patch, "无法生成完整文本 Diff。")
        self._verify()
        self.preview = patch.decode("utf-8")
        return self.preview

    @checked
    def commit(self):
        require(self.can_discard and self.preview is not None, "仅允许提交已预览的改动。")
        self._verify()
        self.can_discard = False
        project = self.project
        project.check()
        git(self.path, "add", "--", self.file)
        require(git(self.path, "cat-file", "blob", ":" + self.file) == self.expected)
        tree = git(self.path, "write-tree").decode().strip()
        require(git(self.path, *DIFF, project.base, tree) == self.preview.encode("utf-8"))
        subject = f"feat: update {self.file}-astra"
        sha = git(self.path, "commit-tree", tree, "-p", project.base, "-m", subject).decode().strip()
        require(
            git(self.path, "cat-file", "commit", sha).startswith(
                f"tree {tree}\nparent {project.base}\nauthor ".encode()
            )
        )
        require(identity(self.path) == (self.ref, project.base) and inventory(self.path) == self.entries)
        project.check()
        # Publish the exact, verified tree only if both refs are still at the approved base.
        transaction = f"verify {project.ref} {project.base}\nupdate {self.ref} {sha} {project.base}\n"
        git(self.path, "update-ref", "--no-deref", "--stdin", data=transaction.encode())
        require(identity(self.path) == (self.ref, sha) and not git(self.path, "status", "--porcelain"))
        return sha

    @checked
    def discard(self):
        require(self.can_discard, "无法安全清理，请手动检查。")
        self.can_discard = False
        self.project.check()
        self._verify()
        if self.expected != self.original:
            self._replace(self.original)
        self.can_discard = False
        git(self.project.root, "worktree", "remove", self.path)
        git(self.project.root, "update-ref", "--no-deref", "-d", self.ref, self.project.base)
