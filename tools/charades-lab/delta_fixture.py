"""#111 synthetic Git repository. Only the prior model turns and Vite are doubles."""

import json
import tempfile
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from project import ProjectLab
from project_git import Project, git
from project_vite import configure
from provider import ExitUnconfirmed

JSX = "src/main.jsx"
API = "api/index.mjs"
HANDLER = "export default () => Response.json([])\n"


def card(limit=10):
    colors = "超长提示文字为红色。重名提示文字为红色。"
    return dict(
        scope=JSX + "\n" + API,
        goal="在新增任务表单分别提示名称过长和重名。",
        behavior=f"任务名称最多{limit}个字符。" + colors,
        non_goals="不改后端、提示文案、位置和显示时长。",
        acceptance=f"输入超过{limit}个字符时提示过长。已有名称提示重名。" + colors,
        question="",
    )


def form(limit=10):
    return """import React, {useState} from "react";
import {createRoot} from "react-dom/client";
const maxLength = LIMIT;
function Form() {
  const [notice, setNotice] = useState("");
  function submit(event) {
    event.preventDefault();
    const field = event.currentTarget.elements.task;
    setNotice(field.value);
    field.value = "";
    field.focus();
    setTimeout(() => setNotice(""), 720);
  }
  return <form onSubmit={submit}>
    <input name="task"/><button>新增</button>
    <div style={{color: "red", fontSize: 16, height: 24}}>
      {notice.length > maxLength ?
        <span role="alert">任务名称过长</span> :
        notice === "已有任务" ?
        <span role="alert">任务名称已存在</span> : null}
    </div>
  </form>;
}
createRoot(document.getElementById("root")).render(<Form/>);
""".replace("LIMIT", str(limit))


class Runtime:
    """Synthetic publication evidence only. No port, imports, build or executable code."""

    def __init__(self, task, origin, *, dialogue):
        self.task, self.generation = task, 0
        self.running, self.exit_unconfirmed = True, False
        self.url = ""
        self.proc, self.home = object(), None

    def prepare(self, changes, cancel):
        self.pending = changes.copy()

    def publish(self, changes):
        if changes != self.pending:
            raise AssertionError("publication differs from staged files")
        self.pending = None
        self.generation += 1
        self.url = "http://127.0.0.1:40123/" + "b" * 32 + "/"

    def abort_pending(self):
        self.pending = None

    def close(self):
        if self.exit_unconfirmed:
            raise ExitUnconfirmed("fixture exit unknown")
        self.running, self.url, self.proc = False, "", None


def _project(home, baseline):
    repo = home / "source"
    files = {
        ".gitignore": "node_modules/\n",
        "index.html": '<div id="root"></div><script type="module" src="/src/main.jsx"></script>',
        JSX: baseline,
        API: HANDLER,
        "vite.config.mjs": "export default {}\n",
    }
    # Minimal package metadata for the existing Stack verifier. No package code is installed.
    manifest = {"dependencies": {"react": "19.3.1", "react-dom": "19.3.1"}}
    packages = {"": manifest}
    for name, version in manifest["dependencies"].items():
        folder = "node_modules/" + name
        files[folder + "/package.json"] = json.dumps(dict(name=name, version=version))
        packages[folder] = dict(version=version)
    files["package.json"] = json.dumps(manifest)
    files["package-lock.json"] = json.dumps(dict(lockfileVersion=3, packages=packages))
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git(repo, "init", "--template=", "-b", "main")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "test: seed synthetic form-astra")
    project = Project(repo, home / "tasks", dynamic=True)
    configure(project, ".", stack=True, api_entry=API)
    return project


class PriorVersion:
    """Bound to this lab only. No third turn, provider fallback, or approval proof."""

    def __init__(self, spec, edits):
        self.replies = [(key, obj) for key, obj in (
            ("SPEC_DRAFTING", {k: v for k, v in spec.items() if k != "scope"}),
            ("EXECUTING", {"changes": edits}),
        )]
        self.calls = []

    def query(self, prompt, schema, cancel):
        self.calls.append(cancel.lab_stage)
        stage, obj = self.replies.pop(0)
        if stage != cancel.lab_stage or cancel.is_set():
            raise AssertionError("unexpected setup turn")
        return obj, None


@contextmanager
def published(limit=10, *, source=None, baseline="export default 1;\n", api_change=False, applied=None):
    """Real select → note → draft → approve → inspect → run, in a fresh temporary repo."""
    spec = card(limit) if applied is None else applied
    edits = [dict(file=JSX, edits=[dict(old=baseline, new=form(limit) if source is None else source)])]
    if api_change:
        edits.append(dict(file=API, edits=[dict(old="[]", new="[1]")]))
    with tempfile.TemporaryDirectory() as tmp:
        project = _project(Path(tmp).resolve(), baseline)
        lab = ProjectLab(project, realtime="local", provider=PriorVersion(spec, edits))

        def step(action, phase, **fields):
            lab.action(dict(action=action, revision=lab.revision, **fields))
            if lab.worker:
                lab.worker.join(20)
                if lab.worker.is_alive():
                    raise AssertionError("setup worker did not exit")
            state = lab.state()
            if state["phase"] != phase:
                raise AssertionError((action, state["phase"], state["error"]))
            return state

        try:
            step("select", "IDLE", files=[JSX, API])
            step("note", "TRANSCRIBED", text="新增任务时分别提示过长和重名")
            if step("draft", "AWAITING_APPROVAL")["spec"] != spec:
                raise AssertionError("wrong setup spec")
            pending = step("approve", "AWAITING_RUN")
            if (pending["actions"] != ["run", "reject"] or not pending["candidate"]["diff"]
                    or pending["candidate"]["api_changed"] != api_change or lab.diff):
                raise AssertionError("missing independent run gate")
            with patch("project.Vite", Runtime):
                state = step("run", "PREVIEW_ALIGN")
            if not state["dev_url"] or not state["diff"] or state["iteration"] != 1:
                raise AssertionError("incomplete fixture publication")
            yield lab
        finally:
            lab.close()
