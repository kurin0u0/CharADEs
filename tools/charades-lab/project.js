"use strict";

const $ = id => document.getElementById(id);
const token = document.querySelector('meta[name="lab-token"]').content;
const labels = {goal: "目标", scope: "范围", behavior: "行为", non_goals: "不改", acceptance: "验收"};
const titles = {
  IDLE: "想改点什么？", LISTENING: "说说你的想法。", TRANSCRIBED: "这是你刚才说的吗？",
  SPEC_DRAFTING: "正在整理需求…", AWAITING_APPROVAL: "核对这份 Spec。",
  AWAITING_RUN: "检查候选代码。", RUNNING_PREVIEW: "正在准备联调预览…",
  EXECUTING: "在独立分支里编码…", STOPPING: "正在停止…",
  PREVIEW_ALIGN: "看看改得对不对。", COMMITTED: "已提交到任务分支。",
  CANCELLED: "已停止执行。", ROLLED_BACK: "本轮已丢弃。", FAILED: "本轮未完成。",
};
const notes = {
  IDLE: "说完先核对转写。生成 Spec 前不调用 Codex。",
  LISTENING: "只使用本机语音识别。隐藏页面会停止采集。",
  TRANSCRIBED: "生成 Spec 会把这段转写、所选文件名和已有草稿发给 Codex，消耗订阅额度。此时不发送源码。",
  SPEC_DRAFTING: "这一步只整理需求，不创建分支。",
  AWAITING_APPROVAL: "批准后将发送本版 Spec 和全部所选文件的当前完整源码给 Codex，消耗订阅额度。请确认文件中没有敏感内容。",
  AWAITING_RUN: "请核对每份改动和完整 API。Node API、依赖与加载的配置以当前用户权限执行，可访问本机文件和网络。浏览器会运行前端改动。仅批准无外部副作用的本机测试代码。",
  RUNNING_PREVIEW: "正在本机验证并启动预览，本步骤不调用模型。",
  EXECUTING: "只允许改已选文件。停止任务仍可能产生用量。",
  STOPPING: "正在等待进程退出。",
  PREVIEW_ALIGN: "请核对累计 Diff。可以继续口述，或把所有改动一次提交到本地分支。丢弃会移除整个任务的工作区和分支。",
  COMMITTED: "已保留任务分支和工作区。源分支没有变化。",
  CANCELLED: "未提交。若有任务工作区，可检查现场后再丢弃。",
  ROLLED_BACK: "已清理本轮任务，源仓库保持原样。",
  FAILED: "请核对错误和任务状态。",
};
const feedbackNote = "生成 Spec 会把转写、文件名和当前草稿发给 Codex，还会发送上次批准的 Spec、预览轮次、入口名和累计 Diff。消耗订阅额度，纯文字模式不发送画面。";
const trustNote = "请只使用可信项目。批准后，本机浏览器会执行项目和修改后的 JavaScript。引用的未选模块也会在本机加载，不会发给模型。";
const trustMessage = s => s.api_entry ?
  "仅限已审查的本机测试项目。Node API、依赖与加载的配置能访问本机文件和网络。每轮先批准生成候选，再核对代码并批准运行。"
  : s.stack ?
  "只批准可信项目。Vite 配置、npm 包和 Node API 以当前用户权限运行，能访问本机文件和网络。浏览器会执行前端改动。请使用无真实数据的本地服务。"
  : trustNote;
const workingPhases = new Set(["EXECUTING","SPEC_DRAFTING","RUNNING_PREVIEW","STOPPING"]);
const protectedActions = new Set(["locate","clarify","local_spec","run","undo","note","reject","finish","draft","approve","resume","commit","discard","reset"]);

let state, warning = "", busy = false, offline = false, reading = 0;
let recorder, recording = false, pendingMic = false, seconds = 8;
let pollTimer, unlock = 0;
let replacing = false, lastDiff = "";
let receipt = null;
let previewLaunch = null;
let previewStop = null;
let executionStop = null;
const visual = setupVisual({
  onChange(message) {
    warning = message;
    if (!visual.active) protectActions();
    render();
    poll();
  },
  send: crop => write("visual", crop),
});
// Only a freshly mounted preview can establish which revision is on screen.
// A hot update or undo can reuse both the URL and the iteration number.
const mounts = new WeakMap();
function recallMount(frame, s) {
  const mounted = mounts.get(frame);
  return mounted?.loads === 1 && (!s.recall_trial || mounted.ready) && mounted.revision === s.revision &&
    mounted.iteration === s.iteration && mounted.branch === s.branch &&
    frame.src === s.dev_url && mounted.address === frame.src;
}
function canOpenRecall() {
  return previewReady(state) && performance.now() >= unlock && !replacing &&
    !realtime.active && !visual.active && !dialogue.active && !pendingMic && !recorder;
}
function remount() {
  if (!canOpenRecall()) return;
  $("live")?.remove();
  showLive(state);
  renderVoiceControls();
}
const realtime = setupRealtime({token, request, render:renderVoiceControls, write, poll,
  recallMount, canOpenRecall, remount});
const dialogue = setupDialogue({
  request, render,
  acceptTurn(next) {
    ++reading;
    accept(next);
    poll();
  },
  recover() {
    offline = true;
    render();
    refresh();
  },
});

function protectActions() {
  unlock = performance.now() + 650;
  setTimeout(render, 670);
}

function entry(tag, text, cls = "") {
  const node = document.createElement(tag);
  node.className = cls;
  node.textContent = text;
  return node;
}

function showSelection(s) {
  const files = s.selected;
  const reserveApi = s.api_entry && files.length === 3 && !files.includes(s.api_entry);
  const hasPage = files.some(path => path.endsWith(".html"));
  const locked = !s.actions.includes("select");
  const picker = $("file");
  picker.hidden = locked;
  picker.disabled = busy || offline || locked || files.length >= 4 || !s.files.length;
  picker.value = "";
  picker.options[0].text = !s.files.length ? "没有可用的源文件" : files.length >= 4 ? "已选满 4 份文件" :
    replacing ? "选择一份文件替换当前文件…" : files.length ? "添加文件…" : "选择已跟踪的源码…";
  for (const option of picker.options) {
    option.disabled = !option.value || files.includes(option.value) ||
      (reserveApi && option.value !== s.api_entry) ||
      (!replacing && hasPage && option.value.endsWith(".html"));
  }
  $("count").textContent = files.length + " / 4";
  $("selection").replaceChildren(...files.map(path => {
    const item = document.createElement("li");
    item.append(entry("code", path));
    if (!locked && s.files.length > 1) {
      const button = entry("button", files.length > 1 ? "移除" : replacing ? "取消更换" : "更换");
      button.setAttribute("aria-label", button.textContent + " " + path);
      button.disabled = busy || offline;
      button.onclick = () => {
        if (files.length > 1) return write("select", {files: files.filter(name => name !== path)});
        replacing = !replacing;
        render();
        picker.focus();
      };
      item.append(button);
    }
    return item;
  }));
  const scope = s.api_entry ? "请选择 1–3 份前端源码和后端入口 " + s.api_entry + "。仅选可分享的源码。" :
    s.vite ? "仅选可共享的 src 源码，支持 JS、JSX、TS、TSX 和 CSS。" :
    "仅选可共享的源码，最多一份 HTML。" + (hasPage ? "可一同选择本地 CSS。" : "未选 HTML 时只显示 Diff。");
  $("policy").textContent = !s.files.length ?
    (s.vite ? "应用的 src 目录没有可选的源文件。" : "没有可选的 HTML、CSS、Python 或 JavaScript 文件。") :
    locked ? "本次任务的文件范围已固定。" :
    s.hands_free && !files.length ? "可手选，或保持空白，勾选语音确认后直接口述需求。" :
    scope + (s.previous || s.spec || s.transcript ? "改选会清空转写和草稿。" : "");
  const location = $("location"), choosing = !files.length;
  const matches = choosing ? s.location?.candidates : s.location?.reasons;
  location.hidden = !s.hands_free || !matches?.length;
  location.querySelector("strong").textContent = choosing ? "请说要修改第几个文件" : "为什么选这些文件";
  location.querySelector("ol").replaceChildren(...(matches || []).map(({file, reason}) => {
    const row = document.createElement("li");
    row.append(entry("code", file), entry("small", reason));
    return row;
  }));
}

function showCard(s) {
  const card = s.spec || s.previous;
  $("card").textContent = s.spec ? "本版 Spec" : card ? "修订参考" : "需求卡片";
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

// Only the separate loopback origin supplied by this session can run scripts.
function liveAddress(s) {
  if (!s.vite || !Number.isSafeInteger(s.iteration) || s.iteration <= 0 || s.dev_pending || typeof s.dev_url !== "string") return "";
  const match = /^http:\/\/127\.0\.0\.1:([1-9]\d{0,4})\/[a-f0-9]{32}\/$/.exec(s.dev_url);
  if (!match || Number(match[1]) > 65535) return "";
  const url = new URL(s.dev_url);
  return url.port !== location.port && url.origin !== location.origin && url.href === s.dev_url ? url.href : "";
}

function previewReady(s) {
  return !offline && !busy && !receipt && s.phase === "PREVIEW_ALIGN" &&
    !!liveAddress(s) && $("live")?.src === s.dev_url;
}

function validCommit(s) {
  return s.phase === "COMMITTED" && Number.isSafeInteger(s.revision) && s.revision > 0 &&
    Number.isSafeInteger(s.iteration) && s.iteration > 0 &&
    typeof s.branch === "string" && !!s.branch && typeof s.worktree === "string" && !!s.worktree &&
    !s.dev_url && !s.dev_pending && !s.error && !s.actions.includes("commit") &&
    typeof s.commit === "string" && /^(?:[a-f0-9]{40}|[a-f0-9]{64})$/.test(s.commit) && !/^0+$/.test(s.commit);
}

function delivery(kind, title = "", detail = "") {
  const panel = $("delivery");
  panel.hidden = !kind;
  panel.dataset.state = kind;
  // Ignore unchanged renders from voice activity and polling.
  if ($("deliveryTitle").textContent !== title) $("deliveryTitle").textContent = title;
  if ($("deliveryDetail").textContent !== detail) $("deliveryDetail").textContent = detail;
  $("receiptCheck").hidden = kind !== "unknown";
  $("receiptCheck").disabled = busy;
  $("previewJump").hidden = kind !== "ready";
  $("diffJump").hidden = kind !== "committed" || !state.diff;
  if (kind === "ready") {
    const text = "查看第 " + state.iteration + " 版";
    if ($("previewJump").textContent !== text) $("previewJump").textContent = text;
  }
}

function showDelivery(s) {
  if (receipt) {
    if (receipt.stage === "sending") return delivery("sending", "正在提交到本地任务分支…");
    if (receipt.stage === "checking") return delivery("checking", "正在核对提交结果…", "只读取当前任务，不会再次提交。");
    return delivery("unknown", "尚未确认提交，请保留工作区",
      "请勿重复提交。在任务目录用 git log -1 --format=\"%h %p\" 核对最新提交和父提交，或重新核对本机状态。");
  }
  if (offline) return delivery("");
  if (validCommit(s)) {
    const stopped = !realtime.active && !dialogue.active && !recorder && !pendingMic;
    return delivery("committed", "已提交到本地任务分支 · " + s.commit.slice(0,10),
      (stopped ? "预览与收音已结束" : "预览已结束，正在关闭收音") + " · " + s.branch);
  }
  if (s.phase === "FAILED") return delivery("failed", "本轮未完成，请保留现场核对", "请查看上方的错误提示。");
  if (s.phase === "RUNNING_PREVIEW") return delivery("preparing", "正在准备本机预览…", "就绪后可在本页查看。");
  if (previewReady(s)) return delivery("ready", "第 " + s.iteration + " 版预览已就绪", "在本页试用，满意后再确认提交。");
  delivery("");
}

function jump(id) {
  const target = $(id);
  target.focus({preventScroll:true});
  target.scrollIntoView({block:"start"});
}
$("previewJump").onclick = () => { if (previewReady(state)) jump("outcome"); };
$("diffJump").onclick = () => { if (validCommit(state) && state.diff) jump("changes"); };

function showLive(s) {
  const address = liveAddress(s);
  const current = $("live");
  $("stage").hidden = !address || offline;
  $("runtime").hidden = false;
  $("narrow").hidden = s.recall_trial || !address;
  $("entry").textContent = s.stack ? "React / Vite + API" : "React / Vite";
  const status = offline ? "状态未知" : s.dev_pending ? "正在停止" :
    address ? "运行中 · HMR" : s.dev_url ? "地址无效" : "已停止";
  if ($("runtime").textContent !== status) $("runtime").textContent = status;
  $("runtime").classList.toggle("running", !!address && !offline);
  $("limits").textContent = offline ? "与控制台断开连接，请先重新连接。" :
    s.dev_pending ? "Vite 已断开，正在确认任务状态。" :
    address ? "直接点击页面试用。继续口述并批准后，Vite 会热更新。修改组件结构可能重置页面状态。" :
    s.dev_url ? "无法验证预览地址，已阻止加载。" : "交互预览已结束。可查看最后一版的累计 Diff。";
  // Leave the iframe mounted through recording, approval and hot updates.
  if ((current?.src || "") === address) return;
  current?.remove();
  $("narrow").setAttribute("aria-pressed", "false");
  if (!address) return;
  const frame = document.createElement("iframe");
  frame.id = "live";
  frame.title = "React / Vite 交互预览";
  // Permit React submit events only in stack mode. CSP blocks actual form navigation.
  frame.setAttribute("sandbox", "allow-scripts allow-same-origin" + (s.stack ? " allow-forms" : ""));
  frame.referrerPolicy = "no-referrer";
  frame.allow = $("site").allow;
  const mounted = {revision:s.revision, iteration:s.iteration, branch:s.branch, address, loads:0};
  mounts.set(frame, mounted);
  if (s.recall_trial) setTimeout(() => {
    if (!frame.isConnected || (mounted.ready && mounted.loads === 1)) return;
    mounted.overdue = true;
    renderVoiceControls();
  }, 5000);
  frame.addEventListener("load", () => {
    mounted.loads++;
    if (frame.isConnected && state) renderVoiceControls();
  });
  frame.src = address;
  $("stage").append(frame);
}

function showStatic(s) {
  $("entry").textContent = s.selected.find(path => path.endsWith(".html")) || "仅查看差异";
  const frame = $("site");
  const preview = $("outcome").hidden ? "" : s.preview;
  frame.hidden = !preview;
  // Leave the current document and native interactions intact across state reads.
  if (frame.srcdoc !== preview) {
    if (preview) frame.srcdoc = preview;
    else frame.removeAttribute("srcdoc");
  }
  $("limits").textContent = preview
    ? "本机静态预览保留原生交互，禁用脚本、外部资源和跳转。未引用的已选 CSS 也会生效，效果可能与应用不同。"
    : "未选择 HTML，无法预览页面。可核对累计 Diff 后继续口述。";
}

function showResult(s) {
  $("repository").hidden = !s.branch;
  $("branch").textContent = s.branch;
  $("worktree").textContent = s.worktree;
  $("sha").parentElement.hidden = !s.commit;
  $("sha").textContent = s.commit;
  $("outcome").hidden = !s.iteration || s.phase === "ROLLED_BACK";
  const following = $("outcome").hidden ? $("journal") : $("changes");
  if ($("speech").nextElementSibling !== following) following.before($("speech"));
  $("review").hidden = !s.iteration || !s.actions.includes("draft");
  $("iteration").textContent = "第 " + s.iteration + " 版";
  if (s.vite) showLive(s);
  else showStatic(s);
  $("changes").hidden = !s.diff;
  if (lastDiff === s.diff) return;
  const {added, removed} = renderDiff($("diff"), s.diff);
  lastDiff = s.diff;
  $("stat").textContent = "+" + added + "  −" + removed;
}

function renderDiff(target, patch) {
  const rows = document.createDocumentFragment();
  let added = 0, removed = 0, hunk = false;
  for (const line of patch.match(/[^\n]*\n|[^\n]+$/g) || []) {
    if (line.startsWith("diff --git ") || line.startsWith("--- a/")) hunk = false;
    if (line.startsWith("@@")) hunk = true;
    let cls = hunk ? "" : "meta";
    if (hunk && line.startsWith("+")) { added++; cls = "add"; }
    if (hunk && line.startsWith("-")) { removed++; cls = "del"; }
    rows.append(entry("span", line, cls));
  }
  target.replaceChildren(rows);
  return {added, removed};
}

function showCandidate(s) {
  const card = s.phase === "AWAITING_RUN" && s.api_entry && s.candidate;
  $("candidate").hidden = !card;
  if (!card) {
    $("candidateDiff").replaceChildren();
    $("apiSource").textContent = "";
    return;
  }
  $("impact").textContent = card.api_changed
    ? "后端有改动。运行时会启动新的 API，原服务的内存数据将重置。"
    : s.iteration ? "仅前端有改动。本轮沿用当前 API，保留后端内存数据。"
    : "本轮沿用项目的 API 源码，批准后将在本机启动。";
  $("apiPath").textContent = s.api_entry;
  if ($("apiSource").textContent !== card.source) $("apiSource").textContent = card.source;
  if ($("candidateDiff").textContent !== card.diff) renderDiff($("candidateDiff"), card.diff);
}

function showJournal(s) {
  $("journal").hidden = !s.events.length;
  $("duration").textContent = (s.elapsed_ms / 1000).toFixed(1) + " s";
  $("events").replaceChildren(...s.events.map(e => entry("li", (e.ms / 1000).toFixed(1) + "秒 " + e.message)));
  $("usage").replaceChildren(...s.usage.map(({stage, elapsed_ms, tokens}) => {
    if (stage === "RUNNING_PREVIEW") return entry("li", "本机联调 · " + (elapsed_ms / 1000).toFixed(1) + " 秒");
    const task = stage === "SPEC_DRAFTING" ? "整理需求" : "编码";
    const amount = tokens ? "输入 " + tokens.input_tokens + " / 输出 " + tokens.output_tokens + " tokens"
      : "无用量回执";
    return entry("li", task + " · " + (elapsed_ms / 1000).toFixed(1) + " 秒 · " + amount);
  }));
}

function renderDiscovery(s) {
  if (!s.discovery) return;
  const {startup, routes, observed} = s.discovery;
  const list = $("routeList");
  if ($("discovery").hidden) {
    $("discovery").hidden = false;
    $("startup").textContent = startup;
    $("apiEntry").textContent = "本机联调 · Vite → API worker · " + s.api_entry;
    for (const {method, path, callers} of routes) {
      const row = entry("li", "");
      row.append(entry("code", method + " " + path), entry("span", ""));
      const from = callers.map(c => c.page + " → " + c.file);
      row.append(entry("small", from.join("\n") || "未定位到前端调用"));
      list.append(row);
    }
  }
  const live = new Map(offline ? [] : observed.map(o => [o.route, o.status]));
  $("routeCount").textContent = offline ? "状态未知" : live.size + " / " + routes.length + " 已观测";
  Array.from(list.children).forEach((row, i) => {
    const status = live.get(i), label = row.querySelector("span");
    const text = offline ? "已断线" : status ? "HTTP " + status : "未观测";
    if (label.textContent === text) return;
    label.textContent = text;
    label.className = !status ? "" : status < 300 ? "received" : "rejected";
  });
}

function sampleMounted(event) {
  const frame = $("live");
  if (event.data !== "charades:sample-mounted" || !state?.recall_trial || !mounts.has(frame) ||
      event.source !== frame.contentWindow || frame.src !== liveAddress(state) ||
      event.origin !== new URL(frame.src).origin) return;
  mounts.get(frame).ready = true;
  renderVoiceControls();
}

function renderTrial(s) {
  const lost = offline || !liveAddress(s);
  $("trialGuide").hidden = lost;
  $("refresh").hidden = true;
  $("notice").hidden = !lost;
  $("message").textContent = lost ? "试用已断开。请重新双击原来的启动脚本（Recall.command 或它的桌面快捷方式），在 Google Chrome 的新标签页继续。" : "";
  $("workspace").hidden = lost;
  $("outcome").hidden = lost;
  $("iteration").textContent = "第 1 版";
  if (lost) $("live")?.remove();
  else showLive(s);
  renderVoiceControls();
}

function render() {
  const s = state;
  if (s?.recall_trial) return renderTrial(s);
  $("notice").hidden = !(s?.error || warning);
  $("message").textContent = warning || s?.error || "";
  $("refresh").hidden = !offline || !!receipt;
  if (!s) return;
  const allowed = id => s.actions.includes(id);
  const listening = s.phase === "LISTENING";
  const attention = s.phase === "AWAITING_APPROVAL" && s.spec?.question;
  const settling = s.dev_pending || (s.phase === "FAILED" && s.decoding);
  const frozen = !settling && s.phase === "FAILED" && !s.actions.length;
  $("workspace").hidden = false;
  renderDiscovery(s);
  $("title").textContent = receipt ? (receipt.stage === "unknown" ? "提交结果待核对。" : "正在确认提交…") :
    settling ? "正在确认任务状态…" : frozen ? "任务已冻结。" : attention ? "还需要你补充一点。" :
    s.iteration && s.phase === "IDLE" ? "还想调整哪里？" : titles[s.phase];
  $("revision").textContent = "rev " + s.revision;
  const step = s.phase === "COMMITTED" ? 4 : s.phase === "PREVIEW_ALIGN" ? 3 :
    ["EXECUTING","AWAITING_RUN","RUNNING_PREVIEW","STOPPING","FAILED","CANCELLED","ROLLED_BACK"].includes(s.phase) ? 2 :
    ["SPEC_DRAFTING","AWAITING_APPROVAL"].includes(s.phase) ? 1 : 0;
  document.querySelectorAll(".path li").forEach((li,i) => {
    if (i === step) li.setAttribute("aria-current","step");
    else li.removeAttribute("aria-current");
  });
  $("repo").textContent = s.repo.split("/").at(-1);
  $("repo").title = s.repo;
  $("base").textContent = "HEAD " + s.base.slice(0,8);
  showSelection(s);
  $("clock").textContent = recording ? "还剩 " + seconds + " 秒" : s.stream_notes ?
    (realtime.active ? "本次整理的原话" : "单次录音 8 秒 · 只开麦每轮 180 秒") : "最长 8 秒";
  $("speech").classList.toggle("active", recording);
  const missingSide = s.api_entry && (!s.selected.includes(s.api_entry) || s.selected.length < 2);
  const hint = s.hands_free && !s.selected.length ? "勾选语音确认后点「只开麦」，无需先选文件。" :
    missingSide ? "请先选好前端和后端文件。" : settling ? "等待本机任务结束。" : !s.file ? "先选择文件，再说想改什么。" :
    listening ? recording ? "正在听…" : busy ? "正在本机识别…" : recorder ? "等待麦克风权限…" : "请取消未结束的录音。"
    : "点击按钮开始口述，声音只留在本机。";
  $("heard").textContent = s.transcript || hint;
  $("heard").classList.toggle("hint", !s.transcript);
  $("listen-label").textContent = s.phase === "PREVIEW_ALIGN" ? "继续口述" : s.spec ? "口述修订" :
    s.transcript ? "重新说" : s.iteration ? "继续口述" : "开始口述";
  $("progress").hidden = !workingPhases.has(s.phase);
  $("progress").textContent = s.events.at(-1)?.message || "";
  showCard(s);
  showJournal(s);
  showResult(s);
  showCandidate(s);
  dialogue.sync(s, offline, busy);
  const note = settling ? "正在等待本机任务结束。" :
    frozen ? "任务已冻结，请保留现场，手动检查进程和任务目录。" :
    attention && realtime.auto ? "直接回答追问，方案会随口述更新。" :
    attention && s.stream_notes && realtime.active ? "继续口述补充信息，再整理 Spec 核对。" :
    attention ? dialogue.active ? "直接口述补充信息，再核对修改后的卡片。" :
      "点“口述修订”补充以上信息，重新生成后再确认。" :
    s.phase === "AWAITING_APPROVAL" && s.stream_notes && !allowed("approve") ? "请核对需求。本次试用仅支持本机整理。" :
    s.iteration && s.phase === "TRANSCRIBED" ? feedbackNote : notes[s.phase];
  const approvalNote = s.api_entry ? "本次批准只生成候选，核对后再决定是否运行。" : trustMessage(s);
  $("note").textContent = note + (s.vite && allowed("approve") ? approvalNote : "") +
    (allowed("resume") ? "返回上版会放弃未应用的反馈。" : "") +
    (allowed("discard") && s.phase !== "PREVIEW_ALIGN" ? "丢弃会删除整个任务分支和工作区。" : "");
  if (receipt) $("note").textContent = "核对提交期间请保留工作区，无需重复操作。";
  $("reset").textContent = allowed("select") ? "清空重来" : "开始下一轮";
  $("reset").classList.toggle("solo", !allowed("draft") && !allowed("approve"));
  $("draft").textContent = s.visual ? "仅用文字生成 Spec" : "生成 Spec";
  renderVoiceControls();
}

// A voice turn only changes the panel and action gates. Leave project inputs,
// the preview, the journal and the reviewed diff intact while speaking.
function renderVoiceControls() {
  const s = state;
  if (!s) return;
  const allowed = id => s.actions.includes(id);
  const missingSide = s.api_entry && (!s.selected.includes(s.api_entry) || s.selected.length < 2);
  realtime.sync(s, offline, busy || !!executionStop || visual.active, performance.now() < unlock);
  if (s.recall_trial) {
    $("rtPanel").hidden = offline || !liveAddress(s);
    const mounted = mounts.get($("live"));
    const ready = recallMount($("live"), s);
    const waiting = !ready && !mounted?.overdue && !(mounted?.loads > 1);
    $("runtime").textContent = ready ? "样例运行中" : waiting ? "正在加载样例…" : "样例未加载";
    $("runtime").classList.toggle("running", !!ready);
    $("limits").textContent = ready ? "每次只试一个提示。等几秒再换另一个。" :
      waiting ? "看到两个按钮后即可开始。" : "请重载预览。若仍然空白，请在原启动窗口按 Ctrl+C，再双击 Recall.command。";
    if (waiting) $("rtRemount").hidden = true;
    return;
  }
  showDelivery(s);
  $("speech").hidden = dialogue.active || (realtime.active && s.phase !== "TRANSCRIBED" && !(s.stream_notes && s.transcript));
  visual.sync(s, busy || offline || replacing || realtime.active, performance.now() < unlock);
  for (const id of ["listen","cancel","finish","draft","approve","run","reject","stop","resume","commit","undo","discard","reset"]) {
    const show = id === "finish" ? recording : !receipt && allowed(id) &&
      (id !== "listen" || (!missingSide && !realtime.active)) && (id !== "run" || !$("candidate").hidden) && (id !== "reset" ||
      s.phase !== "IDLE" || !!s.previous);
    $(id).hidden = !show;
    $(id).disabled = !show || busy || !!executionStop || offline || replacing || dialogue.blocked() ||
      (id !== "stop" && realtime.blocked()) || realtime.hasNotes(id) ||
      (protectedActions.has(id) && performance.now() < unlock);
  }
}

function samePreviewTask(a, b) {
  return ["repo","base","branch","worktree","voice_scope"].every(k => a[k] === b[k]);
}

// One revision for a publish that beat Stop, or one for accepting Stop
// followed by one for retirement. Polling can miss STOPPING entirely.
function matchesPreviewStop(next, {origin, step}) {
  const {actions, phase, iteration} = next;
  if (!Number.isSafeInteger(next.revision) || !Number.isSafeInteger(iteration) || iteration < 1 ||
      !Array.isArray(actions) || new Set(actions).size !== actions.length ||
      !samePreviewTask(next, origin)) return false;
  const delta = next.revision - origin.revision;
  if (delta !== 1 && delta !== 2) return false;
  const sameAddress = !origin.dev_url || liveAddress(next) === origin.dev_url;
  if (phase === "STOPPING") return delta === 1 && iteration === origin.iteration && !actions.length &&
    (sameAddress || (next.dev_pending && !next.dev_url));
  if (next.dev_pending || (delta === 1 && state.phase === "STOPPING")) return false;
  // Only a frozen task or a retired service can end without the old address.
  if (phase === "FAILED" && !next.dev_url && actions.every(a => a === "discard")) return iteration === origin.iteration;
  if (!sameAddress) return false;
  if (phase === "PREVIEW_ALIGN") {
    const change = iteration - origin.iteration;
    if (change === -1 && actions.includes("undo")) return false; // Rollback consumes the snapshot.
    return delta === 1 && Math.abs(change) === 1 && (!step || change === step) &&
      (origin.milestone !== "preview" || change === 1) && (origin.milestone !== "restoring" || change === -1) &&
      actions.includes("commit") && actions.includes("discard") &&
      actions.every(a => ["listen","commit","note","local_spec","clarify","undo","discard"].includes(a));
  }
  if (iteration !== origin.iteration) return false;
  const recoverable = actions.length === 2 && actions.includes("resume") && actions.includes("discard");
  if (phase === "CANCELLED") return delta === 2 && recoverable;
  return phase === "FAILED" && delta === 1 && recoverable;
}

// A task can first appear during _source at R. Pin that binding on the first
// attributable read or the Stop POST itself, never from a later terminal GET.
function matchesExecutionStop(next, origin, direct) {
  const {actions, phase, iteration, events, usage, branch, worktree} = next;
  const delta = next.revision - origin.revision;
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  const extendsList = (list, prior) => Array.isArray(list) && Array.isArray(prior) &&
    list.length >= prior.length && prior.every((value, i) => same(value, list[i]));
  if ((direct && phase !== "STOPPING") || !Number.isSafeInteger(next.revision) || !Number.isSafeInteger(iteration) ||
      !Array.isArray(actions) || new Set(actions).size !== actions.length ||
      actions.includes("discard") !== next.can_discard || next.commit ||
      !["repo","base","selected","file","files","spec","previous","voice_scope","realtime","stream_notes",
        "hands_free","vite","stack","api_entry"]
        .every(key => same(next[key], origin[key])) ||
      !extendsList(events, state.events) || !extendsList(usage, state.usage) ||
      !Number.isSafeInteger(next.elapsed_ms) || next.elapsed_ms < state.elapsed_ms ||
      typeof branch !== "string" || typeof worktree !== "string" || !!branch !== !!worktree) return false;
  if (state.branch || state.worktree) {
    if (branch !== state.branch || worktree !== state.worktree) return false;
  } else if (branch && (origin.iteration || offline ||
      !(delta === 0 && phase === "EXECUTING" || direct && delta === 1 && phase === "STOPPING"))) return false;

  const has = (...allowed) => actions.length === allowed.length && allowed.every(a => actions.includes(a));
  const sameVersion = iteration === origin.iteration && next.diff === origin.diff && next.preview === origin.preview;
  const sameAddress = origin.dev_url ? liveAddress(next) === origin.dev_url : !next.dev_url;
  const pending = next.dev_pending && origin.dev_url && !next.dev_url && !actions.length;
  const progress = (...codes) => origin.milestone === undefined ? next.milestone === undefined : codes.includes(next.milestone);
  const changes = events.slice(origin.events.length).map(e => e.message);
  const accepting = "正在停止，等待确认进程退出。";
  const stopIndex = changes.indexOf(accepting);
  // Only preparation events can intervene before Stop or normal completion.
  const before = phase === "EXECUTING" ? changes : changes.slice(0, stopIndex < 0 ? -1 : stopIndex);
  const steps = ["工作区已核对，正在生成修改。"];
  if (origin.vite && !origin.api_entry) {
    if (origin.stack && !origin.iteration) steps.push("正在核对依赖并加载已批准的项目配置。");
    steps.push("正在编译并核对 React 模块。");
  }
  const start = steps.indexOf(origin.events.at(-1)?.message) + 1;
  if (before.some((message, i) => !branch || message !== steps[start+i])) return false;
  if ((phase !== "AWAITING_RUN" && next.candidate) || (phase !== "FAILED" && next.error)) return false;
  if (phase === "EXECUTING" || phase === "STOPPING") {
    if (!sameVersion || !(next.dev_pending ? pending : sameAddress) || usage.length !== origin.usage.length) return false;
    if (phase === "EXECUTING") return delta === 0 && stopIndex < 0 && progress("preparing","coding") &&
      (has("stop") || !actions.length);
    return delta === 1 && !actions.length && progress("stopping") && stopIndex >= 0 && stopIndex === changes.length-1;
  }

  // A separately rejected candidate can also be CANCELLED at R+2. Check
  // the accepted Stop and this execution's completion, even if polling
  // skipped STOPPING. No polling result proves OS-level process exit.
  if (next.dev_pending || usage.length !== origin.usage.length+1 || usage.at(-1).stage !== "EXECUTING" ||
      usage.at(-1).elapsed_ms !== next.elapsed_ms || !changes.length) return false;
  if (delta === 1) {
    if (state.phase === "STOPPING" || stopIndex !== -1) return false;
  } else if (delta !== 2 || stopIndex < 0 || stopIndex !== changes.length-2) return false;
  const last = changes.at(-1);
  const text = value => typeof value === "string" && value.length > 0;
  if (phase === "AWAITING_RUN") {
    return delta === 1 && branch && origin.api_entry && sameVersion && sameAddress &&
      progress("candidate") && has("run","reject") && text(next.candidate?.source) &&
      text(next.candidate.diff) && typeof next.candidate.api_changed === "boolean" &&
      last === "候选尚未写入或运行，请核对本轮差异和完整 API。";
  }
  if (phase === "PREVIEW_ALIGN") {
    const permitted = ["listen","commit","discard"];
    if (next.realtime && next.vite) {
      permitted.push("note");
      if (next.realtime === "local" && next.stream_notes) permitted.push("local_spec","clarify");
      if (iteration > 1) permitted.push("undo");
    }
    return delta === 1 && branch && !origin.api_entry && iteration === origin.iteration+1 &&
      text(next.diff) && next.diff !== origin.diff && progress("ready") &&
      last === "第 " + iteration + " 版已准备好，请核对累计改动。" &&
      (origin.vite ? !!liveAddress(next) && (!origin.iteration || sameAddress) : !next.dev_url) &&
      actions.includes("listen") && actions.includes("commit") && actions.includes("discard") &&
      actions.every(a => permitted.includes(a));
  }
  if (!sameVersion) return false;
  if (phase === "FAILED") {
    if (!progress("failed") || !next.error || last !== next.error) return false;
    if (!next.dev_url && (!actions.length || (origin.dev_url && has("discard")))) return true;
    if (delta !== 1) return false;
  } else if (phase !== "CANCELLED" || delta !== 2 || !progress("cancelled") || last !== "任务已停止。") return false;
  return sameAddress && (iteration ? has("resume","discard") : branch ? has("discard") : has("reset"));
}

function accept(next, directStop = false) {
  if ((state && next.revision < state.revision) ||
      (next.phase === "COMMITTED" && !validCommit(next)) ||
      (next.commit && next.phase !== "COMMITTED")) throw new Error("无法核对当前版本。");
  if (previewStop) {
    if (!matchesPreviewStop(next, previewStop)) throw new Conflict("停止结果待核对。任务、版本或预览不符，请点「重新连接」重读状态。");
    if (next.phase !== "STOPPING") previewStop = null;
  }
  if (executionStop) {
    if (!matchesExecutionStop(next, executionStop, directStop)) {
      throw new Conflict("停止结果待核对。任务、版本或执行记录不符，请点「重新连接」重读状态。");
    }
    if (next.phase !== "EXECUTING" && next.phase !== "STOPPING") executionStop = null;
    warning = next.phase === "EXECUTING" ? "尚未确认停止，正在只读核对当前任务。" : "";
  }
  // Keep the launch through same-revision polls, including a lost launch receipt.
  if (previewLaunch && (next.phase !== "RUNNING_PREVIEW" || next.revision !== previewLaunch.revision ||
      next.iteration !== state.iteration || !samePreviewTask(next, state))) previewLaunch = null;
  const newCandidate = next.phase === "AWAITING_RUN" && state?.revision !== next.revision;
  if (!state) {
    if (next.recall_trial) {
      document.body.classList.add("recall-trial");
      window.addEventListener("message", sampleMounted);
      document.title = "刚才那个 · CharADEs";
      document.querySelector(".edition").textContent = "只读回看";
      document.querySelector(".local").textContent = "本机试用";
      document.querySelector(".path").hidden = true;
      for (const child of $("workspace").children) child.hidden = child !== $("outcome");
      $("outcome").setAttribute("aria-label", "只读回看样例");
      $("title").textContent = "刚才那个";
      document.querySelector("footer").replaceChildren(
        entry("span", "回看只显示回答，不改项目。"),
        entry("span", "空闲 60 分钟自动关闭。再双击 Recall.command 即可重开。"));
    }
    if (next.vite) {
      $("vite").hidden = false;
      $("app").textContent = next.vite === "." ? "仓库根目录" : next.vite;
      $("trust").textContent = trustMessage(next);
      $("guide").querySelector("blockquote").textContent = "“在标题旁显示剩余待办数，全部完成后显示绿色对勾。”";
      if (next.stack) {
        $("vite").querySelector("strong").textContent = "React / Vite + API";
        $("guide").querySelector("blockquote").textContent = "“在搜索栏旁加一个按钮，点击只看低库存商品。”";
      }
      $("approve").textContent = next.stack ? "批准修改并运行项目与 API" : "批准修改并运行";
      if (next.api_entry) {
        $("vite").querySelector("strong").textContent = "React / Vite + API 联调";
        $("guide").querySelector("blockquote").textContent = "“后端拒绝重复的任务名称，前端显示中文错误提示。”";
        $("guide").querySelector("p:last-child").textContent = "批准 Spec 后，核对本轮 Diff 和完整 API，再批准运行。可以继续口述，最后一次提交。";
        $("approve").textContent = "批准生成候选";
      }
    }
    $("journal").open = !matchMedia("(max-width: 800px)").matches;
    const first = new Option(next.files.length ? "选择已跟踪的源码…" : "没有可用的源文件", "");
    first.disabled = true;
    $("file").replaceChildren(first, ...next.files.map(name => new Option(name === next.api_entry ? "后端 · " + name : name, name)));
  }
  if (recorder && (next.phase !== "LISTENING" || next.revision !== state.revision || next.decoding || next.dev_pending)) {
    releaseTake();
  }
  if (state?.revision !== next.revision) {
    replacing = false;
    protectActions();
  }
  state = next;
  offline = false;
  render();
  if (newCandidate && next.candidate) {
    $("apiSource").scrollTop = $("apiSource").scrollLeft = 0;
    $("candidateDiff").scrollTop = $("candidateDiff").scrollLeft = 0;
    $("candidateTitle").focus({preventScroll: true});
    $("candidateTitle").scrollIntoView({block: "start"});
  }
}

class Conflict extends Error {}

async function request(path, options = {}) {
  const res = await fetch(path, {...options, headers: {"X-Lab-Token": token, ...options.headers}});
  const obj = await res.json();
  if (res.status === 409) throw new Conflict(obj.error);
  if (!res.ok) throw new Error();
  return obj;
}

function readSnapshot() {
  return request("/state", {signal:AbortSignal.timeout(5000), cache:"no-store", redirect:"error"});
}

function poll() {
  clearTimeout(pollTimer);
  if (busy || offline) return;
  const working = state?.decoding || state?.dev_pending || workingPhases.has(state?.phase);
  if (working) pollTimer = setTimeout(refresh, 350);
  else if (state?.dev_url || visual.active || realtime.active) pollTimer = setTimeout(() => refresh(true), 1500);
}

async function refresh(checkLive = false) {
  if (receipt) return;
  const id = ++reading;
  try {
    const value = await readSnapshot();
    if (id !== reading) return;
    if (checkLive && dialogue.posting) return poll();
    if (!checkLive || value.revision !== state.revision || value.dev_url !== state.dev_url || value.visual !== state.visual ||
        value.phase !== state.phase || value.decoding !== state.decoding || value.dev_pending !== state.dev_pending ||
        value.actions.join() !== state.actions.join()) accept(value);
    else if (value.discovery) {
      // Route receipts change independently from the revision. Do not disturb
      // an open microphone, reviewed diff, or the iframe for a status update.
      state.discovery = value.discovery;
      renderDiscovery(state);
    }
  } catch (error) {
    if (id !== reading) return;
    offline = true;
    releaseTake();
    warning = (previewStop || executionStop) && error instanceof Conflict ? error.message : "无法读取状态，请检查本机服务。";
    render();
  }
  if (id === reading) poll();
}

// The POST can finish after the browser loses its response. Never retry it or
// infer the outcome from a timeout. Only a fresh snapshot may end this check.
async function checkCommit() {
  const original = receipt.origin;
  const id = ++reading;
  receipt.stage = "checking";
  render();
  try {
    const next = await readSnapshot();
    if (id !== reading) throw new Error("状态已更新");
    const matches = ["repo","base","branch","worktree","iteration","voice_scope"].every(k => next[k] === original[k]);
    if (matches && next.revision === original.revision + 1 &&
        (validCommit(next) || (next.phase === "FAILED" && !next.commit))) {
      receipt = null;
      warning = "";
      accept(next);
      return next.phase === "COMMITTED";
    }
    if (next.repo === original.repo && next.base === original.base && next.revision > original.revision &&
        next.phase === "IDLE" && !next.branch && !next.commit) {
      receipt = null;
      warning = "任务已切换。请在原工作区核对上次提交。";
      accept(next);
      return false;
    }
  } catch {
    // A failed read gives us no information about the outcome of the write.
  }
  receipt = {origin:original, stage:"unknown"};
  offline = true;
  releaseTake();
  render();
  return false;
}

$("receiptCheck").onclick = async () => {
  if (busy || receipt?.stage !== "unknown") return;
  busy = true;
  try {
    await checkCommit();
  } finally {
    busy = false;
    render();
    poll();
  }
};

async function write(action, extra = {}, voice = null) {
  if (state?.recall_trial) return false;
  if (busy || offline || receipt || executionStop || !state || (replacing && action !== "select")) return false;
  if (voice && (document.hidden || voice.revision !== state.revision || !state.hands_free)) return false;
  const permission = action === "visual" ? "draft" : action;
  if (action === "visual" && (!state.visual || document.hidden || extra.revision !== state.revision)) return false;
  if (action === "speech" ? state.phase !== "LISTENING" : !state.actions.includes(permission)) return false;
  if (protectedActions.has(permission) && performance.now() < unlock) return false;
  if (!dialogue.beforeAction(action) || !realtime.beforeAction(action, voice)) return false;
  if (action === "visual") protectActions();
  busy = true;
  warning = "";
  ++reading;
  clearTimeout(pollTimer);
  if (action === "commit") receipt = {origin:state, stage:"sending"};
  if ((action === "run" || action === "undo") && state.iteration) {
    previewLaunch = {revision:state.revision+1, step:action === "run" ? 1 : -1};
  }
  if (action === "stop" && state.phase === "RUNNING_PREVIEW" && state.iteration) {
    previewStop = {origin:state, step:previewLaunch?.step};
  }
  if (action === "stop" && state.phase === "EXECUTING") executionStop = state;
  render();
  try {
    const revision = state.revision;
    if (action === "commit") {
      const body = voice ? {action,...voice} : {action,revision};
      try {
        await request(voice ? "/realtime/confirm" : "/action", {method:"POST", redirect:"error",
          signal:AbortSignal.timeout(12000), body:JSON.stringify(body), headers:{"Content-Type":"application/json"}});
      } catch {
        // A missing receipt still requires the same read-only verification.
      }
      return await checkCommit();
    }
    let value;
    if (voice) {
      value = await request("/realtime/confirm", {method:"POST", redirect:"error",
        body:JSON.stringify({action,...voice}), headers:{"Content-Type":"application/json"}});
    } else if (action === "visual") {
      value = await request("/visual-draft", {method: "POST", redirect: "error", body: extra.rgb, headers: {
        "Content-Type": "application/octet-stream", "X-Lab-Revision": String(revision),
        "X-Lab-Width": String(extra.width), "X-Lab-Height": String(extra.height),
      }});
    } else if (action === "speech") {
      value = await request("/speech", {method: "POST", body: extra,
        headers: {"Content-Type": "application/octet-stream", "X-Lab-Revision": String(revision)}});
    } else {
      value = await request("/action", {method: "POST", body: JSON.stringify({action,revision,...extra}),
        headers: {"Content-Type": "application/json"}});
    }
    accept(value, action === "stop");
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

// A lost session must release the track without sending a stale cancel action.
function releaseTake() {
  pendingMic = false;
  const take = recorder;
  recorder = null;
  recording = false;
  take?.cancel();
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
  if (!await write("listen") || state.phase !== "LISTENING" || state.dev_pending) { pendingMic = false; return; }
  if (!pendingMic || document.hidden) return cancel("");
  pendingMic = false;
  seconds = 8;
  recorder = recordSpeech({
    device:realtime.inputDevice,
    onReady() { recording = true; render(); },
    onTick(n) { seconds = n; $("clock").textContent = "还剩 " + n + " 秒"; },
    onAudio(pcm) { recorder = null; recording = false; write("speech",pcm); },
    onCancel(message) { if (recorder) cancel(message); },
  });
  render();
};
document.addEventListener("visibilitychange", () => { if (document.hidden) pendingMic = false; });
window.addEventListener("pagehide", () => { pendingMic = false; });
$("cancel").onclick = () => recorder ? recorder.cancel() : cancel("");
$("finish").onclick = () => recorder?.finish();
$("narrow").onclick = () => {
  const active = $("narrow").getAttribute("aria-pressed") === "true";
  $("narrow").setAttribute("aria-pressed", String(!active));
};
$("review").onclick = () => {
  $("note").focus({preventScroll: true});
  $("note").scrollIntoView({block: "center"});
};
$("file").onchange = () => {
  const option = $("file").selectedOptions[0];
  if ($("file").disabled || !option || option.disabled) return;
  write("select", {files: replacing ? [option.value] : [...state.selected, option.value]});
};
$("refresh").onclick = () => { warning = ""; refresh(); };
for (const id of ["draft","approve","run","reject","stop","resume","discard","commit","reset"]) {
  $(id).onclick = () => write(id);
}
refresh();
