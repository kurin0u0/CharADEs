"use strict";

const el = id => document.getElementById(id);
const token = document.querySelector('meta[name="lab-token"]').content;
const titles = {
  AWAITING_APPROVAL: "说说你想怎么改。",
  EXECUTING: "Codex 正在改计数器…",
  STOPPING: "正在停止…",
  PREVIEW_ALIGN: "试试新的计数器。",
  COMMITTED: "已提交到本地分支。",
  CANCELLED: "执行已停止。",
  FAILED: "本轮未完成。",
  ROLLED_BACK: "本轮已丢弃。",
};
let state, take, busy = false, offline = false, warning = "";
let timer, reading = 0, protectedUntil = 0;

function render() {
  const s = state;
  el("notice").hidden = !(warning || s?.error);
  el("message").textContent = warning || s?.error || "";
  el("refresh").hidden = !offline;
  if (!s) return;

  const draft = s.phase === "AWAITING_APPROVAL";
  const active = ["EXECUTING", "STOPPING"].includes(s.phase);
  const preview = s.phase === "PREVIEW_ALIGN";
  const ready = preview || s.phase === "COMMITTED";
  const valid = s.step !== null;
  const recording = take?.recording;
  const stage = draft ? 0 : active ? 1 : preview ? 2 : 3;
  document.querySelectorAll(".path li").forEach((item, index) => {
    if (index === stage) item.setAttribute("aria-current", "step");
    else item.removeAttribute("aria-current");
  });
  el("workspace").hidden = false;
  el("title").textContent = draft && valid ? "确认一下，我听对了吗？" : titles[s.phase];
  el("card").textContent = draft && !valid ? "口述需求" : preview ? "核对变更" : "需求卡片";
  el("revision").textContent = "V" + String(s.revision).padStart(2, "0");
  el("version").textContent = ready ? "新版本 · 上限 " + s.limit : "原版本 · 无上限";
  el("increment").textContent = "+" + (ready ? s.step : 1);
  el("example").hidden = valid;
  el("heard").textContent = s.transcript ? "识别结果 · " + s.transcript : "";
  el("spec").hidden = !valid;
  if (valid) {
    el("target").textContent = "每次 +" + s.step + "，上限 " + s.limit;
    const series = [0];
    while (series.at(-1) < s.limit) series.push(Math.min(s.limit, series.at(-1) + s.step));
    el("sequence").textContent = [...series, s.limit].join(" → ");
  }
  el("journal").hidden = draft;
  el("duration").textContent = (s.elapsed_ms / 1000).toFixed(1) + " 秒";
  el("events").replaceChildren(...s.events.map(e => {
    const li = document.createElement("li");
    li.textContent = e.message;
    li.dataset.event = e.type;
    return li;
  }));
  el("usage").textContent = s.usage
    ? "Tokens · 输入 " + s.usage.input_tokens + " / 输出 " + s.usage.output_tokens
    : "尚无用量回执，实际用量未知。";
  el("changes").hidden = !s.diff;
  el("diff").replaceChildren(...s.diff.split("\n").map(line => {
    const span = document.createElement("span");
    const header = /^(\+\+\+ |--- )/.test(line);
    span.className = header ? "meta" : line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : "meta";
    span.textContent = line;
    return span;
  }));
  el("repository").hidden = !s.branch;
  el("branch").textContent = s.branch;
  el("bundle").parentElement.hidden = !s.bundle;
  el("bundle").textContent = s.commit + " · " + s.bundle;
  const notes = {
    EXECUTING: "仅本次授权有效。停止后仍可能产生用量。",
    STOPPING: "正在等待进程退出。",
    PREVIEW_ALIGN: "已通过本机验证。试点计数器，再核对 Diff 和分支。提交将保存为本机 Git bundle。",
    COMMITTED: "已验证 Git bundle。退出后仍可从上方路径恢复。",
    ROLLED_BACK: "临时任务已清理。",
  };
  let note = notes[s.phase] || (s.can_discard ? "可以丢弃临时任务。" : "请保留现场，人工核对。");
  if (draft) {
    note = valid ? "调用真实 Codex 会消耗订阅额度。只发送固定任务和两个数值。"
      : "点击后才会使用麦克风。语音在本机识别，不保存录音。";
    if (s.listening) note = !take ? "请取消未结束的听写，再重新开始。"
      : recording ? "正在听 · 还剩 " + take.seconds + " 秒"
      : busy ? "正在本机识别…" : "等待麦克风权限…";
  }
  el("note").textContent = note;
  el("listen").classList.toggle("primary", !valid);
  el("listen").lastChild.textContent = valid ? "重说" : "开始口述";
  const allowed = {
    listen: draft && !s.listening, finish: recording, cancel: s.listening && !busy,
    approve: draft && valid, stop: s.phase === "EXECUTING",
    discard: s.can_discard, commit: preview, reset: ["COMMITTED", "ROLLED_BACK"].includes(s.phase),
  };
  for (const [id, visible] of Object.entries(allowed)) {
    el(id).hidden = !visible;
    el(id).disabled = busy || offline || (["approve", "commit", "discard"].includes(id)
      && performance.now() < protectedUntil);
  }
}

function update(next) {
  if (state?.phase !== next.phase || state?.revision !== next.revision) {
    el("value").textContent = "0";
    // Keep a second click on “说完了” or “停止执行” from approving a new decision.
    protectedUntil = performance.now() + 650;
    setTimeout(render, 660);
  }
  state = next;
  offline = false;
  render();
}

class Conflict extends Error {}

async function request(path, options = {}) {
  const res = await fetch(path, {...options, headers: {"X-Lab-Token": token, ...options.headers}});
  const value = await res.json();
  if (res.status === 409 && typeof value.error === "string") throw new Conflict(value.error);
  if (!res.ok) throw new Error();
  return value;
}

function poll() {
  clearTimeout(timer);
  if (!busy && !offline && ["EXECUTING", "STOPPING"].includes(state?.phase)) {
    timer = setTimeout(refresh, 350);
  }
}

async function refresh() {
  const id = ++reading;
  try {
    const next = await request("/state");
    if (id === reading) update(next);
  } catch {
    if (id !== reading) return;
    warning = "无法读取状态，请检查本机服务。";
    offline = true;
    render();
  }
  if (id === reading) poll();
}

async function write(action, pcm) {
  if (busy || offline) return false;
  busy = true;
  warning = "";
  ++reading;
  clearTimeout(timer);
  render();
  try {
    const next = pcm
      ? await request("/speech", {method: "POST", body: pcm, headers: {
        "Content-Type": "application/octet-stream", "X-Lab-Revision": String(state.revision),
      }})
      : await request("/action", {method: "POST", body: JSON.stringify({action, revision: state.revision}),
        headers: {"Content-Type": "application/json"}});
    update(next);
    return true;
  } catch (error) {
    warning = error instanceof Conflict ? error.message : "未确认本次操作，已尝试读取最新状态。请核对后再操作。";
    await refresh();
    return false;
  } finally {
    busy = false;
    render();
    poll();
  }
}

function release(t) {
  clearTimeout(t.timeout);
  clearInterval(t.tick);
  if (t.node) {
    t.node.port.onmessage = null;
    t.node.port.close();
    t.node.disconnect();
  }
  t.stream?.getTracks().forEach(track => track.stop());
  if (t.ctx && t.ctx.state !== "closed") t.ctx.close().catch(() => {});
  t.recording = false;
}

async function cancel(message = "") {
  if (take) release(take);
  take = null;
  if (state?.listening && !busy && await write("cancel")) {
    warning = message;
    render();
  }
}

async function finish(t) {
  if (take !== t || !t?.recording) return;
  if (!t.bytes || document.hidden) return cancel("没有可用音频，请重说。");
  release(t);
  await write("speech", t.data.buffer.slice(0, t.bytes));
  take = null;
  render();
}

async function listen() {
  if (busy || take || document.hidden) return;
  const t = take = {seconds: 8, bytes: 0, data: new DataView(new ArrayBuffer(256000))};
  if (!await write("listen")) {
    take = null;
    render();
    return;
  }
  if (take !== t || document.hidden) return cancel();
  try {
    const ctx = t.ctx = new AudioContext({sampleRate: 16000});
    if (ctx.sampleRate !== 16000) throw Error();
    await ctx.resume();
    await ctx.audioWorklet.addModule("/mic.js");
    if (take !== t) return;
    const stream = await navigator.mediaDevices.getUserMedia({audio: {channelCount: 1}, video: false});
    if (take !== t) {
      stream.getTracks().forEach(track => track.stop());
      return;
    }
    t.stream = stream;
    if (document.hidden || !stream.active) return cancel();
    const lost = () => {
      if (take === t && t.recording) cancel("麦克风中断，请重说。");
    };
    stream.getAudioTracks()[0].onended = lost;
    const node = t.node = new AudioWorkletNode(ctx, "mono-input");
    node.onprocessorerror = lost;
    node.port.onmessage = ({data}) => {
      if (take !== t || !t.recording) return;
      for (const x of data) {
        t.data.setInt16(t.bytes, Math.max(-32768, Math.min(32767, x * 32768)), true);
        t.bytes += 2;
        if (t.bytes === t.data.byteLength) return finish(t);
      }
    };
    ctx.createMediaStreamSource(stream).connect(node).connect(ctx.destination);
    t.recording = true;
    t.tick = setInterval(() => {
      t.seconds = Math.max(0, t.seconds - 1);
      render();
    }, 1000);
    t.timeout = setTimeout(() => finish(t), 8000);
    render();
  } catch {
    if (take === t) await cancel("无法使用麦克风，请检查权限并用桌面版 Chrome 重试。");
  }
}

el("increment").onclick = () => {
  const n = Number(el("value").textContent);
  const ready = ["PREVIEW_ALIGN", "COMMITTED"].includes(state.phase);
  el("value").textContent = String(ready ? Math.min(n + state.step, state.limit) : n + 1);
};
el("zero").onclick = () => { el("value").textContent = "0"; };
el("listen").onclick = listen;
el("finish").onclick = () => finish(take);
el("cancel").onclick = () => cancel();
el("refresh").onclick = () => { warning = ""; refresh(); };
for (const id of ["approve", "stop", "discard", "commit", "reset"]) {
  el(id).onclick = () => write(id);
}
function leave() {
  if (take && !take.recording && busy) {
    take = null; // Pending listen will cancel. A finished take has already released its devices.
  } else if (take) cancel();
}
document.addEventListener("visibilitychange", () => { if (document.hidden) leave(); });
window.addEventListener("pagehide", leave);
refresh();
