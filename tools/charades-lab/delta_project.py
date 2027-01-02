"""Isolated project checks for #111. Caller holds the project lock throughout."""

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from project_git import require
from project_model import validate_spec
from provider import LabError, environment

PARSER = Path(__file__).resolve().with_name("delta_jsx.cjs")
UNSUPPORTED = "当前项目不符合预览反馈范围"
STALE = "请重新核对预览版本。"
TARGETS = {"length": "超长", "duplicate": "重名"}
COLORS = {"deep_blue": "深蓝色", "deep_green": "深绿色"}


class DeltaConflict(LabError):
    """No delta may be published. Do not echo Git or parser diagnostics."""


@dataclass(frozen=True, repr=False)
class Context:
    revision: int
    iteration: int
    task: object
    runtime: object
    generation: int
    address: str
    project: tuple
    applied: tuple
    diff: str
    source: tuple


def _freeze(lab):
    lab.keep = True
    lab.task.can_discard = False
    lab.proposal = lab._approval = None
    lab.phase = "FAILED"
    lab.revision += 1
    lab.error = "项目记录无法核对，已冻结任务，请保留现场。"
    lab._emit(lab.error)
    lab.clear_clarification()
    lab._interrupt()
    if not getattr(lab.runtime, "exit_unconfirmed", False):
        lab._retire_preview()


def _ready(lab, prior):
    if (lab.phase != "PREVIEW_ALIGN" or type(lab.iteration) is not int or lab.iteration <= 0
            or type(lab.revision) is not int or lab.revision <= 0
            or not lab.task or lab.keep or lab.lost or lab.realtime != "local"
            or lab.closing.is_set() or lab._publishing or lab.decoding
            or lab.proposal is not None or lab._approval is not None
            or (lab.worker and lab.worker.is_alive())
            or (prior and (prior.task is not lab.task or prior.revision != lab.revision
                           or prior.iteration != lab.iteration))):
        raise DeltaConflict(STALE)


def _publication(lab, prior):
    runtime = lab.runtime
    generation = getattr(runtime, "generation", None)
    if (type(generation) is not int or generation <= 0 or not runtime.running or not runtime.url
            or runtime.exit_unconfirmed or runtime.task is not lab.task
            or (prior and (runtime is not prior.runtime or runtime.url != prior.address
                           or generation != prior.generation))):
        raise DeltaConflict(STALE)


def check_binding(lab, prior):
    """Project lock held. Identity and availability only, never Git or retirement."""
    _ready(lab, prior)
    _publication(lab, prior)


def _verify(lab, prior):
    # Task.current rechecks the source, index, branch, inventory, actual file bytes and
    # base-relative Git patch. ProjectLab._current also checks the publication record.
    task = lab.task
    source = lab._current()
    if task.single:
        source = {task.file: source}
    require(task.project is lab.project and task.can_discard and tuple(lab.selected) == task.files)
    require(source.keys() == task.expected.keys() == task.original.keys() == set(task.files))
    require(all(source[name].encode("utf-8") == task.expected[name] for name in task.files))
    require(task.preview == lab.diff and lab.diff and lab.spec == lab.applied)
    require(lab.scope == lab.applied["scope"] and lab.api_entry == getattr(lab.project.stack, "api_entry", ""))
    project = (lab.project.root, lab.project.base, task.path, task.branch, task.files,
               lab.api_entry, tuple(sorted(task.original.items())))
    if prior:
        require(project == prior.project and lab.applied == dict(prior.applied)
                and lab.diff == prior.diff and source == dict(prior.source))
    return project, source


def _recheck(lab):
    # Task.current checks the source *before* computing the patch and texts.
    # Revisit both trees after that work. Read selected bytes last, including
    # the API even when it has no diff. External writers do not take lab.lock.
    task = lab.task
    task._verify()
    lab.project.check()
    for root, files in ((lab.project.root, task.original), (task.path, task.expected)):
        for name, expected in files.items():
            path = root / name
            require(path.resolve(strict=True) == path and path.is_file())
            require(path.read_bytes() == expected)


def _added(diff, path, text):
    """Map new-side hunk coordinates to verified source lines, never matching deletions."""
    patch = diff.split("\n")
    require(patch[0] == f"diff --git a/{path} b/{path}" and f"+++ b/{path}" in patch)
    lines = text.split("\n")
    added = set()
    current = None
    for row in patch[1:]:
        require(not row.startswith("diff --git "))
        if header := re.match(r"^@@ -[0-9,]+ \+([0-9]+)(?:,[0-9]+)? @@", row):
            current = int(header[1])
        elif current is not None and row.startswith(("+", " ")):
            require(1 <= current <= len(lines) and row[1:] == lines[current - 1])
            if row.startswith("+"):
                added.add(current)
            current += 1
    return added


def _template(scope, limit):
    items = "超长提示文字为红色。重名提示文字为红色。"
    return dict(scope=scope, goal="在新增任务表单分别提示名称过长和重名。",
                behavior=f"任务名称最多{limit}个字符。" + items,
                non_goals="不改后端、提示文案、位置和显示时长。",
                acceptance=f"输入超过{limit}个字符时提示过长。已有名称提示重名。" + items,
                question="")


def _supported(lab, source):
    api = lab.api_entry
    require(api in source and len(source) == 2 and lab.task.original[api] == lab.task.expected[api])
    jsx, = source.keys() - {api}
    require(jsx == "src/main.jsx")
    validate_spec(lab.applied, lab.scope)
    limits = [n for n in (10, 20) if lab.applied == _template(lab.scope, n)]
    require(len(limits) == 1)
    added = _added(lab.diff, jsx, source[jsx])
    node = shutil.which("node", path=os.defpath + ":/opt/homebrew/bin:/usr/local/bin")
    require(node)
    # Only the trusted TypeScript parser receives the JSX, on stdin. No project cwd,
    # config, dependency resolution, script execution or filename in the child.
    result = subprocess.run(
        [node, PARSER], input=json.dumps([source[jsx], limits[0]]).encode(),
        env=environment(Path(os.devnull)), cwd=PARSER.parent,
        capture_output=True, timeout=5, check=True,
    )
    lines = json.loads(result.stdout)
    require(len(lines) == 3 and all(n in added for n in lines))


def snapshot(lab, prior=None, *, revoke=None, final=False):
    """Run on prepare and at each full Git gate, never while holding the session lock."""
    _ready(lab, prior)
    try:
        project, source = _verify(lab, prior)
        if final:
            _recheck(lab)
    except Exception as exc:  # A verifier can fail after setting can_discard=False.
        # Revoke the bound session before publishing failure or waiting for
        # runtime retirement. A heartbeat does not take the project lock.
        if revoke is not None:
            revoke()
        _freeze(lab)
        raise DeltaConflict(lab.error) from exc
    check_binding(lab, prior)
    if prior:
        # All source bytes, the applied card and the cumulative patch match the parsed copy.
        return prior
    try:
        _supported(lab, source)
    except (LabError, OSError, ValueError, subprocess.SubprocessError) as exc:
        raise DeltaConflict(UNSUPPORTED) from exc
    check_binding(lab, None)
    return Context(lab.revision, lab.iteration, lab.task, lab.runtime, lab.runtime.generation,
                   lab.runtime.url, project, tuple(lab.applied.items()), lab.diff, tuple(source.items()))


def propose(context, target, color):
    if not isinstance(target, str) or not isinstance(color, str) or target not in TARGETS or color not in COLORS:
        raise DeltaConflict(UNSUPPORTED)
    draft = dict(context.applied)
    if not any(draft == _template(draft.get("scope"), limit) for limit in (10, 20)):
        raise DeltaConflict(UNSUPPORTED)
    old = TARGETS[target] + "提示文字为红色。"
    new = TARGETS[target] + "提示文字为" + COLORS[color] + "。"
    for name in ("behavior", "acceptance"):
        if draft[name].count(old) != 1:
            raise DeltaConflict(UNSUPPORTED)
        draft[name] = draft[name].replace(old, new, 1)
    validate_spec(draft, draft["scope"])
    return draft


def adopt(lab, context, shown, target, color, admit, *, verify=None):
    """Caller holds project lock. Rebuild just the confirmed change before admission."""
    check_binding(lab, context)
    previous = dict(context.applied)
    change = propose(context, target, color)
    if verify is None:
        snapshot(lab, context, final=True)
    else:
        verify()
    if (lab.applied != previous or lab.spec != lab.applied or lab.diff != context.diff
            or change != shown):
        raise DeltaConflict(STALE)
    with admit():
        lab.previous, lab.spec = previous, change
        lab.error = lab.transcript = ""
        lab.clear_clarification()
        lab.phase = "AWAITING_APPROVAL"
        lab.revision += 1
