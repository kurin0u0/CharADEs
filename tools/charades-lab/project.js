"use strict";

const $ = id => document.getElementById(id);
const token = document.querySelector('meta[name="lab-token"]').content;
const labels = {goal: "目标", scope: "范围", behavior: "行为", non_goals: "不改", acceptance: "验收"};
const titles = {
  IDLE: "想改点什么？", LISTENING: "说说你的想法。", TRANSCRIBED: "这是你刚才说的吗？",
  SPEC_DRAFTING: "正在整理需求…", AWAITING_APPROVAL: "核对这份 Spec。",
  EXECUTING: "在独立分支里编码…", STOPPING: "正在停止…",
  PREVIEW_ALIGN: "看看改得对不对。", COMMITTED: "已提交到任务分支。",
  CANCELLED: "已停止执行。", ROLLED_BACK: "本轮已丢弃。", FAILED: "本轮未完成。",
};
const notes = {
  IDLE: "说完先核对转写。生成 Spec 前不调用 Codex。",
  LISTENING: "只使用本机语音识别。隐藏页面会停止采集。",
  TRANSCRIBED: "生成 Spec 会把这段文字、文件名和上版卡片发给 Codex，消耗订阅额度。此时不发送源码。",
  SPEC_DRAFTING: "这一步只整理需求，不创建分支。",
  AWAITING_APPROVAL: "批准后将发送本版 Spec 和所选文件的完整源码给 Codex，消耗订阅额度。请确认文件中没有敏感内容。",
  EXECUTING: "只允许改已选文件。停止任务仍可能产生用量。",
  STOPPING: "正在等待进程退出。",
  PREVIEW_ALIGN: "已检查语法和 Git 差异，尚未验证业务行为。请逐行核对后再提交。丢弃会移除本轮工作区和分支。",
  COMMITTED: "已保留任务分支和工作区。源分支没有变化。",
  CANCELLED: "未提交。若有任务工作区，可检查现场后再丢弃。",
  ROLLED_BACK: "已清理本轮任务，源仓库保持原样。",
  FAILED: "请核对错误和任务状态。",
};

let state, warning = "", busy = false, offline = false, reading = 0;
let recorder, recording = false, pendingMic = false, seconds = 8;
let pollTimer, unlock = 0;

function entry(tag, text, cls = "") {
  const node = document.createElement(tag);
  node.className = cls;
  node.textContent = text;
  return node;
}

function showCard(s) {
  const card = s.spec || s.previous;
  $("card").textContent = s.spec ? "本版 Spec" : card ? "上版 Spec · 已失效" : "需求卡片";
  $("guide").hidden = !!card || s.phase !== "IDLE" && s.phase !== "TRANSCRIBED";
  $("question").hidden = !card?.question;
  $("question").textContent = card?.question || "";
  $("spec").replaceChildren();
  if (!card) return;
  for (const [key, label] of Object.entries(labels)) {
    const row = document.createElement("div");
    const detail = entry("dd", card[key] || "待补充");
    if (s.spec && s.previous && s.previous[key] !== card[key]) {
      row.className = "changed";
      detail.append(entry("small", "原来 · " + (s.previous[key] || "待补充")));
    }
    row.append(entry("dt", label), detail);
    $("spec").append(row);
  }
}

function showResult(s) {
  $("repository").hidden = !s.branch;
  $("branch").textContent = s.branch;
  $("worktree").textContent = s.worktree;
  $("sha").parentElement.hidden = !s.commit;
  $("sha").textContent = s.commit;
  $("changes").hidden = !s.diff;
  if ($("diff").dataset.version === String(s.revision)) return;
  $("diff").dataset.version = s.revision;
  let added = 0, removed = 0, hunk = false;
  $("diff").replaceChildren(...s.diff.replace(/\n$/, "").split("\n").map(line => {
    if (line.startsWith("@@")) hunk = true;
    if (hunk && line.startsWith("+")) { added++; return entry("span", line, "add"); }
    if (hunk && line.startsWith("-")) { removed++; return entry("span", line, "del"); }
    return entry("span", line || " ", hunk ? "" : "meta");
  }));
  $("stat").textContent = "+" + added + "  −" + removed;
}

function showJournal(s) {
  $("journal").hidden = !s.events.length;
  $("duration").textContent = (s.elapsed_ms / 1000).toFixed(1) + " s";
  $("events").replaceChildren(...s.events.map(e => entry("li", (e.ms / 1000).toFixed(1) + "秒 " + e.message)));
  $("usage").replaceChildren(...s.usage.map(({stage, elapsed_ms, tokens}) => {
    const task = stage === "SPEC_DRAFTING" ? "整理需求" : "编码";
    const amount = tokens ? "输入 " + tokens.input_tokens + " / 输出 " + tokens.output_tokens + " tokens"
      : "无用量回执";
    return entry("li", task + " · " + (elapsed_ms / 1000).toFixed(1) + " 秒 · " + amount);
  }));
}

function render() {
  const s = state;
  $("notice").hidden = !(s?.error || warning);
  $("message").textContent = warning || s?.error || "";
  $("refresh").hidden = !offline;
  if (!s) return;
  const allowed = id => s.actions.includes(id);
  const listening = s.phase === "LISTENING";
  const attention = s.spec?.question;
  $("workspace").hidden = false;
  $("title").textContent = attention ? "还需要你补充一点。" : titles[s.phase];
  $("revision").textContent = "V" + String(s.revision).padStart(2,"0");
  const step = s.phase === "COMMITTED" ? 4 : s.phase === "PREVIEW_ALIGN" ? 3 :
    ["EXECUTING","STOPPING","FAILED","CANCELLED","ROLLED_BACK"].includes(s.phase) ? 2 :
    ["SPEC_DRAFTING","AWAITING_APPROVAL"].includes(s.phase) ? 1 : 0;
  document.querySelectorAll(".path li").forEach((li,i) => {
    if (i === step) li.setAttribute("aria-current","step");
    else li.removeAttribute("aria-current");
  });
  $("repo").textContent = s.repo.split("/").at(-1);
  $("repo").title = s.repo;
  $("base").textContent = "HEAD " + s.base.slice(0,8);
  $("file").disabled = busy || offline || !allowed("select");
  $("file").value = s.file;
  $("policy").textContent = s.files.length
    ? "仅选可共享的源码。只改一份文件，不动源分支。"
    : "当前项目没有符合条件的 Python 或 JavaScript 源码。";
  $("clock").textContent = recording ? "还剩 " + seconds + " 秒" : "最长 8 秒";
  $("speech").classList.toggle("active", recording);
  const hint = !s.file ? "先选一个文件，再说想改什么。" :
    listening ? recording ? "正在听…" : busy ? "正在本机识别…" : recorder ? "等待麦克风权限…" : "请取消未结束的录音。"
    : "点击按钮开始口述，声音只留在本机。";
  $("heard").textContent = s.transcript || hint;
  $("heard").classList.toggle("hint", !s.transcript);
  $("listen-label").textContent = s.spec ? "口述修订" : s.transcript ? "重新说" : "开始口述";
  $("progress").hidden = !["EXECUTING","SPEC_DRAFTING","STOPPING"].includes(s.phase);
  $("progress").textContent = s.events.at(-1)?.message || "";
  showCard(s);
  showJournal(s);
  showResult(s);
  const blocked = ["FAILED","CANCELLED"].includes(s.phase) && !s.actions.length;
  $("note").textContent = blocked ? "请保留现场，手动检查进程和任务目录。" :
    attention ? "点“口述修订”补充以上信息，重新生成后再确认。" : notes[s.phase];
  $("reset").textContent = allowed("select") ? "清空重来" : "开始下一轮";
  $("reset").classList.toggle("solo", !allowed("draft") && !allowed("approve"));
  for (const id of ["listen","cancel","finish","draft","approve","stop","commit","discard","reset"]) {
    const show = id === "finish" ? recording : allowed(id) && (id !== "reset" ||
      s.phase !== "IDLE" || !!s.previous);
    $(id).hidden = !show;
    const protect = ["draft","approve","commit","discard","reset"].includes(id);
    $(id).disabled = busy || offline || (protect && performance.now() < unlock);
  }
}

function accept(next) {
  if (!state) {
    $("journal").open = !matchMedia("(max-width: 800px)").matches;
    const first = new Option(next.files.length ? "选择已跟踪的源码…" : "没有可用的源文件", "");
    first.disabled = true;
    $("file").replaceChildren(first, ...next.files.map(name => new Option(name, name)));
  }
  if (state?.revision !== next.revision) {
    unlock = performance.now() + 650;
    setTimeout(render, 670);
  }
  state = next;
  offline = false;
  render();
}

class Conflict extends Error {}

async function request(path, options = {}) {
  const res = await fetch(path, {...options, headers: {"X-Lab-Token": token, ...options.headers}});
  const obj = await res.json();
  if (res.status === 409) throw new Conflict(obj.error);
  if (!res.ok) throw new Error();
  return obj;
}

function poll() {
  clearTimeout(pollTimer);
  if (!busy && !offline && (state?.decoding ||
      ["SPEC_DRAFTING","EXECUTING","STOPPING"].includes(state?.phase))) {
    pollTimer = setTimeout(refresh, 350);
  }
}

async function refresh() {
  const id = ++reading;
  try {
    const value = await request("/state");
    if (id === reading) accept(value);
  } catch {
    if (id !== reading) return;
    offline = true;
    warning = "无法读取状态，请检查本机服务。";
    render();
  }
  if (id === reading) poll();
}

async function write(action, extra = {}) {
  if (busy || offline) return false;
  busy = true;
  warning = "";
  ++reading;
  clearTimeout(pollTimer);
  render();
  try {
    const revision = state.revision;
    const value = action === "speech"
      ? await request("/speech", {method: "POST", body: extra,
        headers: {"Content-Type": "application/octet-stream", "X-Lab-Revision": String(revision)}})
      : await request("/action", {method: "POST", body: JSON.stringify({action,revision,...extra}),
        headers: {"Content-Type": "application/json"}});
    accept(value);
    return true;
  } catch (error) {
    warning = error instanceof Conflict ? error.message : "未收到操作回执，已尝试重读状态。请核对后再操作。";
    await refresh();
    return false;
  } finally {
    busy = false;
    render();
    poll();
  }
}

async function cancel(message) {
  recorder = null;
  recording = false;
  if (await write("cancel") && message) {
    warning = message;
    render();
  }
}

$("listen").onclick = async () => {
  if (busy || recorder || pendingMic || document.hidden) return;
  pendingMic = true;
  if (!await write("listen")) { pendingMic = false; return; }
  if (!pendingMic || document.hidden) return cancel("");
  pendingMic = false;
  seconds = 8;
  recorder = recordSpeech({
    onReady() { recording = true; render(); },
    onTick(n) { seconds = n; render(); },
    onAudio(pcm) { recorder = null; recording = false; write("speech",pcm); },
    onCancel: cancel,
  });
  render();
};
document.addEventListener("visibilitychange", () => { if (document.hidden) pendingMic = false; });
window.addEventListener("pagehide", () => { pendingMic = false; });
$("cancel").onclick = () => recorder ? recorder.cancel() : cancel("");
$("finish").onclick = () => recorder?.finish();
$("file").onchange = () => write("select", {file: $("file").value});
$("refresh").onclick = () => { warning = ""; refresh(); };
for (const id of ["draft","approve","stop","discard","commit","reset"]) {
  $(id).onclick = () => write(id);
}
refresh();
