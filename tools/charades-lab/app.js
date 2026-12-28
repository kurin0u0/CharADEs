"use strict";

const byId = id => document.getElementById(id);
const steps = Array.from(document.querySelectorAll("[data-step]"));
const controls = Array.from(document.querySelectorAll("[data-action]"));
const request = byId("request");
const phases = {
  AWAITING_APPROVAL: [0, "每次点击，加多少？", "当前版本", "确认后才会创建 worktree 并运行 Codex。", ["approve"]],
  EXECUTING: [1, "正在修改计数器…", "原始版本", "运行期间仍可试用左侧原始版本。", ["stop"]],
  STOPPING: [1, "正在停止任务…", "原始版本", "正在确认进程退出，保留当前改动。", []],
  CANCELLED: [3, "任务已停止", "原始版本", "停止后只能检查或丢弃，不能提交。", ["discard"]],
  PREVIEW_ALIGN: [2, "试一试新的步长", "交互预览", "检查 Diff 和预览，满意后再提交。", ["commit", "discard"]],
  COMMITTED: [3, "已提交到临时分支", "已提交版本", "本次提交只保留在临时样例中，未合并。", ["reset"]],
  ROLLED_BACK: [3, "已丢弃本次改动", "原始版本", "本轮实验已结束，计数器恢复原步长。", ["reset"]],
  FAILED: [1, "这次运行未完成", "原始版本", "运行未完成，请丢弃本次改动。", ["discard"]],
};
let state, count = 0, busy = false, offline = false, poll, unlock;
let lockedUntil = 0, recognizer = null;

function previewFor(phase) {
  return ["PREVIEW_ALIGN", "COMMITTED"].includes(phase);
}
function preview() { return previewFor(state?.phase); }
function updateCount(n) {
  count = n;
  byId("value").value = String(n);
  byId("value").classList.toggle("long", n > 9999);
}
byId("increment").onclick = () => updateCount(count + (preview() ? state.step : 1));
byId("zero").onclick = () => updateCount(0);

function syncControls() {
  const locked = offline || busy || !state || Date.now() < lockedUntil;
  if (byId("voice")) byId("voice").disabled = locked;
  const disabled = locked || Boolean(recognizer);
  const pending = Boolean(request.value.trim());
  for (const button of controls) {
    button.disabled = disabled || button.hidden || (button.dataset.action === "approve" && pending);
  }
  steps.forEach(button => button.disabled = disabled);
  byId("slow").disabled = disabled || pending;
  request.readOnly = disabled;
  byId("phrase").querySelector("button").disabled = disabled || !pending;
  byId("refresh").disabled = busy;
}

function showDiff(diff) {
  const lines = diff.trimEnd().split("\n");
  byId("diff").replaceChildren(...lines.map(line => {
    const row = document.createElement("span");
    row.textContent = line || " ";
    if (/^(diff |index |--- |\+\+\+ |@@)/.test(line)) row.className = "meta";
    else if (line.startsWith("+")) row.className = "add";
    else if (line.startsWith("-")) row.className = "del";
    return row;
  }));
}

function render(next) {
  const {phase, revision, step, elapsed_ms, events, diff, error} = next;
  const [stage, title, version, note, actions] = phases[phase];
  if (state?.phase !== phase) {
    updateCount(0);
    if (state) {
      // An arriving response must not turn a double click into a new action.
      lockedUntil = Date.now() + (phase === "EXECUTING" ? 230 : 450);
      clearTimeout(unlock);
      unlock = setTimeout(syncControls, 610);
    }
  }
  const partial = phase === "CANCELLED" && Boolean(diff);
  const reviewing = previewFor(phase) || partial;
  const latest = events.at(-1);
  if (state && (state.revision !== revision || state.phase !== phase ||
      state.events.at(-1)?.seq !== latest?.seq)) {
    if (latest && !["draft", "stopping"].includes(latest.type)) window.localProgress?.say(latest.message);
    if (phase === "STOPPING" || phase === "AWAITING_APPROVAL") window.localProgress?.silence();
  }
  state = next;
  const editing = phase === "AWAITING_APPROVAL";
  byId("title").textContent = title;
  document.querySelector(".path").hidden = false;
  document.querySelectorAll(".path li").forEach((item, i) => {
    if (stage === i) item.setAttribute("aria-current", "step");
    else item.removeAttribute("aria-current");
  });
  byId("workspace").hidden = false;
  byId("version").textContent = version;
  byId("increment").textContent = "+" + (preview() ? step : 1);
  byId("editor").hidden = !editing;
  byId("speed").hidden = !editing;
  byId("slow").checked = next.slow;
  byId("usage").textContent = next.usage
    ? "模拟 Token · 输入 " + next.usage.input_tokens + "，输出 " + next.usage.output_tokens
    : "模拟 Token · 暂无用量回执";
  steps.forEach(button => button.setAttribute("aria-pressed", String(Number(button.dataset.step) === step)));
  byId("journal").hidden = editing;
  byId("events").replaceChildren(...events.map(event => {
    const li = document.createElement("li");
    li.textContent = event.message;
    li.dataset.event = event.type;
    return li;
  }));
  byId("duration").textContent = (elapsed_ms / 1000).toFixed(2) + " s";
  byId("revision").textContent = "SPEC / " + String(revision).padStart(2, "0");
  byId("sheet-title").textContent = partial ? "停止时的 Diff" : reviewing ? "Git Diff" : "Spec";
  byId("target").textContent = "+" + step;
  const sequence = "0 → " + step + " → " + 2 * step + " → 0";
  byId("sequence").textContent = sequence;
  byId("spec").hidden = reviewing;
  byId("review").hidden = !reviewing;
  if (reviewing) {
    byId("result").textContent = "+1 → +" + step;
    byId("check").textContent = partial ? "任务已中断，尚未通过完整验收。" : "连续点击两次，再重置，预期为 " + sequence;
    byId("diff").hidden = !diff;
    if (diff) showDiff(diff);
  }
  byId("base").textContent = next.base;
  for (const name of ["branch", "commit"]) {
    byId(name + "-line").hidden = !next[name];
    byId(name).textContent = next[name];
  }
  byId("note").textContent = error || (phase === "EXECUTING" && next.slow
    ? "慢任务正在等待回执。可随时停止，查看已写入的改动。" : note);
  for (const button of controls) button.hidden = !actions.includes(button.dataset.action);
}

function notice(text) {
  byId("notice").hidden = !text;
  byId("message").textContent = text;
  byId("refresh").hidden = !offline;
}

async function readState() {
  const response = await fetch("/state", {cache: "no-store", signal: AbortSignal.timeout(8000)});
  if (!response.ok) throw new Error("读取状态失败");
  render(await response.json());
  offline = false;
}

async function exchange(action, step, slow) {
  if (busy || (action && (offline || Date.now() < lockedUntil))) return;
  clearTimeout(poll);
  busy = true;
  syncControls();
  let warning = "";
  try {
    if (action) {
      const response = await fetch("/action", {
        method: "POST",
        headers: {"Content-Type": "application/json", "X-Lab-Token": document.querySelector('meta[name="lab-token"]').content},
        body: JSON.stringify({action, revision: state.revision, step, slow}),
        signal: AbortSignal.timeout(30000),
      });
      const result = await response.json();
      if (response.ok) {
        render(result);
        request.value = "";
        byId("suggestion").hidden = true;
      } else {
        warning = result.error || "请求未生效，请检查当前状态。";
        await readState();
      }
    } else await readState();
  } catch {
    offline = true;
    warning = "连接中断，请重新读取本机状态。";
    if (action) {
      // The server may have acted even when the response is lost. Never replay a POST.
      try {
        await readState();
        warning = "未收到操作回执，已重新读取状态，请核对。";
      } catch { /* retain the reconnect button */ }
    }
  } finally {
    busy = false;
    notice(warning);
    syncControls();
    if (["EXECUTING", "STOPPING"].includes(state?.phase)) {
      poll = setTimeout(() => exchange(), offline ? 2000 : 220);
    }
  }
}

function revise(step) {
  if (state?.phase !== "AWAITING_APPROVAL") return;
  if (step !== state.step) return exchange("revise", step);
  request.value = "";
  byId("suggestion").hidden = true;
  syncControls();
}

for (const button of controls) {
  button.onclick = () => {
    if (!button.hidden && !button.disabled) exchange(button.dataset.action);
  };
}
byId("slow").onchange = () => exchange("revise", state.step, byId("slow").checked);
for (const button of steps) button.onclick = () => revise(Number(button.dataset.step));
request.oninput = () => {
  byId("suggestion").hidden = true;
  syncControls();
};
byId("phrase").onsubmit = event => {
  event.preventDefault();
  if (busy || offline || !request.value.trim()) return;
  const text = request.value.normalize("NFKC").replace(/\s/g, "").replace(/[。.!！]$/, "");
  const match = /^(?:请)?(?:把)?(?:计数器)?(?:每次(?:点击)?(?:都)?(?:增加|加上|加|\+)|步长(?:设为|改为|改成|调到|为)|改成|加|\+)?(2|5|10|二|两|五|十)$/.exec(text);
  if (!match) {
    byId("suggestion").textContent = "没能确定步长。请说「每次加五」，或选 2、5、10 中的一个。";
    byId("suggestion").hidden = false;
    return;
  }
  revise(({二: 2, 两: 2, 五: 5, 十: 10})[match[1]] || Number(match[1]));
};
byId("refresh").onclick = () => exchange();
exchange();

// Never start a cloud recognizer or install a language pack. Speech can only revise the draft.
async function offerLocalVoice() {
  const Speech = window.SpeechRecognition ?? window.webkitSpeechRecognition;
  if (!Speech?.available || !("processLocally" in Speech.prototype)) return;
  const options = {langs: ["zh-CN"], processLocally: true};
  if (await Speech.available(options) !== "available") return;
  const button = document.createElement("button");
  button.id = "voice";
  button.type = "button";
  button.textContent = "本机语音选步长";
  button.title = "仅在本地识别中文，不会自动批准";
  byId("editor").querySelector(".editor-head span").replaceWith(button);
  function done(hint) {
    if (!recognizer) return;
    const previous = recognizer;
    recognizer = null;
    clearTimeout(previous.limit);
    previous.abort();
    button.textContent = "本机语音选步长";
    if (hint) {
      byId("suggestion").textContent = hint;
      byId("suggestion").hidden = false;
    }
    syncControls();
  }
  button.onclick = () => {
    if (recognizer) return done("听写已取消。");
    if (state?.phase !== "AWAITING_APPROVAL" || busy || offline) return;
    window.localProgress?.silence();
    window.localProgress?.stopBarge();
    const r = new Speech();
    r.lang = "zh-CN";
    r.processLocally = true;
    if (r.processLocally !== true) return;
    r.continuous = false;
    r.interimResults = false;
    r.onresult = e => {
      if (recognizer !== r || !e.results[0]?.isFinal) return;
      const phrase = e.results[0][0].transcript;
      done();
      request.value = phrase;
      syncControls();
      byId("phrase").requestSubmit();
    };
    r.onerror = () => { if (recognizer === r) done("本机听写不可用，请选择步长或输入短句。"); };
    r.onend = () => { if (recognizer === r) done("未收到清晰的短句，Spec 未改变。"); };
    recognizer = r;
    syncControls();
    button.textContent = "正在听 · 取消";
    r.limit = setTimeout(() => done("已停止听写。"), 12000);
    try { r.start(); } catch { done("本机听写无法启动。"); }
  };
  window.addEventListener("pagehide", () => done());
  document.addEventListener("visibilitychange", () => { if (document.hidden) done(); });
  byId("media-open")?.addEventListener("click", () => done());
  syncControls();
}
offerLocalVoice().catch(() => {});
