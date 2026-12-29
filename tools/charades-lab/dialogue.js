"use strict";

// A grant belongs to this page, task and preview. No state read can open a device.
function setupDialogue({request, render, acceptTurn, recover}) {
  const el = id => document.getElementById(id);
  const box = el("dialogueBox"), start = el("startDialogue"), end = el("endDialogue");
  const canvas = el("dialogueFrame"), latency = el("dialogueLatency"), review = el("talkReview");
  const speaker = makeDialogueSpeaker();
  const talking = s => s?.dialogue && s.iteration && s.actions.includes("listen") &&
    ["PREVIEW_ALIGN","AWAITING_APPROVAL"].includes(s.phase);
  let state, session, message = "";

  function clearFeedback() {
    for (const id of ["talkWords","dialogueReply","talkContext","dialogueLatency"]) el(id).textContent = "";
    canvas.width = canvas.height = 0;
  }

  function release(reason) {
    const job = session;
    if (!job) return;
    session = null;
    message = reason;
    clearInterval(job.timer);
    speaker.stop();
    job.abort.abort();
    job.audio?.close();
    job.video?.close();
    clearFeedback();
  }

  function finish(job, reason = "对话已结束") {
    if (!job || session !== job) return;
    release(reason);
    render();
    if (job.posting) recover();
  }

  const valid = job => {
    if (job !== session) return false;
    if (document.hidden || !navigator.onLine || Date.now() >= job.deadline) {
      finish(job, "对话已结束，请重新授权。");
      return false;
    }
    return true;
  };

  function tick(job) {
    if (!valid(job)) return;
    const t = Math.ceil((job.deadline - Date.now()) / 1000);
    el("dialogueTime").textContent = Math.floor(t / 60) + ":" + String(t % 60).padStart(2,"0");
  }

  function tell(job, text) {
    if (!valid(job) || job.paused || job.speaking) return;
    const voiced = speaker.speak(text);
    el("dialogueReply").textContent = text + (voiced ? "" : "（仅文字）");
  }

  async function turn(job, pcm, lastVoice) {
    if (!valid(job) || job.paused) return;
    job.speaking = false;
    // Do not queue old audio behind a slow turn or bind it to a newer revision.
    if (job.posting) return finish(job, "上一句还在处理，已停止对话。请核对卡片。");
    const revision = state.revision;
    job.posting = true;
    const timed = setTimeout(() => finish(job, "本机响应超时，请核对当前版本。"), 5000);
    const post = (path, body, type) => request(path, {
      method:"POST", body, redirect:"error", signal:job.abort.signal,
      headers:{"Content-Type":type, "X-Lab-Revision":String(revision)},
    });
    clearFeedback();
    render();
    try {
      const [context, {transcript}] = await Promise.all([
        job.video.capture(), post("/utterance", pcm, "application/octet-stream"),
      ]);
      if (!valid(job) || job.paused) return;
      if (!transcript) return tell(job, "没有听清，再说一次好吗？");
      if (/^(?:请)?(?:停止对话|结束对话|退出对话|先停下|停止聆听)[。！!？?]*$/.test(transcript)) return finish(job);
      if (revision !== state.revision) return finish(job, "版本已变化，请核对当前卡片。");
      const data = await post("/dialogue", JSON.stringify({transcript, context}), "application/json");
      if (!valid(job) || job.paused) return;
      if (revision !== state.revision || data.state.revision !== revision + 1) {
        return finish(job, "对话版本已失效。");
      }
      job.revision = data.state.revision;
      el("talkWords").textContent = transcript;
      el("talkContext").textContent = "第 " + state.iteration + " 版 · 累计 Diff" +
        (context.focus ? " · 指向「" + context.focus.label + "」" : " · 当前预览");
      acceptTurn(data.state);
      tell(job, data.reply);
      // Include endpoint silence, decoding, capture, Git verification and a paint.
      const paint = () => {
        if (job !== session || state.revision !== data.state.revision || job.paused) return;
        const ms = Math.round(performance.now() - lastVoice);
        const name = !data.updated ? "答复" : state.spec.question ? "追问" : "增量 Spec";
        latency.textContent = name + " · " + ms + " ms" + (ms > 5000 ? " · 超时" : "");
      };
      requestAnimationFrame(() => requestAnimationFrame(paint));
    } catch {
      finish(job, "未收到完整回执，已停止对话。请核对当前卡片。");
    } finally {
      clearTimeout(timed);
      job.posting = false;
      if (job === session) render();
    }
  }

  start.onclick = async event => {
    if (!event.isTrusted || session || start.hidden || start.disabled || !talking(state) ||
        document.hidden || !navigator.onLine) return;
    const frame = el("live");
    if (!frame) return;
    const job = session = {
      frame, url:frame.src, branch:state.branch, revision:state.revision,
      deadline:Date.now()+300000, abort:new AbortController(), opening:true,
    };
    message = "";
    job.timer = setInterval(() => tick(job), 1000);
    tick(job);
    render();
    const onLost = reason => finish(job, reason);
    try {
      window.speechSynthesis?.getVoices();
      const stage = el("stage");
      stage.scrollIntoView({block:"center", behavior:"instant"});
      job.video = openDialogueFrame({stage, frame, canvas, onLost});
      await job.video.ready;
      if (!valid(job)) return;
      job.audio = openDialogueMic({
        onLost,
        onVoice() {
          if (!valid(job) || job.paused) return;
          speaker.stop();
          job.speaking = true;
          render();
        },
        onTurn: (pcm, lastVoice) => turn(job, pcm, lastVoice),
        onLong() {
          if (!valid(job)) return;
          job.speaking = false;
          tell(job, "这句话超过八秒，请分成两句重说。");
          render();
        },
      });
      await job.audio.ready;
      if (!valid(job)) return;
      job.opening = false;
      el("dialogueReply").textContent = "把指针移到控件上，直接说“把这个按钮改成蓝色”。每句最多 8 秒。";
      render();
    } catch {
      finish(job, "无法开始对话，请核对当前标签页、麦克风权限和 Chrome 版本。");
    }
  };
  end.onclick = () => finish(session);
  review.onclick = () => el("card").scrollIntoView({block:"center"});
  window.addEventListener("offline", () => finish(session, "已离线，对话结束。"));
  window.addEventListener("pagehide", () => finish(session));
  document.addEventListener("visibilitychange", () => { if (document.hidden) finish(session); });

  function pause(job, value) {
    if (!!job.paused === value) return;
    job.paused = value;
    speaker.stop();
    clearFeedback();
    job.audio.pause(value);
    job.video.pause(value);
    if (!value) el("dialogueReply").textContent = "预览已更新，可以继续说。";
  }

  function sync(next, offline, busy) {
    state = next;
    const job = session;
    if (job) {
      const waiting = ["EXECUTING","AWAITING_RUN","RUNNING_PREVIEW"].includes(next.phase);
      if (offline || !next.dialogue || next.dev_pending || next.branch !== job.branch ||
          next.dev_url !== job.url || job.frame !== el("live") ||
          (!waiting && !talking(next)) || (!job.paused && next.revision !== job.revision)) {
        release("任务或连接已变化，对话结束。");
      } else if (job.paused && !busy && !waiting) {
        job.revision = next.revision;
        pause(job, false);
      }
    }
    const active = !!session;
    box.hidden = !active && !talking(next);
    start.hidden = el("dialogueConsent").hidden = active;
    start.disabled = busy || offline || !talking(next);
    end.hidden = !active;
    review.hidden = !active || next.phase !== "AWAITING_APPROVAL";
    el("dialogueFeedback").hidden = !active || job.opening || job.paused;
    if (!active) el("dialogueTime").textContent = "";
    const status = !active ? "off" : job.opening ? "opening" : job.paused ? "paused" :
      job.speaking ? "speaking" : job.posting ? "processing" : "ready";
    box.dataset.status = status;
    el("dialogueStatus").textContent = {
      off:message || "实时对话", opening:"正在请求授权", paused:"已暂停采集",
      speaking:"正在听…", processing:"正在整理…", ready:"对话中 · 麦克风已开启",
    }[status];
  }

  const blocked = () => !!(session?.opening || session?.speaking || session?.posting);
  return {
    sync, blocked,
    get active() { return !!session; },
    get posting() { return !!session?.posting; },
    beforeAction(action) {
      if (!session) return true;
      if (blocked() || action === "listen") return false;
      if (action === "approve" || action === "run") pause(session, true);
      else release("对话已结束");
      return true;
    },
  };
}
