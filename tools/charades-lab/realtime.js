"use strict";

// Model text is display-only. Commands arrive as a separate local ASR event.
function setupRealtime({token, request, render, write}) {
  const el = id => document.getElementById(id);
  const panel = el("rtPanel"), start = el("rtStart"), end = el("rtEnd"), canvas = el("rtFrame");
  const heard = el("rtHeard"), reply = el("rtReply"), latency = el("rtLatency"), scope = el("rtScope");
  const tts = makeDialogueSpeaker();
  let state, session, message = "", rollback = null;
  const post = (path, data) => request("/realtime/" + path, {
    method:"POST", redirect:"error", keepalive:path === "close",
    headers:{"Content-Type":"application/json"}, body: JSON.stringify(data),
  });
  const allowed = action => state.actions.includes(action);
  const blocked = () => !!(session?.opening || session?.listening);
  const usable = s => s.realtime && s.iteration && s.dev_url && !s.dev_pending &&
    !["LISTENING","COMMITTED","ROLLED_BACK"].includes(s.phase) &&
    !(s.phase === "FAILED" && !s.actions.includes("resume"));

  function clearFrame() { canvas.width = canvas.height = 0; }

  function interrupt(job) {
    tts.stop();
    const turn = job.turn;
    if (!turn) return;
    job.turn = null;
    clearTimeout(turn.timer);
    turn.abort.abort();
    if (turn.sent) post("cancel", {session:job.sid, turn:turn.number}).catch(() => {});
  }

  function close(reason) {
    const job = session;
    if (!job) return;
    session = null;
    message = reason;
    clearInterval(job.timer);
    interrupt(job);
    job.audio?.close();
    job.video?.close();
    if (job.sid) post("close", {session:job.sid}).catch(() => {});
    clearFrame();
    heard.textContent = reply.textContent = latency.textContent = scope.textContent = "";
    el("rtSaved").querySelector("span").textContent = "";
    rollback = null;
  }

  function finish(job, reason="对话已结束") {
    if (!job || session !== job) return;
    close(reason);
    render();
  }

  function valid(job) {
    if (job !== session) return false;
    if (document.hidden || !navigator.onLine || performance.now() >= job.deadline) {
      finish(job,"授权已结束，请重新开启。");
      return false;
    }
    return true;
  }

  function tick(job) {
    if (!valid(job)) return;
    const left = Math.ceil((job.deadline - performance.now()) / 1000);
    el("rtTime").textContent = Math.floor(left/60) + ":" + String(left%60).padStart(2,"0");
  }

  function confirmRollback() {
    rollback = state.revision;
    const hint = allowed("undo") ?
      "将恢复第 " + (state.iteration-1) + " 版的文件与 Spec。若 API 变化会重启进程并清空内存数据。不能重做。" :
      allowed("resume") ? "本轮未发布。返回上版将放弃未应用的需求。" :
      allowed("stop") ? "先说“先停下”或点停止任务，确认退出后再返回上版。" :
      "没有可回退的上一版。若需丢弃整个任务，请在底部单独操作。";
    el("rtUndoHint").textContent = hint;
    render();
    el("rtUndoPanel").scrollIntoView({block:"nearest"});
  }
  el("undo").onclick = confirmRollback;
  el("rtDismiss").onclick = () => { rollback = null; render(); };
  el("rtConfirm").onclick = () => {
    if (rollback !== state.revision) return;
    if (allowed("undo")) write("undo");
    else if (allowed("resume")) write("resume");
  };
  el("rtStop").onclick = () => write("stop");

  function control(job, turn, data) {
    switch (data.control) {
      case "end": return finish(job);
      case "status": reply.textContent = "第 " + turn.version + " 版，" + data.status + "。"; break;
      case "stop":
        if (allowed("stop") && turn.revision === state.revision) {
          reply.textContent = "已请求停止，请核对后台状态。";
          write("stop");
        } else reply.textContent = "原任务已变化或没有可停止的任务。";
        break;
      case "rollback": confirmRollback(); reply.textContent = "请核对回滚范围并手动确认。"; break;
      default: reply.textContent = "没有听清，请再说一遍。";
    }
  }

  function rgb() {
    const {width:w, height:h} = canvas;
    const pixels = canvas.getContext("2d").getImageData(0,0,w,h).data;
    const out = new Uint8Array(w*h*3);
    for (let i=0,j=0; i<pixels.length; i+=4) {
      out[j++]=pixels[i]; out[j++]=pixels[i+1]; out[j++]=pixels[i+2];
    }
    return out;
  }

  async function speak(job, pcm, when) {
    if (!valid(job)) return;
    job.listening = false;
    const turn = job.turn = {
      number:++job.last, revision:job.revision, version:job.version, abort:new AbortController(),
    };
    const current = () => valid(job) && job.turn === turn;
    turn.timer = setTimeout(() => {
      if (current()) finish(job,"本轮超时，对话已结束。");
    }, 30000);
    render();
    let first, complete = false;
    try {
      const frame = job.video.visible() ? await job.video.capture() : null;
      if (!current()) return;
      if (state.iteration !== turn.version) {
        reply.textContent = "后台版本已变化，请再说一次。";
        return;
      }
      const body = frame ? new Blob([pcm,rgb()]) : pcm;
      scope.textContent = "第 " + turn.version + " 版 · " + (frame ? "已取预览帧" : "预览不可见，仅语音");
      turn.sent = true;
      const result = await fetch("/realtime/turn", {
        method:"POST", redirect:"error", signal:turn.abort.signal, body,
        headers:{"Content-Type":"application/octet-stream","X-Lab-Token":token,
          "X-Lab-Session":job.sid,"X-Lab-Turn":String(turn.number),"X-Lab-Revision":String(state.revision),
          "X-Lab-Width":String(frame?.width || 0),"X-Lab-Height":String(frame?.height || 0)},
      });
      if (!result.ok || result.headers.get("Content-Type") !== "application/x-ndjson") throw Error();
      const reader = result.body.pipeThrough(new TextDecoderStream()).getReader();
      let lines = "";
      while (current()) {
        const {done, value} = await reader.read();
        if (!current()) return;
        if (done) break;
        lines += value;
        let split;
        while ((split = lines.indexOf("\n")) >= 0) {
          const data = JSON.parse(lines.slice(0,split));
          lines = lines.slice(split+1);
          if (data.error || complete) throw Error();
          if (data.heard) heard.textContent = data.heard;
          else if (data.control) {
            complete = true;
            control(job, turn, data);
            if (!current()) return;
          } else if (typeof data.delta === "string") {
            if (!first) {
              first = Math.round(performance.now()-when);
              latency.textContent = "首段 " + first + " ms";
            }
            reply.textContent += data.delta;
            reply.parentElement.scrollTop = reply.parentElement.scrollHeight;
          } else if (data.done && first && heard.textContent) {
            complete = true;
            job.note = heard.textContent;
            const t = data.tokens;
            if (t) latency.textContent += " · " + t.input_tokens + " 输入 / " + t.output_tokens + " 输出 token";
          } else throw Error();
        }
      }
      if (!current()) return;
      if (!complete || lines) throw Error();
      // Do not read a model-generated stop command back into an open microphone.
      const unsafe = /先停下|停止编码|停止任务|停止后台任务|停止生成代码|取消编码/.test(reply.textContent.replace(/[\s，。！？,.!?]/g,""));
      if (unsafe || !tts.speak(reply.textContent)) scope.textContent += " · 仅文字";
    } catch {
      if (current()) finish(job,"本轮未收到完整结果，对话已结束，未重发。");
    } finally {
      clearTimeout(turn.timer);
      if (job.turn === turn) {
        job.turn = null;
        if (session === job) render();
      }
    }
  }

  start.onclick = async event => {
    if (!event.isTrusted || session || start.hidden || start.disabled || document.hidden ||
        !navigator.onLine || !usable(state)) return;
    if (state.realtime === "openai" && !window.confirm(el("rtConsent").textContent + " 确认外发并使用 API 额度？")) return;
    const frame = el("live"), stage = el("stage");
    if (!frame) return;
    const job = session = {frame, url:frame.src, branch:state.branch, provider:state.realtime,
      deadline:performance.now()+300000, last:0, opening:true};
    message = "";
    rollback = null;
    job.timer = setInterval(() => tick(job), 500);
    tick(job);
    render();
    const onLost = why => finish(job,why);
    try {
      window.speechSynthesis?.getVoices();
      stage.scrollIntoView({block:"center",behavior:"instant"});
      job.video = openDialogueFrame({stage,frame,canvas,onLost,pixelsOnly:true});
      await job.video.ready;
      if (!valid(job)) return;
      const grant = await post("open",{revision:state.revision,provider:job.provider});
      if (!valid(job)) return void post("close",grant).catch(()=>{});
      job.sid = grant.session;
      job.audio = openDialogueMic({
        onLost,
        onVoice() {
          if (!valid(job)) return;
          interrupt(job);
          clearFrame();
          job.listening = true;
          job.revision = state.revision;
          job.version = state.iteration;
          job.note = "";
          heard.textContent = reply.textContent = latency.textContent = scope.textContent = "";
          render();
        },
        onTurn:(pcm, when) => speak(job,pcm,when),
        onLong() {
          if (!valid(job)) return;
          job.listening = false;
          reply.textContent = "每句最多 8 秒，请分开说。";
          render();
        },
      });
      await job.audio.ready;
      if (!valid(job)) return;
      job.opening = false;
      reply.textContent = "可以问画面里的细节。直接插话打断回答，说“先停下”停止后台任务。";
      render();
    } catch {
      finish(job,"开启失败，请核对预览、权限和模型服务。");
    }
  };
  end.onclick = () => finish(session);
  el("rtNote").onclick = () => {
    if (!session?.note) return;
    if (allowed("note")) return void write("note",{text:session.note});
    session.saved = session.note;
    render();
  };
  el("rtUse").onclick = () => {
    if (session?.saved && allowed("note")) write("note",{text:session.saved});
  };
  el("rtForget").onclick = () => { if (session) session.saved = ""; render(); };
  window.addEventListener("pagehide", () => finish(session));
  window.addEventListener("offline", () => finish(session,"已离线，对话已结束。"));
  document.addEventListener("visibilitychange", () => { if (document.hidden) finish(session); });

  function sync(next, offline, busy, locked) {
    state = next;
    if (session && (offline || !usable(next) || session.branch !== next.branch ||
        session.provider !== next.realtime || next.dev_url !== session.url || session.frame !== el("live"))) {
      close("预览或连接已变化，对话结束。");
    }
    if (next.revision !== rollback) rollback = null;
    const job = session;
    panel.hidden = !usable(next);
    if (panel.hidden) return;
    const cloud = next.realtime === "openai";
    const status = !job ? "off" : job.opening ? "opening" : job.listening ? "speaking" :
      job.turn ? "processing" : "ready";
    panel.dataset.status = status;
    el("rtStatus").textContent = {off:message || "看图对话",opening:"正在授权",
      speaking:"正在听…",processing:"正在回答…",ready:"麦克风已开启"}[status];
    el("rtModel").textContent = cloud ? "OpenAI Realtime · 云端" : "Qwen3-VL · 本机";
    start.hidden = el("rtConsent").hidden = !!job;
    start.disabled = busy || offline || rollback !== null;
    el("rtConsent").textContent =
      (cloud ? "发送至 OpenAI，按 API 用量计费。包含本句音频、" : "模型仅在本机运行。包含") +
      "本句转写、可见时的一张预览帧、最近三轮问答文字、阶段和版号。共享当前标签并授权麦克风，最多 5 分钟，编码时继续采集。请取得相关人员同意，避免展示隐私或密钥。";
    end.hidden = !job;
    if (!job) el("rtTime").textContent = "";
    el("rtStop").hidden = !job || !allowed("stop");
    el("rtStop").disabled = busy || offline;
    el("rtBody").hidden = el("rtFoot").hidden = !job || job.opening;
    el("rtNote").hidden = !job?.note || !!job.turn;
    el("rtNote").disabled = busy || offline || locked;
    el("rtNote").textContent = allowed("note") ? "用这句起草" : "记下这句";
    el("rtSaved").hidden = !job?.saved;
    el("rtSaved").querySelector("span").textContent = job?.saved ? "已保留 · " + job.saved : "";
    el("rtUse").disabled = !allowed("note") || locked || busy || offline || blocked();
    el("rtUndoPanel").hidden = rollback === null;
    el("rtConfirm").hidden = !allowed("undo") && !allowed("resume");
    el("rtConfirm").textContent = allowed("undo") ? "确认回退一版" : "确认返回上版";
    el("rtConfirm").disabled = locked || busy || offline || blocked();
  }

  return {
    sync, blocked,
    get active() { return !!session; },
    beforeAction(action) {
      if (!session) return true;
      if (action !== "stop" && blocked()) return false;
      if (["commit","discard","reset","listen","undo"].includes(action)) close("对话已结束");
      else if (action === "note") session.saved = session.note = "";
      else if (action === "stop") interrupt(session);
      return true;
    },
  };
}
