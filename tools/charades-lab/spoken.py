"""Opt-in M1 path. No caller-provided prompts, commands, credentials or repository paths."""

import json
import os
import re
import subprocess
import tempfile
import threading
from contextlib import ExitStack
from pathlib import Path

from lab import COUNTER, Lab
from provider import LabError, cli_home, find_codex, run_cli
from visual import encode_png

STEPS = {"二": 2, "两": 2, "三": 3, "五": 5, "2": 2, "3": 3, "5": 5}
LIMITS = {"十": 10, "二十": 20, "10": 10, "20": 20}
DISABLED = (
    "apps",
    "plugins",
    "hooks",
    "shell_tool",
    "unified_exec",
    "js_repl",
    "browser_use_external",
    "memories",
    "multi_agent_v2",
)
SCHEMA = {
    "type": "object",
    "properties": {"code": {"type": "string"}},
    "required": ["code"],
    "additionalProperties": False,
}


def parse_request(text):
    text = re.sub(r"[\s，,。！!]", "", text)
    match = re.fullmatch(
        r"(?:计数器)?每次(?:点击)?加([二两三五235])(?:最多加到|上限(?:是|为)?)(二十|十|10|20)", text
    )
    if match:
        return STEPS[match[1]], LIMITS[match[2]]
    return None


def subscription_env():
    return {"HOME": str(Path.home()), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LC_ALL": "en_US.UTF-8"}


def login(status, stdout, stderr):
    if status or (stdout + stderr).strip() != "Logged in using ChatGPT":
        raise LabError("需要已有的 ChatGPT 登录。请核对 Codex CLI，本次不会使用 API key。")


def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError
    return dict(pairs)


def json_receipt(status, stdout, _stderr):
    """Accept a single tool-free turn. The caller validates the payload schema."""
    if status:
        raise LabError("Codex 未正常完成，请检查订阅、网络及 CLI 版本。不会自动重试。")
    try:
        events = [
            json.loads(line, object_pairs_hook=_unique) for line in stdout.rstrip("\n").split("\n")
        ]
        if events and events[0]["type"] == "thread.started":
            events.pop(0)
        if [e["type"] for e in events] != ["turn.started", "item.completed", "turn.completed"]:
            raise ValueError
        item = events[1]["item"]
        if item["type"] != "agent_message":
            raise ValueError
        obj = json.loads(item["text"], object_pairs_hook=_unique)
        if not isinstance(obj, dict):
            raise TypeError
        usage = events[-1].get("usage")
        keys = ("input_tokens", "output_tokens")
        if isinstance(usage, dict) and all(type(usage.get(k)) is int and usage[k] >= 0 for k in keys):
            return obj, {k: usage[k] for k in keys}
        return obj, None
    except (TypeError, KeyError, ValueError, IndexError, RecursionError) as exc:
        raise LabError("需要一次完整的结构化回执，未接受本次结果。") from exc


def receipt(status, stdout, stderr):
    obj, usage = json_receipt(status, stdout, stderr)
    if set(obj) != {"code"} or not isinstance(obj["code"], str):
        raise LabError("需要一次完整的纯代码回执，未接受本次结果。")
    return obj["code"], usage


def generate(step, limit, cancel):
    if (
        type(step) is not int
        or type(limit) is not int
        or step not in STEPS.values()
        or limit not in LIMITS.values()
    ):
        raise LabError("不支持此步长或上限。")
    prompt = (
        "No tools. Complete the body of this synthetic Python function: def advance(value): ... . "
        "Return one Python return statement using min, integer literals and +. "
        f"Increase value by {step}, cap at {limit}. No explanation."
    )
    return query(prompt, SCHEMA, cancel, validate=receipt)


def query(prompt, schema, cancel, *, validate=json_receipt, image=None):
    """One subscription turn in a fresh directory. Prompts only travel via stdin."""
    png = encode_png(image) if image is not None else None
    exe = find_codex()
    if not exe:
        raise LabError("请先安装并登录 Codex CLI。")
    env = subscription_env()
    with cli_home() as folder, ExitStack() as attachments:
        done = threading.Event()
        run_cli([exe, "login", "status"], folder, env, "", cancel, done, None, validate=login, timeout=5)
        schema_file = folder / "schema.json"
        schema_file.write_text(json.dumps(schema))
        args = [
            exe,
            "--ask-for-approval",
            "never",
            "exec",
            "--json",
            "--ephemeral",
            "--ignore-user-config",
            "--no-read-memories",
            "--no-subagents",
            "--web-search",
            "disabled",
            "--sandbox",
            "read-only",
            *(arg for feature in DISABLED for arg in ("--disable", feature)),
            "--effort",
            "low",
            "--skip-git-repo-check",
            "-c",
            'forced_login_method="chatgpt"',
        ]
        if png is not None:
            # cli_home intentionally survives ExitUnconfirmed. The image must not.
            clip = attachments.enter_context(tempfile.NamedTemporaryFile(dir=folder, suffix=".png"))
            clip.write(png)
            clip.flush()
            args.extend(["--image", clip.name])
        args.extend(["--output-schema", str(schema_file), "-"])
        return run_cli(args, folder, env, prompt, cancel, done, None, validate=validate, timeout=60)


def candidate(line, step, limit):
    if line not in (f"return min(value + {step}, {limit})", f"return min({limit}, value + {step})"):
        raise LabError("模型代码与当前卡片不符，没有应用。")
    return COUNTER.replace("STEP = 1\n\n\n", "").replace("return value + STEP", line).encode("ascii")


class SpokenLab(Lab):
    exports = Path.home() / "Library" / "Application Support" / "CharADEs" / "commits"

    def _draft(self):
        super()._draft()
        self.step = self.limit = None
        self.listening = False
        self.transcript = self.bundle = ""
        self.proposed = None
        self.decoding = threading.Lock()

    def state(self):
        with self.lock:
            snapshot = super().state()
            del snapshot["slow"]
            return {
                **snapshot,
                "can_discard": not self.keep
                and not self.exit_unconfirmed
                and self.phase in ("PREVIEW_ALIGN", "CANCELLED", "FAILED"),
                "limit": self.limit,
                "listening": self.listening,
                "transcript": self.transcript,
                "bundle": self.bundle,
            }

    def _speech_version(self, revision):
        if (
            type(revision) is not int
            or revision != self.revision
            or not self.listening
            or self.phase != "AWAITING_APPROVAL"
        ):
            raise LabError("本次听写已过期。")

    def recognize(self, revision, pcm, decode):
        with self.lock:
            self._speech_version(revision)
            if not self.decoding.acquire(blocking=False):
                raise LabError("正在处理上一段语音。")
        try:
            try:
                text = decode(pcm)
                parsed = parse_request(text)
            except (OSError, RuntimeError, ValueError, TypeError):
                text, parsed = "", None
            with self.lock:
                self._speech_version(revision)
                self.listening = False
                self.revision += 1
                self.transcript = text
                if parsed:
                    self.step, self.limit = parsed
                else:
                    self.error = "没听清完整需求，请重说步长和上限。"
                return self.state()
        finally:
            self.decoding.release()

    def action(self, data):
        with self.lock:
            if (
                not isinstance(data, dict)
                or set(data) != {"action", "revision"}
                or type(data["revision"]) is not int
                or data["revision"] != self.revision
            ):
                raise LabError("请核对当前卡片版本。")
            action = data["action"]
            if action in ("listen", "cancel") and self.phase == "AWAITING_APPROVAL":
                if action == "cancel":
                    self._speech_version(data["revision"])
                elif self.decoding.locked():
                    raise LabError("上一段语音仍在处理，请稍后重说。")
                self.step = self.limit = None
                self.error = self.transcript = ""
                self.listening = action == "listen"
                self.revision += 1
                return self.state()
            if action == "revise" or (action == "approve" and self.step is None) or self.keep:
                raise LabError("当前没有可执行的操作。")
            return super().action(data)

    def _expected(self):
        if not self.proposed:
            raise LabError("尚未收到已核验的代码。")
        return self.proposed

    def _behavior(self):
        return f"""
n = reset()
assert n == 0
for i in range(1, 24):
    n = advance(n)
    assert n == min(i * {self.step}, {self.limit})
assert reset() == 0
"""

    def _execute(self):
        line, usage = generate(self.step, self.limit, self.cancel)
        with self.lock:
            self.usage = usage
        self._cancel_point()
        self.proposed = candidate(line, self.step, self.limit)
        self._check_task()
        target = self.task / "counter.py"
        if (
            target.is_symlink()
            or target.read_bytes() != COUNTER.encode()
            or self.git(self.task, "status", "--porcelain", "--ignored")
        ):
            raise LabError("任务工作区已变化，拒绝写入。")
        # Replace only the named entry. Never follow a link to another file on write.
        with tempfile.TemporaryDirectory(dir=self.root) as staging:
            staged = Path(staging) / "counter.py"
            staged.write_bytes(self.proposed)
            with self.lock:
                self._cancel_point()
                os.replace(staged, target)
                self._emit("file_changed", "已核对模型代码并更新 counter.py。")
        return usage

    def _subject(self):
        return f"feat: increment by {self.step} and cap the counter at {self.limit}-astra"

    def _export(self):
        self.exports.mkdir(parents=True, exist_ok=True)
        folder = Path(tempfile.mkdtemp(prefix="counter-", dir=self.exports))
        tmp = folder / "pending.bundle"
        dst = folder / "counter.bundle"
        self.git(self.task, "bundle", "create", str(tmp), "refs/heads/" + self.branch, "HEAD")
        self.git(self.task, "bundle", "verify", str(tmp))
        tmp.replace(dst)
        return str(dst)

    def _commit(self):
        super()._commit()
        if self.phase != "COMMITTED":
            # A post-commit check may have failed after Git advanced the branch.
            try:
                head = self.git(self.task, "rev-parse", "HEAD")
                if head == self.base:
                    return
                self.commit = head[:7]
            except (OSError, subprocess.SubprocessError):
                pass
            self.keep = True
            self.error = f"提交结果需人工核对，已保留本机仓库 {self.task}"
            self._emit("failed", self.error)
            return
        try:
            self.bundle = self._export()
        except (OSError, subprocess.SubprocessError):
            self.keep = True
            self.phase = "FAILED"
            self.error = f"已提交但未导出。请保留并核对本机仓库 {self.task}"
            self._emit("failed", self.error)
