"use strict";

// Model text is display-only. Commands arrive as a separate local ASR event.
function setupRealtime({token, request, render, write, poll, recallMount, canOpenRecall, remount}) {
  const el = id => document.getElementById(id);
  const panel = el("rtPanel"), start = el("rtStart"), end = el("rtEnd"), canvas = el("rtFrame");
  const recall = el("rtRecall"), reload = el("rtRemount");
  const heard = el("rtHeard"), reply = el("rtReply"), latency = el("rtLatency"), scope = el("rtScope");
  const original = el("rtOriginal"), result = el("rtResult"), detail = el("rtDetail");
  const tts = makeDialogueSpeaker();
  const progress = makeSpokenProgress(tts);
  const mic = el("rtMic"), level = el("rtLevel"), announce = el("voiceProgress");
  const hint = el("rtHint"), db = el("rtDb"), submit = el("rtSubmit"), test = el("rtTest");
  const probe = el("rtProbe"), devices = el("rtDevices"), device = el("rtDevice"), source = el("rtSource");
  const retry = el("rtRetry"), read = el("rtRead");
  const external = el("rtSpeaker"), replay = el("rtReplay");
  const pace = el("rtPause"), live = el("rtLive"), caption = el("rtCaption");
  const collect = el("rtCollect"), rows = el("rtNotes"), organize = el("rtOrganize"), clear = el("rtClear");
  const selected = job => job.notes.filter(row => row.box.checked).map(row => row.text);
  const hasNotes = action => !!(session?.notes && (session.notes.length || session.turn || session.pending || session.gap) &&
    ["approve", "commit", "run"].includes(action));
  const auto = el("rtAuto"), tips = el("rtTips"), manualTips = tips.textContent;
  const hands = el("rtHandsFree"), challenge = el("rtChallenge"), voiceHint = el("rtVoiceAction");
  const prefer = el("rtPreferASR"), preference = el("rtPreferMode");
  const asrStatus = el("rtASRStatus");
  const compare = el("rtCompareOnly"), compareMode = el("rtCompareMode");
  compare.onchange = () => render();
  const emptyProject = () => state.phase === "IDLE" && !state.selected.length;
  let preferOnce = false;
  prefer.onchange = () => render();
  prefer.onclick = event => {
    if (!event.isTrusted || preference.hidden || session) return event.preventDefault();
    preferOnce = prefer.checked;
  };
  const modes = [collect, auto, hands];
  for (const mode of modes) mode.onchange = () => {
    preferOnce = false;
    if (mode.checked) for (const other of modes) if (other !== mode) other.checked = false;
    render();
  };
  const draftAction = job => job.hands && !state.selected.length ? "locate" : job.auto ? "clarify" : "local_spec";

  // Protected playback uses the existing track. Discard the old worklet and
  // pre-roll, then wait out the speaker tail before accepting any new input.
  function resumeAfterPlayback(job) {
    if (job !== session || !job.protected || job.resumeTimer) return;
    clearTimeout(job.cueTimer);
    job.resumeTimer = setTimeout(() => {
      if (!valid(job)) return;
      job.resumeTimer = null;
      job.protected = false;
      job.audio.pause(false);
      if (job === session) render();
    }, 650);
    hint.textContent = "朗读结束，即将恢复收音…";
    replay.disabled = true;
  }

  function pauseForSpeaker(job) {
    job.start = null;
    job.stopRevision = null;
    job.protected = true;
    job.audio.pause(true);
    level.value = 0;
    db.textContent = "";
    hint.textContent = "收音已暂停，可点「打断朗读」继续说。";
  }

  function readAnswer(job, text, protect = external.checked) {
    job.answer = {text, revision:state.revision};
    job.speechError = false;
    if (protect) {
      clearChallenge(job);
      pauseForSpeaker(job);
    }
    progress.answer(text, ok => {
      if (session !== job) return;
      job.speechError = !ok;
      resumeAfterPlayback(job);
      showVoice();
      queueMicrotask(() => { if (session === job) render(); });
    });
  }

  function canReplay(job) {
    return job.answer && job.answer.revision === state.revision && !blocked() && !job.turn &&
      !job.pending && !job.submitting && !job.challenge && !job.notes?.length &&
      !job.locked && !job.probe && rollback === null;
  }

  replay.onclick = event => {
    const job = session;
    if (!event.isTrusted || replay.hidden || replay.disabled || !job || !valid(job)) return;
    if (job.protected) {
      progress.silenceAnswer();
      resumeAfterPlayback(job);
    } else if (canReplay(job) && !tts.active) {
      readAnswer(job, job.answer.text, true);
    }
    render();
  };

  function respond(job, text) {
    if (!valid(job) || job.listening || job.turn || job.pending || job.notes?.length) return;
    reply.textContent = text;
    const unsafe = /先停下|停止|取消编码|结束对话|退出对话|回滚|回退|撤销|批准|确认|开干|提交|运行候选|整理[一以]下方案/.test(normalized(text));
    if (read.checked && !unsafe && !job.echo) {
      job.spoken = normalized(text);
      readAnswer(job, text);
    }
  }

  // Labels describe a single ordinary final, never a caption or an approval.
  // Row identity distinguishes two utterances with exactly the same words.
  function comparison(job, row = null, label = "", extra = "", second = "") {
    if (!row || row !== job.displayed) job.relisten = null;
    job.displayed = row;
    job.displayRevision = label ? state.revision : null;
    original.hidden = !row && !second;
    el("rtSecond").hidden = !second;
    el("rtRelisten").textContent = second;
    result.textContent = label || (row ? "待处理" : "");
    detail.textContent = row?.resolved ? "补全后　" + row.resolved + "　" + extra : extra;
  }

  function describe(job, pending) {
    const card = state.spec;
    if (state.phase !== "AWAITING_APPROVAL" || !card || state.transcript !== pending.text ||
        card.scope !== state.selected.join("\n") ||
        Object.keys(card).every(key => pending.before?.[key] === card[key])) {
      comparison(job, pending.row, "未更新", "", pending.second);
      return;
    }
    const value = card.question || card.behavior;
    // The regular reply often already contains the question or the behavior.
    comparison(job, pending.row, card.question ? "待补充" : "本机理解",
      state.clarification.includes(value) ? "" : value, pending.second);
  }

  function sameSelection(job, identity) {
    return job.auto && identity.revision === state.revision && state.selected.length &&
      identity.files === state.selected.join("\n") && draftAction(job) === "clarify";
  }

  function record(job, turn) {
    const text = turn.note, second = turn.relisten;
    if (second && !sameSelection(job, turn)) {
      reply.textContent = "方案或文件已变化，本句未记入，请再说一次。";
      return;
    }
    if (second?.decision === "repeat") {
      if (job.pending || job.listening) return;
      turn.repeat = "两次转写不一致，本句未记入。请再说一次，说明数字、单位或要保留的内容。";
      comparison(job, null, "待重说", "", second.text);
      reply.textContent = turn.repeat;
      return;
    }
    if (job.notes.length >= 12) {
      reply.textContent = "已满 12 句，这句未加入。请先整理或清空。";
      return;
    }
    const label = document.createElement("label"), box = document.createElement("input");
    box.type = "checkbox";
    box.checked = true;
    box.onchange = render;
    label.append(box, text);
    rows.append(label);
    rows.scrollTop = rows.scrollHeight;
    job.notes.push({text, box, label, resolved:turn.answer ? text : ""});
    if (job.auto) comparison(job, job.notes.at(-1));
    // Keep the original ledger intact. Only the next single automatic
    // clarification can use this suggestion, never a retry or location.
    if (second && job.notes.length === 1 && !job.pending && !job.listening && !job.held && allowed("clarify")) {
      job.relisten = {revision:turn.revision, files:turn.files, text:second.text};
    }
    reply.textContent = "已记下，请继续说。";
  }

  function syncASR(job) {
    const chosen = job ? job.preferASR : preferOnce && !preference.hidden;
    const check = job ? job.check : !compareMode.hidden && compare.checked;
    let status = "";
    if (check) status = "仅试用转写，不回答、不更新 Spec。";
    else if (job ? job.chat : !preference.hidden && auto.checked && emptyProject()) {
      status = "本机对话 · 可连续提问。未选文件，不更新 Spec。";
    } else if (chosen) {
      status = (job ? job.hands : hands.checked) && !state.selected.length ?
        "先用原始转写定位文件。定位完成后自动复听。" :
        !allowed("clarify") && state.phase === "IDLE" ?
          "文件还没选齐，请先选择前端和后端文件。" : "自动澄清 · 可直接补答数字或单位。";
    }
    if (chosen) status += " " + (job?.asrStatus || "FireRedASR2 · 长句自动分段复听，单轮最多 180 秒。");
    if (job?.gap) status += " " + job.gap.question + " 其余内容已保留。";
    asrStatus.hidden = !status;
    if (status !== asrStatus.textContent) asrStatus.textContent = status;
  }

  const validText = t => typeof t === "string" && t.trim() && Array.from(t).length <= 1500;
  const notices = {
    cancelled:"已取消补答，未更新需求。",
    changed:"已放下上一个问题，可以继续聊新话题。",
    conflict:"两次转写有差异，本句未采用。请只说明有分歧的条件。",
    unavailable:"没能完整复听这次补答，未更新需求。",
  };

  function showReading(job, data) {
    const other = data.asr_check ?? (data.asr_notice === "conflict" ? data.relisten?.text : undefined);
    if (other != null && !validText(other)) throw Error();
    const match = other ? other === heard.textContent : data.asr_match;
    const label = match === true ? "两份转写一致" : match === false ? "两份转写有差异" : "本句仅有原始转写";
    const count = data.asr_segments;
    job.asrStatus = (Number.isInteger(count) && count > 1 ? "FireRedASR2 已拼接 " + count + " 段，" :
      match == null ? "" : "FireRedASR2 已复听，") + label + "。";
    if (job.chat || job.check || data.asr_question || data.asr_notice) {
      comparison(job, null, data.asr_resolved ? "已补全" : label,
        data.asr_resolved || "", match ? "" : other);
      original.hidden = false;
    }
  }

  function askAgain(job, turn, data) {
    // Even a discarded question is terminal. Never fall through to chat TTS.
    turn.followup = true;
    job.answer = null;
    // A new utterance already in flight cannot be an answer to an unseen question.
    if (job.pending || job.listening || turn.possibleEcho || turn.revision !== state.revision) {
      if (data.asr_question) cancelTurn(job,turn.number);
      return;
    }
    showReading(job, data);
    if (data.asr_question) {
      if (data.asr_turn !== turn.number || !validText(data.asr_question)) throw Error();
      job.gap = {number:turn.number, revision:state.revision, files:state.selected.join("\n"), question:data.asr_question};
      turn.repeat = data.asr_question;
    } else {
      if (!Object.hasOwn(notices,data.asr_notice)) throw Error();
      turn.repeat = notices[data.asr_notice];
    }
    reply.textContent = turn.repeat;
  }

  function syncNotes(job, busy) {
    el("rtMode").hidden = !state.stream_notes || !!job;
    el("rtAutoMode").hidden = !state.stream_notes || !("clarification" in state) || !!job;
    el("rtHandsMode").hidden = !state.hands_free || !!job;
    preference.hidden = !!job || !state.mandarin_relisten || !state.stream_notes ||
      !(auto.checked && "clarification" in state || hands.checked && state.hands_free);
    if (preference.hidden) preferOnce = false;
    prefer.checked = preferOnce;
    compareMode.hidden = !(preferOnce && auto.checked && emptyProject());
    if (compareMode.hidden) compare.checked = false;
    panel.dataset.auto = String(!!job?.auto);
    syncASR(job);
    el("rtLedger").hidden = !job?.notes || job.check;
    if (!job?.notes || job.check) return;
    if (job.displayRevision != null && state.revision !== job.displayRevision) {
      comparison(job);
      heard.textContent = reply.textContent = "";
    }
    const pending = job.submitting;
    // write() may refresh state after losing a receipt. A poll alone can't
    // attribute that card or its reply to this request.
    if (pending && (!job.auto || pending.accepted) && state.revision > pending.revision &&
        !["SPEC_DRAFTING","STOPPING"].includes(state.phase)) {
      job.submitting = null;
      const received = job.auto ? state.clarification && state.revision === pending.revision+2 :
        state.phase === "AWAITING_APPROVAL" && state.transcript === pending.text;
      if (received && !state.error) {
        for (const row of job.notes.splice(0, pending.count)) row.label.remove();
        if (!job.auto) reply.textContent = "已整理，请核对 Spec。可继续口述订正。";
        else if (job.displayed === pending.row) {
          if (pending.row) describe(job, pending);
          respond(job, state.clarification);
        }
      } else if (job.auto) {
        job.held = true;
        if (job.displayed === pending.row) {
          const failed = state.error && state.revision === pending.revision+2;
          if (pending.row) comparison(job, pending.row, failed ? "整理失败" : "未更新");
          reply.textContent = "请核对记录后重试或清空。";
        }
      }
    }
    const notes = selected(job), size = Array.from(notes.join("")).length;
    const hold = busy || !!job.submitting;
    const ready = allowed(draftAction(job));
    for (const row of job.notes) row.box.disabled = hold;
    clear.disabled = hold || !job.notes.length || !!job.turn || job.listening;
    organize.disabled = hold || blocked() || !!job.turn || !!job.pending || !ready ||
      !notes.length || size > 2400;
    if (job.auto && size > 2400) job.held = true;
    organize.hidden = job.auto && !job.held;
    clear.hidden = job.auto && !job.notes.length;
    organize.textContent = job.auto ? "继续澄清" : "整理 Spec";
    tips.textContent = job.hands ? "可直接补充或改口。待处理的口述会阻止批准。结束对话会撤销语音授权。" :
      job.auto ? "完整口述自动更新下方 Spec。可直接回答或改口，只有点击批准才交给 Codex。" : manualTips;
    const latest = state.spec;
    el("rtCount").textContent = job.submitting ? "本机整理中…" : size > 2400 ? "超过 2400 字，请取消部分勾选" :
      job.hands && !ready ? job.notes.length ? "有未处理的口述，请核对记录" : "等待下一轮" :
      !ready ? "请先选齐文件并等待任务结束" :
      job.hands && !state.selected.length && !job.notes.length ? state.location?.candidates?.length ?
        "查看下方候选，可说“选第一个”或“取消选择”" : "说说你的需求，我会在本机定位相关文件" :
      job.auto && !job.notes.length ? latest?.question ? "等待补充" :
        latest ? "请核对下方 Spec" : "说说你想改什么" :
      "已选 " + notes.length + " / " + job.notes.length + " 句 · " + size + " 字";
    if (job.auto && !job.held && !organize.disabled && !job.scheduled) {
      job.scheduled = true;
      queueMicrotask(() => {
        job.scheduled = false;
        if (session === job && !job.held) submitNotes(job);
      });
    }
  }

  async function submitNotes(job) {
    if (!job?.notes || job.check || !valid(job) || organize.disabled) return;
    const notes = selected(job), action = draftAction(job);
    const row = job.displayed?.box.checked ? job.displayed : null;
    if (job.auto && (job.displayed !== row || job.displayRevision != null)) comparison(job, row);
    const candidate = job.relisten;
    job.relisten = null;
    let second = "";
    if (candidate && row && job.notes.length === 1) {
      if (!sameSelection(job, candidate)) {
        job.notes.pop().label.remove();
        comparison(job);
        reply.textContent = "方案或文件已变化，本句未记入，请再说一次。";
        render();
        return;
      }
      second = candidate.text;
      notes[0] = second;
      comparison(job, row, "", "", second);
    }
    const pending = job.submitting = {revision:state.revision, count:job.notes.length, text:notes.join("\n"), row, second,
      before:state.spec};
    job.held = false;
    pending.accepted = await write(action, {notes});
    if (!valid(job) || job.submitting !== pending) return;
    if (!pending.accepted) {
      job.held = true;
      job.submitting = null;
      if (row && job.displayed === row) comparison(job, row, "未核实");
      if (!job.auto || job.displayed === row) reply.textContent = "请核对记录和当前 Spec，未自动重试。";
    }
    render();
  }
  organize.onclick = event => { if (event.isTrusted) submitNotes(session); };
  clear.onclick = event => {
    if (!event.isTrusted || clear.disabled || !session?.notes) return;
    rows.replaceChildren();
    session.notes.length = 0;
    session.held = false;
    comparison(session);
    heard.textContent = reply.textContent = "";
    render();
  };

  function clearCaption() {
    live.hidden = true;
    caption.textContent = "";
  }

  // Partials share the final turn number but can never enter its event parser.
  function startCaption(job) {
    const number = ++job.sequence;
    const abort = new AbortController();
    let pending = [], size = 0, index = 0, busy = false;
    const label = el("rtCaptionLabel");
    live.hidden = false;
    caption.textContent = "";
    label.textContent = "实时字幕 · 待校对";
    const current = () => !abort.signal.aborted && valid(job);
    function stop() {
      abort.abort();
      pending = [];
      size = 0;
    }
    function fail() {
      if (!current()) return;
      stop();
      label.textContent = "实时字幕暂停 · 说完后仍会校对";
    }
    async function send() {
      busy = true;
      const body = new Blob(pending);
      pending = [];
      size = 0;
      const timer = setTimeout(fail,3000);
      try {
        const data = await request("/realtime/caption", {
          method:"POST", redirect:"error", signal:abort.signal, body,
          headers:{"Content-Type":"application/octet-stream","X-Lab-Session":job.sid,
            "X-Lab-Turn":String(number),"X-Lab-Chunk":String(++index)},
        });
        if (!current()) return;
        if (typeof data.caption !== "string") return fail();
        if (caption.textContent !== data.caption) {
          caption.textContent = data.caption;
          caption.scrollTop = caption.scrollHeight;
        }
      } catch { fail(); }
      finally {
        clearTimeout(timer);
        busy = false;
        if (size && current()) send();
      }
    }
    return {
      push(data) {
        if (!current()) return;
        size += data.byteLength;
        if (size > 64000) return fail();
        pending.push(data);
        if (!busy) send();
      },
      finish() {
        stop();
        label.textContent = "本机正在校对…";
        job.stream = null;
        return number;
      },
      discard() {
        stop();
        job.stream = null;
        if (index) cancelTurn(job,number);
      },
    };
  }

  function forgetDevices() {
    devices.hidden = true;
    source.textContent = "";
    device.options.length = 1;
  }
  async function showDevices(job, label) {
    source.textContent = "网站已获授权 · " + label;
    devices.hidden = false;
    try {
      const inputs = await navigator.mediaDevices.enumerateDevices();
      if (!valid(job)) return;
      const previous = device.value;
      device.options.length = 1;
      for (const input of inputs) {
        if (input.kind === "audioinput" && input.deviceId && input.deviceId !== "default") {
          device.add(new Option(input.label || "输入 " + device.length, input.deviceId));
        }
      }
      if (previous) {
        device.value = previous;
        if (!device.value) {
          device.add(new Option("上次选择的设备已断开", previous));
          device.value = previous; // Don't silently substitute another microphone.
        }
      }
    } catch { /* An authorized track still works if the device list is unavailable. */ }
  }
  device.onchange = () => { source.textContent = "下次检测或开麦时使用所选设备。"; };
  let state, session, message = "", rollback = null, releasing = false;
  announce.checked = false;
  announce.onchange = () => {
    progress.enable(announce.checked);
    showVoice();
  };
  function showVoice() {
    el("rtVoice").textContent = !tts.available ? "未检测到本机中文声音，仅显示文字" :
      session?.speechError ? "朗读失败，可点「完整重听」。" :
      session?.echo ? "可能有回声，已暂停朗读回答。可继续说话。" :
      announce.checked ? "本机中文 · 只播任务阶段" : "本机中文可用";
  }
  read.onchange = () => {
    if (!session) return;
    session.echo = false;
    session.overlaps = 0;
    session.heardAt = -Infinity;
    if (!read.checked) progress.silenceAnswer();
    render();
  };
  window.speechSynthesis?.addEventListener?.("voiceschanged", showVoice);
  test.onclick = event => {
    if (!event.isTrusted || test.hidden || session || document.hidden || test.disabled) return;
    progress.interrupt();
    tts.speak("这是本机语音。", {
      onStart: () => { test.textContent = "正在试听…"; },
      onFinish: ok => { test.textContent = ok ? "再次试听" : "起播失败，重试"; },
    });
  };
  submit.onclick = event => {
    const job = session;
    if (event.isTrusted && job?.listening && !submit.hidden && valid(job)) job.audio.submit();
  };
  retry.onclick = event => {
    const job = session;
    if (!event.isTrusted || retry.hidden || !job || !valid(job)) return;
    // Keep this grant and track, discard the current utterance and late worklet
    // messages. Never retry an HTTP request or cancel the background task.
    clearChallenge(job);
    interrupt(job);
    if (job.recall) {
      forgetHint(job);
      job.video.clearRecall();
    }
    if (job.gap) cancelTurn(job,job.gap.number);
    job.gap = job.pending = null;
    job.stream?.discard();
    clearCaption();
    job.audio.pause(true);
    job.audio.pause(false);
    if (!valid(job)) return;
    job.listening = job.over = false;
    job.overlaps = 0;
    job.note = "";
    comparison(job);
    clearFrame();
    heard.textContent = latency.textContent = scope.textContent = "";
    job.asrStatus = "";
    reply.textContent = "已丢弃当前这句，请重新说。";
    render();
  };

  function quiet() {
    test.textContent = "试听本机语音";
    announce.checked = false;
    progress.enable(false);
    progress.interrupt();
  }
  const post = (path, data) => request("/realtime/" + path, {
    method:"POST", redirect:"error", keepalive:path === "close",
    headers:{"Content-Type":"application/json"}, body: JSON.stringify(data),
  });
  const allowed = action => state.actions.includes(action);
  const blocked = () => !!(session?.recall || session?.opening || session?.listening || session?.probe || session?.protected);
  const canTalk = s => !s.dev_pending &&
    !["LISTENING","COMMITTED","ROLLED_BACK"].includes(s.phase) &&
    !(s.phase === "FAILED" && !s.actions.includes("resume"));

  const usable = s => s.realtime && s.iteration && s.dev_url && s.phase !== "IDLE" && canTalk(s);
  const audioAllowed = s => s.realtime === "local" && s.voice_scope && canTalk(s);
  const recallScope = s => usable(s) && s.realtime === "local" && s.phase === "PREVIEW_ALIGN" &&
    !s.dev_pending && !!s.vite && !s.decoding;
  const samePreview = (job, s) => recallScope(s) && job.frame === el("live") &&
    job.initialRevision === s.revision && job.branch === s.branch && job.url === s.dev_url &&
    recallMount(job.frame, s);
  reload.onclick = event => {
    if (!event.isTrusted || reload.hidden || reload.disabled || !canOpenRecall() || !recallScope(state)) return;
    if (window.confirm("重载会清空预览中尚未保存的输入。重载后仍需单独授权回看。继续吗？")) remount();
  };

  const commands = {approve:"确认编码", run:"确认运行", commit:"确认提交"};
  const enableVoice = "请结束对话，勾选「本次允许语音确认」，再点「只开麦 · 允许语音确认」。";
  function availableAction() {
    if (state.phase === "AWAITING_APPROVAL" && allowed("approve") && state.spec && !state.spec.question) return "approve";
    if (state.phase === "AWAITING_RUN" && allowed("run") && state.candidate && !el("candidate").hidden) return "run";
    if (state.phase === "PREVIEW_ALIGN" && allowed("commit") && state.diff && state.dev_url &&
        el("live")?.src === state.dev_url) return "commit";
    return "";
  }

  function readyAction(job, turn) {
    if (!job.hands || job.locked || job.echo || tts.recent || blocked() || rollback !== null ||
        job.gap || job.pending || job.submitting || job.notes.length || (job.turn && job.turn !== turn)) return "";
    return availableAction();
  }

  function clearChallenge(job) {
    job.challenge = null;
    challenge.hidden = true;
    challenge.textContent = "";
  }

  function questionHint(question) {
    // Keep model text in the card. Only fixed instructions belong in the approval panel.
    if (/最多允许多少个字符|最多几个字符/.test(question))
      return "请先回答追问，直接说最多允许几个字符。";
    if (/怎样验证|怎么验证|如何验证|怎样判断/.test(question))
      return "请先回答追问，说出你要试的操作和预期结果，例如哪些输入应成功、哪些应被拒绝。";
    return "请先回答卡片上的追问。回答后再查看更新的方案。";
  }

  function voiceInstruction(job, turn) {
    if (job.gap) return "请先补答或丢弃待补条件，暂不接受确认。";
    if (job.challenge && job.protected) return "请等收音恢复，再复述屏幕上的口令。";
    if (job.challenge) return "30 秒内，下一句复述完整口令，数字逐位读。";
    if (job.echo) return "疑似回声，语音确认已暂停。请戴耳机后重新勾选朗读回答。";
    if (job.protected || tts.recent) return "请等朗读结束并显示确认提示后再说口令。";
    if (job.notes.length && allowed("run")) return "有未处理记录，请先清空或拒绝候选。";
    if (job.notes.length || job.submitting) return "还有待处理的口述，暂不接受确认。";
    if (state.spec?.question) return questionHint(state.spec.question);
    if (!state.selected.length) return state.location?.candidates?.length ?
      "核对下方候选，可说“选第一个”或“取消选择”。" : "直接说需求，本机自动定位文件并追问。";
    switch (readyAction(job, turn)) {
      case "approve":
        return "查看 Spec 和全部文件。若允许发送源码至 Codex 订阅" + (state.api_entry ? "" : "并运行项目") + "，请单独说“确认编码”。";
      case "run": return "核对本轮 Diff 和完整 API，允许本机执行后说“确认运行”。";
      case "commit": return "核对预览和累计 Diff，满意后说“确认提交”，仅写入本地任务分支。";
      default: return "等待任务就绪或语音结束。";
    }
  }

  function syncApproval(job) {
    const panel = el("rtApproval");
    panel.hidden = !state.hands_free || !job || job.probe || job.opening || job.check || job.chat;
    if (panel.hidden) return;
    panel.classList.toggle("inactive", !job.hands);
    if (!job.hands) {
      const mode = job.auto ? "自动追问" : job.notes ? "连续记录" : "普通对话";
      const text = mode + " · 本次未开启语音确认。" +
        (job.notes?.length ? "请先处理未整理的口述。" : enableVoice);
      if (voiceHint.textContent !== text) voiceHint.textContent = text;
      return;
    }
    const pending = job.challenge;
    if (pending && (pending.revision !== state.revision || pending.action !== availableAction() ||
        performance.now() >= pending.until)) {
      clearChallenge(job);
      reply.textContent = "上次确认已失效，请重新核对。";
    }
    const text = "语音确认 · rev " + state.revision + "　" + voiceInstruction(job);
    if (voiceHint.textContent !== text) voiceHint.textContent = text;
  }

  // The first syllables and the final response must belong to the same
  // idle review. A queued utterance can refine the Spec, never approve it.
  function eligible(job, turn) {
    const start = turn.start;
    return start && !turn.overlaps && !turn.possibleEcho && start.action === readyAction(job, turn) &&
      start.revision === turn.revision && turn.revision === state.revision &&
      start.challenge === job.challenge && (!start.challenge || performance.now() < start.challenge.until);
  }

  // Only fixed cues. No approval data enters the answer, replay or TTS text.
  function approvalCue(job, turn, stage) {
    if (!valid(job) || !job.hands || !read.checked || !external.checked || job.echo ||
        job.start !== turn.start || job.last !== turn.number || job.turn || job.pending ||
        job.notes.length || job.submitting || blocked() || tts.active || !tts.available) return;
    const text = stage === "prompt" ? "请看屏幕，稍后复述。" :
      stage === "EXECUTING" ? "已开始编码。" :
      stage === "RUNNING_PREVIEW" ? "正在准备预览。" : "";
    if (!text) return;
    pauseForSpeaker(job);
    // A stalled synthesizer must not monopolize the 30 s challenge window.
    job.cueTimer = setTimeout(() => {
      if (session !== job || !job.protected || job.resumeTimer) return;
      progress.silenceAnswer();
      resumeAfterPlayback(job);
    }, 4500);
    progress.answer(text, () => resumeAfterPlayback(job));
    render();
  }

  function finishApproval(job, turn, receipt) {
    const pending = job.challenge;
    const displayed = pending && !challenge.hidden && pending.number+1 === turn.number;
    const ok = receipt && turn.authorized && eligible(job, turn) &&
      turn.start.action === receipt.action;
    clearChallenge(job);
    if (!receipt) return;
    heard.textContent = "";
    if (ok && receipt.control === "challenge" && !pending) {
      job.challenge = {action:receipt.action, revision:turn.revision, number:turn.number, until:performance.now()+30000};
      challenge.textContent = commands[receipt.action] + " " + receipt.code;
      challenge.hidden = false;
      reply.textContent = "请核对屏幕上的操作与数字。";
      approvalCue(job, turn, "prompt");
    } else if (ok && receipt.control === "confirmed" && displayed && pending.action === receipt.action) {
      reply.textContent = "正在核对语音确认…";
      const voice = {session:job.sid, turn:turn.number, revision:turn.revision, proof:receipt.proof};
      write(receipt.action, {}, voice).then(success => {
        if (job !== session || job.last !== turn.number) return;
        reply.textContent = success ? "已收到确认。" : "未收到确认回执，请先核对当前状态，不会自动重试。";
        if (success && state.revision === turn.revision + 1 &&
            ((receipt.action === "approve" && state.phase === "EXECUTING") ||
             (receipt.action === "run" && state.phase === "RUNNING_PREVIEW"))) {
          approvalCue(job, turn, state.phase);
        }
      });
    } else reply.textContent = "语音确认未通过，请核对当前状态后重新说出动作。";
  }

  function clearFrame() { canvas.width = canvas.height = 0; }

  function forgetHint(job) {
    clearTimeout(job.hintTimer);
    job.hint = null;
  }

  function cancelTurn(job, number) {
    // Only a later cancellation can supersede this barrier. The server
    // cancels all turns up to the given number, including a pending question.
    job.cancelling = post("cancel", {session:job.sid, turn:number}).then(() => true, () => false);
  }

  function interrupt(job) {
    progress.interrupt();
    resumeAfterPlayback(job);
    const turn = job.turn;
    if (!turn) return;
    job.turn = null;
    forgetHint(turn);
    clearTimeout(turn.timer);
    turn.abort.abort();
    if (turn.sent) cancelTurn(job,turn.number);
  }

  async function release(job) {
    releasing = true;
    try {
      const grant = job.sid ? {session:job.sid} : await job.grant.catch(() => null);
      if (grant) await post("close", grant);
    } catch {
      message = "未确认会话关闭，未重发。请核对连接。";
    } finally {
      releasing = false;
      render();
    }
  }

  function close(reason) {
    const job = session;
    if (!job) return;
    session = null;
    if (job.hands) hands.checked = false;
    clearChallenge(job);
    rows.replaceChildren();
    el("rtCount").textContent = "";
    job.gap = job.pending = job.notes = job.submitting = null;
    comparison(job);
    message = reason;
    clearInterval(job.timer);
    clearTimeout(job.resumeTimer);
    clearTimeout(job.cueTimer);
    clearTimeout(job.stopProbe);
    forgetHint(job);
    interrupt(job);
    job.stream?.discard();
    clearCaption();
    job.audio?.close();
    if (!devices.hidden) source.textContent = "麦克风已关闭";
    job.video?.close();
    if (job.grant) release(job);
    level.value = 0;
    hint.textContent = db.textContent = "";
    clearFrame();
    heard.textContent = reply.textContent = latency.textContent = scope.textContent = "";
    el("rtSaved").querySelector("span").textContent = "";
    rollback = null;
  }

  function finish(job, reason="对话已结束") {
    if (!job || session !== job) return;
    quiet();
    close(reason);
    render();
  }

  function valid(job) {
    if (job !== session) return false;
    if (document.hidden || !navigator.onLine || performance.now() >= job.deadline) {
      finish(job,"授权已结束，请重新开启。");
      return false;
    }
    if (job.recall && (!samePreview(job,state) || (job.videoReady && !job.video.recallValid()))) {
      finish(job,"预览已变化，回看和麦克风已关闭。");
      return false;
    }
    return true;
  }

  function tick(job) {
    if (!valid(job)) return;
    if (job.hands) syncApproval(job);
    const left = Math.max(0, Math.ceil(((job.probeUntil || job.deadline) - performance.now()) / 1000));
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
      case "ignored":
        if (!turn.transcribed) heard.textContent = "";
        // This turn spent the previous challenge, even if it was just an
        // acknowledgement. Don't ask the user to repeat an obsolete code.
        if (job.hands) clearChallenge(job);
        reply.textContent = job.hands ? "未执行，方案不变。" + voiceInstruction(job, turn) :
          state.hands_free ? "当前对话不能语音确认，未执行。" +
            (job.notes?.length ? "请先处理未整理的口述。" : enableVoice) :
          "控制口令不记入需求，请在页面核对后操作。";
        break;
      case "end": return finish(job);
      case "status": reply.textContent = (turn.version ? "第 " + turn.version + " 版，" : "") + data.status + "。"; break;
      case "stop":
        if (allowed("stop") && turn.revision === state.revision &&
            (job.provider !== "local" || turn.stopRevision === state.revision)) {
          reply.textContent = "已请求停止，请核对后台状态。";
          write("stop");
        } else reply.textContent = "原任务已变化或没有可停止的任务。";
        break;
      case "rollback": confirmRollback(); reply.textContent = "请核对回滚范围并手动确认。"; break;
      default: reply.textContent = "没有听清，请再说一遍。";
    }
  }

  function rgb(pixels = canvas.getContext("2d").getImageData(0,0,canvas.width,canvas.height).data) {
    const out = new Uint8Array(pixels.length / 4 * 3);
    for (let i=0,j=0; i<pixels.length; i+=4) {
      out[j++]=pixels[i]; out[j++]=pixels[i+1]; out[j++]=pixels[i+2];
    }
    return out;
  }

  function normalized(text) { return text.replace(/[\p{P}\s]/gu,""); }

  async function speak(job, pcm, when, partial = false) {
    if (!valid(job)) return;
    job.listening = false;
    if (job.recall && (partial || pcm.byteLength > 12*32000 || !job.hint || performance.now() >= job.hintUntil)) {
      return finish(job,"回看只接受短问，已清除画面并关麦。");
    }
    const take = {pcm, when, partial, revision:job.revision, stopRevision:job.stopRevision,
      files:job.files, version:job.version, start:job.start,
      number:job.stream?.finish() ?? ++job.sequence, overlaps:job.overlaps};
    if (job.notes && job.turn) {
      // Serialize final recognition without interrupting the next live caption.
      if (!job.pending) job.pending = take;
      else reply.textContent = "校对还没跟上，最后一句未记下，请稍后重说。";
      render();
      return;
    }
    return sendTurn(job, take);
  }

  function postHint(job, turn, pcm) {
    if (!turn.hint || performance.now() >= turn.hintUntil) throw Error();
    const {kind, frame} = turn.hint;
    forgetHint(turn);
    scope.textContent = "第 " + turn.version + " 版 · 只读回看 · " + (frame ? "一张候选图" : "未发送画面");
    turn.sent = true;
    return fetch("/realtime/turn", {
      method:"POST", redirect:"error", signal:turn.abort.signal,
      body:frame ? new Blob([pcm,rgb(frame.data)]) : pcm,
      headers:{"Content-Type":"application/octet-stream","X-Lab-Token":token,
        "X-Lab-Session":job.sid,"X-Lab-Turn":String(turn.number),"X-Lab-Revision":String(turn.revision),
        "X-Lab-Recall":kind,"X-Lab-Width":String(frame?.width || 0),"X-Lab-Height":String(frame?.height || 0)},
    });
  }

  // This response never enters the ordinary command, playback or drafting paths.
  // Keep even a complete delta off screen until the server and mount agree.
  async function recallReply(job, turn, result, current, when) {
    if (!result.ok || result.headers.get("Content-Type") !== "application/x-ndjson") throw Error();
    const raw = await result.text();
    if (!current()) return;
    if (!raw.endsWith("\n") || raw.length > 8192) throw Error();
    const events = raw.trimEnd().split("\n").map(line => JSON.parse(line));
    if (events.length === 1 && events[0].control === "end") return finish(job);
    const [first, second, last] = events;
    const controlOnly = events.length === 1 && ["ignored","unclear"].includes(first.control);
    if (!controlOnly && (events.length !== 3 || !first.heard || first.phase !== "PREVIEW_ALIGN" ||
        first.iteration !== turn.version || typeof second.delta !== "string" || last.done !== true)) throw Error();
    const latest = await request("/state", {signal:turn.abort.signal, cache:"no-store", redirect:"error"});
    if (!current()) return;
    if (!samePreview(job,latest)) return finish(job,"预览版本已变化，回看已结束。");
    heard.textContent = controlOnly ? "" : first.heard;
    reply.textContent = controlOnly ? "只读回看未执行操作。请问“刚才那个”。" : second.delta;
    latency.textContent = "完整回答 " + Math.round(performance.now()-when) + " ms";
  }

  async function sendTurn(job, {pcm, when, partial, ...identity}) {
    if (!valid(job)) return;
    job.last = identity.number;
    comparison(job);
    const turn = job.turn = {...identity, abort:new AbortController()};
    if (job.recall) {
      // Bind before the first await, even when a previous cancellation is pending.
      turn.hint = job.hint;
      turn.hintTimer = job.hintTimer;
      turn.hintUntil = job.hintUntil;
      job.hint = job.hintTimer = null;
    }
    const current = () => valid(job) && job.turn === turn;
    turn.timer = setTimeout(() => {
      if (current()) finish(job,"本轮超时，对话已结束。");
    }, job.preferASR && pcm.byteLength > 12*32000 && !partial ? 80000 : 30000);
    render();
    let first, complete = false, unclear = false, ignored = false, receipt;
    try {
      if (job.cancelling) {
        const barrier = job.cancelling;
        const ok = await barrier;
        if (!current()) return;
        if (!ok || barrier !== job.cancelling) {
          finish(job,"未确认上一句已丢弃，对话结束，本句未发送。");
          return;
        }
        job.cancelling = null;
      }
      if (job.recall) {
        if (!current()) return;
        const result = await postHint(job,turn,pcm);
        if (current()) await recallReply(job,turn,result,current,when);
        return;
      }
      const frame = !partial && job.video?.visible() ? await job.video.capture() : null;
      if (!current()) return;
      if (!partial && !job.audioOnly && state.iteration !== turn.version) {
        reply.textContent = "后台版本已变化，请再说一次。";
        return;
      }
      const body = frame ? new Blob([pcm,rgb()]) : pcm;
      scope.textContent = partial ? "超长 · 仅本机转写" : job.audioOnly ? "只开麦 · 未共享画面" :
        "第 " + turn.version + " 版 · " + (frame ? "已取预览帧" : "预览不可见，仅语音");
      turn.authorized = !job.gap && !partial && pcm.byteLength <= 8*32000 && !!eligible(job, turn);
      const usePreferred = job.preferASR && !job.chat && !job.check && !partial &&
        !job.notes.length && !job.submitting && !job.challenge && !job.pending && !job.listening &&
        allowed("clarify") && sameSelection(job, turn);
      if (job.gap) {
        if (!partial && !usePreferred && !job.chat) {
          finish(job,"补答条件已变化，对话已结束，本句未记入。");
          return;
        }
        if (!partial) turn.answer = job.gap.number;
        job.gap = null;
      }
      turn.sent = true;
      const result = await fetch("/realtime/turn", {
        method:"POST", redirect:"error", signal:turn.abort.signal, body,
        headers:{"Content-Type":"application/octet-stream","X-Lab-Token":token,
          ...(partial ? {"X-Lab-Partial":"1"} : job.notes ? {"X-Lab-Notes":"1"} : {}),
          ...(usePreferred ? {"X-Lab-Prefer-ASR":"1"} : {}),
          ...(job.chat && !partial ? {"X-Lab-ASR-Chat":"1"} : {}),
          ...(turn.answer ? {"X-Lab-ASR-Answer":String(turn.answer)} : {}),
          ...(job.check && !partial ? {"X-Lab-ASR-Check":"1"} : {}),
          ...(turn.authorized ? {"X-Lab-Voice":"1"} : {}),
          "X-Lab-Session":job.sid,"X-Lab-Turn":String(turn.number),"X-Lab-Revision":String(state.revision),
          "X-Lab-Width":String(frame?.width || 0),"X-Lab-Height":String(frame?.height || 0)},
      });
      if (result.status === 409 && current()) {
        finish(job,"阶段或授权已变化，对话结束，本句未重发。");
        return;
      }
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
          if (!turn.transcribed && !job.stream) clearCaption();
          if (partial) {
            if (typeof data.partial !== "string") throw Error();
            complete = true;
            heard.textContent = data.partial;
            reply.textContent = data.partial ?
              "仅保留前 " + (state.stream_notes ? STREAM_TURN_SECONDS : LOCAL_TURN_SECONDS) + " 秒的转写，尾部未识别。本句未执行操作，可继续说。" :
              "未能恢复超长语句，请分段说。";
            continue;
          }
          if (data.control === "challenge" || data.control === "confirmed") {
            const validValue = data.control === "challenge" ?
              typeof data.code === "string" && /^\d{4}$/.test(data.code) :
              typeof data.proof === "string" && /^[a-f0-9]{48}$/.test(data.proof);
            if (!validValue || Object.keys(data).length !== 3 || !Object.hasOwn(commands,data.action) ||
                !job.hands || turn.transcribed) throw Error();
            complete = true;
            receipt = data;
          } else if (data.heard) {
            turn.transcribed = true;
            if (job.check && (job.pending || job.listening)) continue;
            if (job.provider === "local") {
              // Even long echo fragments can pass the voice detector. Break
              // the output→input cycle without silencing the user's mic.
              const now = performance.now();
              const phrase = normalized(data.heard);
              const prefix = turn.overlaps && phrase && normalized(reply.textContent).startsWith(phrase);
              turn.possibleEcho = !!(prefix || (job.auto && turn.overlaps && phrase &&
                (job.spoken?.includes(phrase) || (job.spoken && phrase.includes(job.spoken)))));
              if (read.checked && (job.overlaps >= 2 ||
                  turn.possibleEcho || (phrase && phrase === normalized(heard.textContent) && now - job.heardAt < 8000))) {
                job.echo = true;
                read.checked = false;
                showVoice();
              }
              job.heardAt = now;
            }
            reply.textContent = "";
            heard.textContent = data.heard;
            if (!partial && (usePreferred || job.chat || job.check) && !job.pending && !job.listening) {
              job.asrStatus = pcm.byteLength > 12*32000 ? "正在分段复听，完成后自动拼接…" : "正在本机复听…";
              syncASR(job);
            }
            if (!job.notes) el("rtStatus").textContent = "正在回答…";
          }
          else if (data.control) {
            complete = true;
            job.asrStatus = "";
            unclear = data.control === "unclear";
            ignored = data.control === "ignored";
            if (unclear) heard.textContent = "";
            // Auto mode already compares the final transcript to what we
            // spoke. Overlap alone must not swallow a genuine stop or end.
            const interrupted = job.auto && turn.transcribed &&
              (data.control === "stop" || data.control === "end");
            if (job.check && data.control !== "end") {
              reply.textContent = unclear ? "没有听清，请再说一遍。" : "仅试用转写，控制口令未执行。";
            } else if (job.notes && (turn.possibleEcho || (turn.overlaps && !interrupted))) {
              reply.textContent = "疑似回声，未执行。";
            } else if (job.auto && data.control === "organize") {
              reply.textContent = "方案会随口述更新，请核对下方 Spec。";
            } else if (job.notes && data.control === "organize") {
              turn.organize = turn.transcribed && turn.revision === state.revision;
            } else control(job, turn, data);
            if (!current()) return;
          } else if (data.asr_question || data.asr_notice) {
            if (!data.done || !turn.transcribed || first || !(job.chat || usePreferred)) throw Error();
            complete = true;
            askAgain(job, turn, data);
          } else if (job.notes) {
            if (!data.done || !turn.transcribed) throw Error();
            complete = true;
            if (job.check) {
              if (!job.pending && !job.listening && turn.revision === state.revision) showReading(job,data);
              continue;
            }
            if (job.preferASR && !job.pending && !job.listening && state.selected.length) {
              if (usePreferred) showReading(job,data);
              else job.asrStatus = "本句未使用首选模式。";
            }
            if (turn.answer || data.asr_resolved != null) {
              if (!turn.answer || !validText(data.asr_resolved) || !sameSelection(job, turn) || data.relisten) throw Error();
              turn.note = data.asr_resolved;
            } else turn.note = heard.textContent;
            if (job.auto && data.relisten != null) {
              const {text, decision} = data.relisten;
              if (!validText(text) || !["use","repeat"].includes(decision)) throw Error();
              turn.relisten = data.relisten;
            }
          } else if (typeof data.delta === "string") {
            if (!first) {
              first = Math.round(performance.now()-when);
              latency.textContent = "首段 " + first + " ms";
            }
            reply.textContent += data.delta;
            const box = reply.closest(".rt-text");
            box.scrollTop = box.scrollHeight;
          } else if (data.done && first && heard.textContent) {
            complete = true;
            if (job.chat) {
              if (turn.answer && !validText(data.asr_resolved)) throw Error();
              showReading(job,data);
            } else if (!turn.possibleEcho && Array.from(heard.textContent).length <= 500) job.note = heard.textContent;
            const t = data.tokens;
            if (t) latency.textContent += " · " + t.input_tokens + " 输入 / " + t.output_tokens + " 输出 token";
          } else throw Error();
        }
      }
      if (!current()) return;
      if (!complete || lines) throw Error();
      if (!turn.possibleEcho && !unclear) job.answer = null;
      if (turn.transcribed && !job.pending && !job.listening) {
        const box = reply.closest(".rt-text");
        box.scrollTop = box.scrollHeight;
      }
      if (job.notes || turn.followup) {
        if (turn.note) {
          if (turn.possibleEcho || (!job.auto && turn.overlaps)) reply.textContent = "疑似回声，未记入需求。";
          else record(job, turn);
        }
        return;
      }
      // Do not read a model-generated stop command back into an open microphone.
      const unsafe = /先停下|停止编码|停止任务|停止后台任务|停止生成代码|取消编码/.test(reply.textContent.replace(/[\s，。！？,.!?]/g,""));
      if (partial || unsafe || ignored || (job.provider === "local" && (!read.checked || unclear))) scope.textContent += " · 仅文字";
      else if (job.provider === "local") readAnswer(job, reply.textContent);
      else progress.answer(reply.textContent, ok => {
        if (!ok && session === job && job.last === turn.number) scope.textContent += " · 语音起播失败，仅文字";
      });
    } catch {
      if (current()) finish(job,"本轮未收到完整结果，对话已结束，未重发。");
    } finally {
      forgetHint(turn);
      clearTimeout(turn.timer);
      if (job.turn === turn) {
        job.turn = null;
        if (session === job) {
          if (job.hands) finishApproval(job, turn, receipt);
          if (!job.stream) clearCaption();
          if (turn.repeat) respond(job, turn.repeat);
          render();
          if (job.challenge) el("rtApproval").scrollIntoView({block:"nearest"});
          if (job.pending) {
            const next = job.pending;
            job.pending = null;
            sendTurn(job, next);
          } else if (turn.organize && !job.listening && turn.revision === state.revision) {
            if (organize.disabled) reply.textContent = "暂时无法整理，请核对勾选和任务状态。";
            else submitNotes(job);
          }
        }
      }
    }
  }

  start.onclick = mic.onclick = probe.onclick = recall.onclick = async event => {
    const button = event.currentTarget, recalling = button === recall, audioOnly = button !== start && !recalling;
    if (state?.recall_trial && !recalling) return;
    if (!event.isTrusted || session || releasing || button.hidden || button.disabled || document.hidden ||
        !navigator.onLine || !(audioOnly ? audioAllowed(state) : usable(state))) return;
    const frame = el("live"), stage = el("stage");
    if (!audioOnly && !frame) return;
    if (recalling) {
      if (!canOpenRecall() || !recallScope(state) || !recallMount(frame,state) || modes.some(mode => mode.checked)) return;
      quiet();
    }
    if (state.realtime === "openai" && !window.confirm(el("rtConsent").textContent + " 确认外发并使用 API 额度？")) return;
    progress.interrupt();
    test.textContent = "试听本机语音";
    const job = session = {audioOnly, probe:button === probe, peak:0, scope:state.voice_scope,
      recall:recalling, initialRevision:state.revision,
      frame, url:frame?.src, branch:state.branch, provider:state.realtime,
      deadline:performance.now()+300000, last:0, sequence:0, opening:true};
    job.hands = !!(state.hands_free && state.stream_notes && hands.checked && button === mic);
    job.auto = job.hands || !!(state.stream_notes && auto.checked && button === mic && "clarification" in state);
    job.preferASR = job.auto && preferOnce && prefer.checked && state.mandarin_relisten;
    const blank = job.auto && !job.hands && emptyProject();
    job.check = !!(blank && job.preferASR && compare.checked && !compareMode.hidden);
    job.chat = !!(blank && job.preferASR && !job.check);
    if (blank && !job.check) job.auto = false;
    if (state.stream_notes && (collect.checked || job.auto) && button === mic) job.notes = [];
    read.checked = !recalling && !job.check && (job.auto || !job.notes);
    message = "";
    rollback = null;
    job.timer = setInterval(() => tick(job), 500);
    tick(job);
    render();
    const onLost = why => finish(job,why);
    try {
      window.speechSynthesis?.getVoices();
      if (!audioOnly) {
        stage.scrollIntoView({block:"center",behavior:"instant"});
        job.video = openDialogueFrame({stage,frame,canvas,onLost,pixelsOnly:true,recall:recalling});
        await job.video.ready;
        job.videoReady = true;
        if (!valid(job)) return;
      }
      if (!job.probe) {
        const data = {revision:state.revision,provider:job.provider};
        if (recalling) data.recall = true;
        if (audioOnly) data.audio_only = true;
        if (job.hands) data.hands_free = true;
        job.grant = post("open",data);
        const grant = await job.grant;
        if (!valid(job)) return;
        job.sid = grant.session;
      }
      el("rtStatus").textContent = "正在连接麦克风，请允许浏览器使用";
      hint.textContent = "正在等待第一帧音频…";
      let low = 0;
      const local = job.provider === "local";
      const streaming = local && !!state.stream_notes && !job.probe && !recalling;
      const seconds = recalling ? 12 : streaming ? STREAM_TURN_SECONDS : local ? LOCAL_TURN_SECONDS : 8;
      const pauseMs = Number(pace.value);
      const timing = !streaming ? "停顿约半秒自动转写" :
        pauseMs ? "停顿 " + pauseMs/1000 + " 秒后校对" : "点「说完了」收尾";
      job.audio = openDialogueMic({
        onLost, adaptive:local, probe:job.probe,
        device:local ? device.value : "",
        pauseMs, onChunk:streaming ? data => job.stream?.push(data) : undefined,
        onLevel(rms, duration, quietMs, rearming) {
          if (!valid(job)) return;
          const value = Math.round(20*Math.log10(rms));
          db.textContent = (rms ? value : "−∞") + " dBFS";
          level.value = Math.max(0, Math.min(1, (value+80)/70));
          low = rms < 0.002 ? low + 1 : 0;
          if (job.probe) {
            job.peak = Math.max(job.peak,rms);
            hint.textContent = "请对着麦克风说话 · 只测音量，不转写";
          } else if (rearming) {
            hint.textContent = "请先停顿。若一直无法继续，请点「丢弃重说」。";
          } else if (job.listening && duration) {
            const elapsed = Math.min(duration/1000,seconds);
            hint.textContent = job.over ? "请先停顿，下一句将单独识别。" :
              (elapsed.toFixed(1) + " / " + seconds + " 秒 · ") +
              (local && elapsed >= seconds-(recalling ? 3 : 10) ? "接近上限，请点「说完了」" :
                streaming && quietMs && pauseMs ? "等待续说 · " +
                  Math.max(0,(pauseMs-quietMs)/1000).toFixed(1) + " 秒" :
                !streaming && quietMs ? "正在判断停顿…" : timing);
          } else if (recalling) {
            hint.textContent = "红字消失后尽快问“刚才那个” · 仅文字回答";
          } else if (job.notes) {
            hint.textContent = job.check ? "直接说一句，结束后自动对照。" :
              job.auto ? "可以直接说需求、补充或改口。" : "只记需求 · 说完可说“整理一下方案”";
          } else if (job.last) {
            hint.textContent = "麦克风正在听 · 可随时插话";
          } else if (low >= 30) {
            hint.textContent = rms ? "等待说话 · 若已说话，请靠近麦克风或调高系统输入音量。" :
              "输入全为零 · 请结束对话，改选内建麦克风后再检测。";
          } else {
            hint.textContent = "已接收音频 · 试说“现在什么进度”";
          }
        },
        onLimit() {
          if (!valid(job)) return;
          job.over = true;
          submit.hidden = true;
          reply.textContent = local ? "已超过 " + seconds + " 秒，停顿后仅转写前段。" :
            "本句已超过 8 秒，请先停顿，再分句说。";
        },
        onCandidate() {
          if (!valid(job)) return false;
          if (recalling) {
            forgetHint(job);
            job.hint = job.video.takeRecall();
            job.hintUntil = performance.now()+12000;
            job.hintTimer = setTimeout(() => finish(job,"短问超时，回看已结束。"),12000);
            return false;
          }
          const recent = tts.recent;
          // A new operation can begin before VAD confirms speech. Bind Stop
          // now, without changing the normal transcript or approval context.
          job.stopRevision = state.revision;
          if (job.hands) {
            // Freeze at VAD onset, before interrupting speech or a late ASR reply.
            if (job.turn) job.turn.authorized = false;
            const action = readyAction(job);
            job.start = action ? {action, revision:state.revision, challenge:job.challenge} : null;
          }
          return recent;
        },
        onFalseStart() {
          job.stopRevision = null;
          if (recalling) forgetHint(job);
        },
        onVoice(overlap) {
          if (!valid(job)) return;
          // An answer can also start between the candidate and confirmed onset.
          if (local) overlap ||= tts.recent;
          job.speechError = false;
          const now = performance.now();
          job.overlaps = overlap ? (now - job.lastOverlap < 8000 ? job.overlaps + 1 : 1) : 0;
          if (overlap) job.lastOverlap = now;
          if (job.hands && (!job.start || overlap)) clearChallenge(job);
          job.asrStatus = "";
          if (job.check || recalling) heard.textContent = reply.textContent = "";
          comparison(job);
          if (!job.notes) interrupt(job);
          else if (tts.active) progress.interrupt();
          clearFrame();
          if (streaming && !job.pending) job.stream = startCaption(job);
          job.listening = true;
          job.over = false;
          job.revision = state.revision;
          if (job.auto) job.files = state.selected.join("\n");
          job.version = state.iteration;
          job.note = "";
          latency.textContent = scope.textContent = "";
          if (job.provider !== "local") heard.textContent = reply.textContent = "";
          render();
        },
        onTurn:(pcm, when) => speak(job,pcm,when),
        onLong(prefix) {
          if (!valid(job)) return;
          if (local && prefix) {
            job.over = false;
            return speak(job,prefix,performance.now(),true);
          }
          job.listening = false;
          reply.textContent = "每句最多 8 秒，请分开说。";
          render();
        },
      });
      let label;
      try { label = await job.audio.ready; }
      catch (error) { return finish(job, error.message); }
      if (!valid(job)) return;
      job.opening = false;
      if (job.provider === "local") showDevices(job, label);
      poll(); // Keep checking the active scope even before a preview URL exists.
      if (job.probe) {
        const done = () => {
          if (job !== session) return;
          const peak = job.peak ? Math.round(20*Math.log10(job.peak)) + " dBFS" : "";
          finish(job, !job.peak ? "网站已获授权，但输入全为零。请换设备再测。" :
            (job.peak < 0.002 ? "信号很弱，请检查输入" : "收到声音，可以只开麦") + " · 峰值 " + peak);
        };
        job.probeUntil = performance.now()+5000;
        job.stopProbe = setTimeout(done,5000);
        tick(job);
        render();
        return;
      }
      reply.textContent = recalling ? "触发一条短暂的红色提示。等它消失后，问“刚才那个”。" :
        job.check ? timing + "，只显示当前句。试用期间不会回答或执行指令。" :
        job.chat ? timing + "。可以直接聊天、打断回答，或说“结束对话”。" :
        (audioOnly ? "只听语音，不看画面。" : "可以问画面里的细节。") +
        timing + "。直接插话可打断，说“先停下”停止后台任务。";
      render();
    } catch {
      finish(job,"开启失败，请核对预览、权限和模型服务。");
    }
  };
  end.onclick = () => finish(session, session?.probe ? "检测已取消" : session?.last || session?.opening ? "对话已结束" :
    "已关麦，未收到完整语句。请检查输入设备或说完后点「说完了」。");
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
  function leave() {
    quiet();
    finish(session,"授权已结束，请重新开启。");
  }
  window.addEventListener("pagehide", () => { forgetDevices(); leave(); });
  window.addEventListener("offline", leave);
  document.addEventListener("visibilitychange", () => { if (document.hidden) leave(); });

  function sync(next, offline, busy, locked) {
    const changed = state && state.voice_scope !== next.voice_scope;
    state = next;
    const vision = usable(next), audio = audioAllowed(next);
    const lostRecall = session?.recall && !samePreview(session,next);
    const lost = session && (session.provider !== next.realtime || ((session.check || session.chat) && !emptyProject()) ||
      (session.gap && (session.gap.revision !== next.revision || session.gap.files !== next.selected.join("\n"))) ||
      (session.audioOnly ? !audio || session.scope !== next.voice_scope :
        !vision || session.branch !== next.branch || next.dev_url !== session.url || session.frame !== el("live")));
    if (changed || offline || document.hidden || !navigator.onLine) {
      if (offline || !navigator.onLine || next.realtime !== "local") forgetDevices();
      quiet();
      close("项目或连接已变化，对话结束。");
    } else if (lostRecall) {
      quiet();
      close("预览版本已变化，回看和麦克风已关闭。");
    } else if (lost) {
      // A first-turn failure invalidates the mic, not consent to hear the failure.
      const failed = next.realtime === "local" && next.phase === "FAILED" &&
        next.milestone === "failed" && session.provider === next.realtime;
      if (!failed) quiet();
      close(failed ? "本轮未完成，麦克风已关闭。" : "预览已变化，对话结束。");
    }
    if (next.revision !== rollback) rollback = null;
    const job = session, local = next.realtime === "local";
    panel.toggleAttribute("data-recall", !!job?.recall);
    const showRecall = !job && recallScope(next) && !modes.some(mode => mode.checked);
    el("rtRecallBox").hidden = !showRecall;
    recall.hidden = !showRecall || !recallMount(el("live"),next);
    reload.hidden = !showRecall || !recall.hidden;
    recall.disabled = reload.disabled = !showRecall || busy || offline || locked || releasing ||
      rollback !== null || !canOpenRecall();
    const cloud = next.realtime === "openai";
    panel.hidden = !vision && !local;
    if (job?.hands) job.locked = busy || locked || offline;
    syncApproval(job);
    if (panel.hidden) return;
    el("rtPace").hidden = !next.stream_notes || !!job;
    syncNotes(job, busy || offline || locked);
    el("rtProgress").hidden = !!next.recall_trial || !local || !!job?.check || !!job?.recall;
    if (local) {
      el("rtCue").textContent = progress.sync(next, !!job?.notes || blocked() || !!job?.turn || offline);
      announce.disabled = offline || next.phase === "LISTENING";
      el("rtSpeakerMode").hidden = !!job && (job.probe || job.check || !!job.notes && !job.auto);
      read.disabled = external.disabled = !!job?.protected;
      replay.hidden = !job || (!job.protected && !canReplay(job));
      replay.textContent = job?.protected ? "打断朗读" : "完整重听";
      replay.disabled = job?.protected ? !!job.resumeTimer : tts.active || offline || busy;
      showVoice();
    }
    const status = !job ? "off" : job.opening ? "opening" : job.probe ? "test" : job.listening ? "speaking" :
      job.turn ? "processing" : "ready";
    panel.dataset.status = status;
    el("rtStatus").textContent = {off:message || (next.recall_trial ? "尚未开麦" : local ? "语音对话" : "看图对话"),opening:"正在授权",test:"正在检测输入",
      speaking:"正在听…",processing:job?.turn?.transcribed && !job.notes ? "正在回答…" :
        "正在本机转写…",ready:"麦克风已开启"}[status];
    el("rtModel").textContent = job?.check ? "SenseVoice + FireRedASR2 · 本机" : cloud ? "OpenAI Realtime · 云端" : "Qwen3-VL · 本机";
    if (job?.recall) el("rtModel").textContent = "只读回看 · 第 " + next.iteration + " 版 · 本机最近 3 秒";
    if (next.hands_free && job && !job.probe && !job.opening) {
      el("rtModel").textContent += job.hands ? " · 语音确认已开启" : " · 未开启语音确认";
    }
    mic.textContent = !next.hands_free ? "只开麦" :
      hands.checked ? "只开麦 · 允许语音确认" : "只开麦 · 无语音确认";
    start.hidden = !!next.recall_trial || !!job || !vision || (next.stream_notes && modes.some(mode => mode.checked));
    probe.hidden = mic.hidden = !!next.recall_trial || !!job || !audio;
    device.disabled = !!job || next.phase === "LISTENING" || busy;
    el("rtInput").hidden = level.hidden = !job || job.opening;
    el("rtReading").hidden = retry.hidden = !local || !job || job.probe || job.opening;
    if (job?.protected) {
      retry.hidden = true;
      el("rtStatus").textContent = "外放保护 · 暂停收音";
    }
    if (job?.notes) {
      el("rtReading").hidden = !job.auto || job.opening || job.check;
      announce.disabled = true;
    }
    submit.hidden = !local || !job?.listening || job.over;
    test.hidden = !!job || !local;
    test.disabled = offline || next.phase === "LISTENING" || announce.checked;
    probe.disabled = mic.disabled = start.disabled = busy || offline || releasing || rollback !== null;
    el("rtConsent").hidden = !!job || (mic.hidden && start.hidden);
    el("rtConsent").textContent = cloud ?
      "发送至 OpenAI，按 API 用量计费。包含本句音频、本句转写、可见时的一张预览帧、最近三轮问答文字、阶段和版号。共享当前标签并授权麦克风，最多 5 分钟，编码时继续采集。请取得相关人员同意，避免展示隐私或密钥。" :
      "检测只在页面内测 5 秒音量，自动关麦。只开麦不共享画面。" + (vision ? "看图对话另需共享当前标签，每句只取一张可见预览帧。" : "") +
      "本机处理转写、最近三轮问答、阶段和版号。麦克风最长 5 分钟，编码时继续听。建议戴耳机。" +
      (next.stream_notes ? "边说边显示临时字幕，收尾后分段校对，每轮最多 180 秒。" : "每句最多 60 秒。") +
      "超长仅转写前段。请取得相关人员同意。";
    if (next.hands_free && hands.checked) {
      el("rtConsent").textContent += "本次纯语音允许审批。可留空文件范围，在本机定位并起草 Spec。每次先说动作，再复述动作和屏幕数字。编码会把 Spec 和所选源码发给 Codex 订阅。" +
        (next.api_entry ? "运行前须核对候选 Diff 和完整 API。" : "编码后将运行本机项目。") +
        "提交仅写入本地任务分支。语音无法鉴别说话人，请在安静、可信的环境中使用。";
    } else if (next.stream_notes && auto.checked && allowed("clarify")) {
      el("rtConsent").textContent += "完整发言将自动在本机更新需求，可朗读追问。批准编码后才向 Codex 发送卡片与选中的源码。";
    }
    if (next.hands_free && !hands.checked && availableAction()) {
      el("rtConsent").textContent += "上次语音授权不会沿用。若要语音确认，请先勾选「本次允许语音确认」。";
    }
    if (local && !next.iteration && allowed("select") && !hands.checked) {
      el("rtConsent").textContent += "要起草需求，请先选齐文件，改选会结束对话。";
    }
    if (!job && auto.checked && emptyProject()) {
      mic.textContent = compare.checked ? "只开麦 · 只对照转写" : "只开麦 · 本机对话";
    }
    end.hidden = !job;
    end.textContent = job?.recall ? "结束回看并关麦" : job?.probe ? "取消检测" : "结束对话";
    if (!job) el("rtTime").textContent = "";
    el("rtStop").hidden = !job || !allowed("stop");
    el("rtStop").disabled = busy || offline;
    el("rtBody").hidden = el("rtFoot").hidden = !job || job.opening || job.probe;
    el("rtNote").hidden = !job?.note || !!job.turn || (next.phase === "IDLE" && !allowed("note"));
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
    sync, blocked, hasNotes,
    get active() { return !!session; },
    get auto() { return !!session?.auto; },
    get inputDevice() { return state?.realtime === "local" ? device.value : ""; },
    beforeAction(action, voice) {
      if (["listen","discard","reset","select"].includes(action)) quiet();
      if (!session) return !voice;
      if (voice && (!valid(session) || !session.hands || voice.session !== session.sid ||
                    voice.turn !== session.last || action !== readyAction(session))) return false;
      if (hasNotes(action) || (action !== "stop" && blocked())) return false;
      clearChallenge(session);
      if (!voice && ["commit","discard","reset","listen","undo","select"].includes(action)) close("对话已结束");
      else if (action === "note") {
        progress.interrupt();
        session.saved = session.note = "";
      } else if (action === "stop") interrupt(session);
      return true;
    },
  };
}
