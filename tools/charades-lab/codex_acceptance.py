"""Explicit, synthetic local acceptance for the existing ProjectLab execution path."""

import json
import subprocess
import tempfile
import time
from pathlib import Path

from codex_isolation import clean_env, preflight
from codex_local import LocalCall
from execution import Execution
from project import ProjectLab
from project_git import Project
from project_model import CHANGES_SCHEMA, EDIT_SCHEMA, SPEC_SCHEMA
from provider import LabError


class LocalTrial:
    def __init__(self):
        self.card = self.approval = self.call = None

    def prepare(self, revision, old, new):
        self.card = (revision, {
            "goal": "Edit the heading",
            "behavior": f"Change {old} to {new} in the heading.",
            "non_goals": "Keep other text and markup.",
            "acceptance": f"The heading reads {new}.",
            "question": "",
        })
        self.approval = self.call = None

    def query(self, prompt, schema, turn):
        if turn.lab_provider is not self or turn.is_set():
            raise LabError("验收调用已失效。")
        if (turn.lab_stage == "SPEC_DRAFTING" and schema is SPEC_SCHEMA and self.card
                and turn.lab_revision == self.card[0] and not isinstance(turn, Execution)):
            _, card = self.card
            self.card = None
            self.approval = turn.lab_revision + 2
            return card, None
        if (turn.lab_stage != "EXECUTING" or not isinstance(turn, Execution) or not turn.local
                or self.approval is None or turn.lab_revision != self.approval
                or (schema is not EDIT_SCHEMA and schema is not CHANGES_SCHEMA)):
            raise LabError("本次验收的阶段、版本或请求类型不匹配。")
        self.approval = None
        self.call = LocalCall(turn)
        return self.call.run(prompt, schema)


def git(repo, *args):
    return subprocess.run(
        ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
         "-c", "core.hooksPath=/dev/null", *args],
        env=clean_env(repo), cwd=repo, check=True, capture_output=True,
        stdin=subprocess.DEVNULL, timeout=10,
    ).stdout


class ObservedProject(Project):
    """Count calls on this synthetic task only. Every operation still runs unmodified."""

    applies = commits = 0

    def task(self, file):
        task = super().task(file)
        apply, commit = task.apply, task.commit

        def apply_once(*args, **kwargs):
            self.applies += 1
            return apply(*args, **kwargs)

        def commit_once():
            self.commits += 1
            return commit()

        task.apply, task.commit = apply_once, commit_once
        return task


def synthetic(root):
    repo = root / "project"
    repo.mkdir()
    git(repo, "init", "--template=", "-b", "main")
    (repo / "index.html").write_text("<h1>Blue</h1>\n")
    git(repo, "add", "index.html")
    git(repo, "commit", "-m", "test: seed isolated heading-astra")
    return ProjectLab(ObservedProject(repo, root / "tasks", web=True), provider=LocalTrial())


def act(lab, action, **fields):
    return lab.action({"action": action, "revision": lab.state()["revision"], **fields})


def approve(lab, old, new):
    if not lab.iteration:
        act(lab, "select", file="index.html")
    rev = act(lab, "listen")["revision"]
    text = lab.recognize(rev, b"00", lambda _: f"Change the heading from {old} to {new}.")
    lab.provider.prepare(text["revision"] + 1, old, new)
    act(lab, "draft")
    lab.worker.join(5)
    card = lab.state()
    if (card["phase"] != "AWAITING_APPROVAL" or card["spec"]["question"]
            or card["spec"]["scope"] != "index.html" or new not in card["spec"]["acceptance"]):
        raise LabError("未得到本轮可批准的卡片。")
    return act(lab, "approve")


def snapshot(lab):
    """Keep file identities and bytes private. Include the source and both indexes."""
    repo, task = lab.project.root, lab.task
    paths = [repo / "index.html", repo / ".git/index", task.path / "index.html", task.index]
    return tuple((p.stat().st_ino, p.stat().st_ctime_ns, p.read_bytes()) for p in paths)


def baseline(lab):
    root = lab.project.root
    return (git(root, "rev-parse", "HEAD"), git(root, "show-ref", "--heads"),
            git(root, "worktree", "list", "--porcelain"), (root / "index.html").read_bytes(),
            (root / ".git/index").read_bytes())


def check(ok):
    if not ok:
        raise LabError("合成验收断言不成立，请保留本轮核对。")


def trial(lab, stop):
    old, new = ("Green", "Amber") if lab.iteration else ("Blue", "Green")
    before = lab.state()
    applied = lab.project.applies
    start = approve(lab, old, new)
    check(start["phase"] == "EXECUTING")
    turn = lab.cancel
    deadline = time.monotonic() + 150
    evidence = None
    accepted = False
    active_ns = after_ns = None
    while lab.worker.is_alive() and time.monotonic() < deadline:
        call = lab.provider.call
        if call and stop and not accepted:
            if evidence is None:
                evidence = snapshot(lab)
            if call.delta.is_set() and call.active():
                active_ns = time.monotonic_ns()
                try:
                    receipt = lab.action({"action": "stop", "revision": start["revision"]})
                    accepted = receipt["phase"] == "STOPPING" and not receipt["actions"]
                    if call.active():
                        after_ns = time.monotonic_ns()
                except LabError:
                    break  # Completion may have won. Never retry the write.
        lab.worker.join(0.01)
    lab.worker.join(3)
    check(not lab.worker.is_alive())
    state = lab.state()
    terminal_ns = time.monotonic_ns()
    call = lab.provider.call
    report = turn.report()
    confirmed = (not report["uncertain"] and {"cli", "model", "relay"} <= report["resources"].keys())
    if call and after_ns is None:
        after_ns = call.active_after_ns
    hit = bool(accepted and active_ns and after_ns and call.delta_ns
               and call.delta_ns <= active_ns <= turn.t0 <= after_ns)
    row = {
        "planned": "stop" if stop else "edit", "iteration": before["iteration"],
        "phase": state["phase"], "stage_ms": state["usage"][-1]["elapsed_ms"],
        "cold_ms": call.cold_ms if call else None, "http_status": call.status if call else None,
        "approvals": 1, "accepted": accepted, "in_flight": hit,
        "applies": lab.project.applies - applied, "commits": lab.project.commits,
        "first_delta_ns": call.delta_ns if call else None, "active_ns": [active_ns, after_ns],
        "observed_terminal_ms": (terminal_ns - turn.t0) / 1e6 if accepted else None,
        "on_time": bool(hit and report["on_time"]), "confirmed": confirmed,
        "requests": len(report["request_tokens"]), "accounting": report,
    }
    ok = (confirmed and not state["commit"] and row["commits"] == 0 and row["applies"] == int(not stop)
          and len(state["usage"]) == len(before["usage"]) + 2
          and state["usage"][-1]["tokens"] == report["tokens"] and row["requests"] == 1)
    if accepted:
        # Monitor through the terminal state and for another two seconds.
        stable = True
        until = time.monotonic() + 2
        while time.monotonic() < until:
            stable &= snapshot(lab) == evidence
            time.sleep(0.02)
        row["no_late_writes"] = stable and snapshot(lab) == evidence
        row["restorable"] = (
            state["phase"] == "CANCELLED" and state["revision"] == start["revision"] + 2
            and state["actions"] == (["resume", "discard"] if before["iteration"] else ["discard"])
            and state["iteration"] == before["iteration"] and state["preview"] == before["preview"]
            and state["diff"] == before["diff"]
        )
        row["verified"] = ok and hit and row["no_late_writes"] and row["restorable"]
    else:
        row["applied"] = (state["phase"] == "PREVIEW_ALIGN"
                          and state["iteration"] == before["iteration"] + 1 and state["diff"] != ""
                          and new in state["preview"]
                          and (lab.task.path / "index.html").read_text() == f"<h1>{new}</h1>\n")
        row["verified"] = ok and not stop and row["applied"] and report["tokens"] is not None
    return row


def sample(mode):
    import shutil
    root = Path(tempfile.mkdtemp(prefix="charades-task-", dir="/private/tmp"))
    lab = synthetic(root)
    rows = []
    restored = False
    try:
        origin = baseline(lab)
        if mode != "first":
            rows.append(trial(lab, False))
        if not rows or rows[-1].get("applied"):
            before = lab.state()
            rows.append(trial(lab, True))
            state = lab.state()
            if rows[-1].get("restorable") and mode == "resume":
                resumed = act(lab, "resume")
                same = all(resumed[k] == before[k] for k in (
                    "iteration", "preview", "spec", "diff", "branch", "worktree"
                ))
                rows[-1]["resumed"] = (same and resumed["phase"] == "PREVIEW_ALIGN"
                                       and state["usage"] == resumed["usage"])
                rows[-1]["verified"] &= rows[-1]["resumed"]
        if "discard" in lab.state()["actions"]:
            t0 = time.monotonic_ns()
            result = act(lab, "discard")
            restored = result["phase"] == "ROLLED_BACK" and baseline(lab) == origin
            elapsed = (time.monotonic_ns() - t0) / 1e6
            rows[-1].update(discard_ms=elapsed, restored=restored)
            rows[-1]["verified"] &= restored and elapsed <= 3000
        return {"case": mode, "samples": rows, "restored": restored}
    finally:
        lab.close()
        if restored and not lab.keep:
            shutil.rmtree(root)


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--e11", action="store_true", help="run the five planned real local turns")
    args = parser.parse_args()
    preflight()
    print(json.dumps({"sandbox": "passed", "roles": 3, "descendants": 3}), flush=True)
    if not args.e11:
        return
    ok = True
    for mode in ("resume", "discard", "first"):
        case = sample(mode)
        print(json.dumps(case), flush=True)
        ok &= len(case["samples"]) == (1 if mode == "first" else 2)
        ok &= all(r["verified"] and (r["on_time"] or r["planned"] == "edit")
                  for r in case["samples"])
        if not case["restored"]:
            raise LabError("本次现场未确认已恢复，已停止后续实验。")
    if not ok:
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit("隔离验收未完成。请保留现场并核对本机条件。") from None
