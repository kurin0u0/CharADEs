"use strict";

const LOCAL_TURN_SECONDS = 60, STREAM_TURN_SECONDS = 180;

// Mono, 16 kHz. Split variable AudioWorklet messages into 20 ms RMS windows.
// Keep a longer local pre-roll for quiet prefixes such as "不要" before a control.
function dialogueVad({onVoice, onTurn, onLong, onLevel, onLimit, onCandidate, onFalseStart, adaptive = false,
                      onChunk, pauseMs = 2400}) {
  const size = 320, pre = adaptive ? 60 : 10, onset = 3, tail = 8;
  const stream = adaptive && !!onChunk;
  const limit = stream ? STREAM_TURN_SECONDS*50 : adaptive ? LOCAL_TURN_SECONDS*50 : 400;
  const silence = stream ? (pauseMs ? pauseMs/20 : Infinity) : 26;
  let sent = 0;
  const pcm = new Uint8Array((pre + limit + tail) * size * 2);
  const view = new DataView(pcm.buffer);
  let pos = 0, energy = 0, loud = 0, quiet = 0, first = -1, last = 0, lastMs = 0, stopped = false;
  let frames = 0, total = 0;
  let confirmed = false, overlap = false, voiced = 0;
  // Only the local session adapts to soft speech. Estimate the floor from idle
  // windows, then freeze it at onset so a sustained vowel cannot end a turn.
  const idle = [];
  let trigger = 0.012, release = 0.008, rearm = 0;
  function reset() {
    pcm.fill(0);
    sent = pos = energy = loud = quiet = last = lastMs = 0;
    first = -1;
    confirmed = overlap = false;
    voiced = 0;
    idle.length = 0;
    trigger = 0.012;
    release = 0.008;
  }
  function windowEnd(time) {
    const frame = pos / size;
    const rms = Math.sqrt(energy / size);
    if (onLevel) {
      total += energy;
      if (++frames === 5) {
        onLevel(Math.sqrt(total / (frames * size)), confirmed ? (frame-first)*20 : 0, quiet*20, !!rearm);
        frames = total = 0;
        if (stopped) return;
      }
    }
    energy = 0;
    // A click can race the last spoken syllables. Skip the tail until a pause
    // instead of letting it interrupt the answer or trigger a separate command.
    if (rearm) {
      if (rms < rearm) quiet++;
      else quiet = 0;
      if (quiet >= 5) {
        rearm = 0;
        reset();
      }
      return;
    }
    if (first < 0) {
      loud = rms >= trigger ? loud + 1 : 0;
      if (adaptive && !loud) {
        idle.push(rms);
        if (idle.length > 40) idle.shift();
        if (idle.length >= 5) {
          const floor = [...idle].sort((a,b) => a-b)[Math.floor(idle.length/5)];
          trigger = Math.max(0.002, 3 * floor);
          release = Math.max(0.0014, 1.8 * floor);
        }
      }
      if (loud < onset) {
        if (frame >= pre + onset) {
          pcm.copyWithin(0, size * 2, pos * 2);
          pos -= size;
        }
        return;
      }
      first = frame - onset;
      // Snapshot overlap and approval context now. Only a confirmed voice can
      // interrupt playback, otherwise even the speaker's first syllable cuts it off.
      overlap = adaptive && !!onCandidate?.();
      voiced = onset - 1;
      if (stopped) return;
    }
    if (rms >= release) {
      if (!confirmed && ++voiced >= (adaptive ? (overlap ? 11 : 7) : onset)) {
        confirmed = true;
        onVoice(overlap);
        if (stopped) return;
      }
      // Never start a separate turn mid-sentence, even when the buffer fills.
      if (last - first <= limit && frame - first > limit) onLimit?.();
      last = frame;
      lastMs = time;
      quiet = 0;
    } else {
      ++quiet;
      if (!confirmed && quiet >= 26) {
        onFalseStart?.();
        return reset();
      }
    }
    // Stream pre-roll once, then only new windows. A slow caption request
    // cannot stall capture or consume the final PCM buffer.
    if (stream && confirmed && frame <= first + limit && frame - sent >= 12) {
      onChunk(pcm.slice(sent * size * 2,pos * 2).buffer);
      sent = frame;
      if (stopped) return;
    }
    if (confirmed && quiet >= (last - first > limit ? Math.min(silence,120) : silence)) {
      // Only local ASR may recover a prefix, through a separate display-only path.
      if (last - first > limit) {
        const prefix = adaptive ? pcm.slice(0,(first + limit) * size * 2).buffer : null;
        reset();
        return onLong(prefix);
      }
      submit();
    }
  }
  function submit(manual = false) {
    if (stopped || !confirmed || last <= first || last - first > limit) return;
    // Local PCM budgets include pre-roll and tail separately. Never crop a
    // quiet negation at the start to make room for trailing silence.
    const end = Math.min(Math.floor(pos / size), last + tail, adaptive ? Infinity : first + limit);
    const start = adaptive ? 0 : Math.max(0, end - limit);
    const audio = pcm.slice(start * size * 2, end * size * 2).buffer;
    const when = lastMs;
    if (manual && quiet < 5) rearm = release;
    reset();
    onTurn(audio, when);
  }
  function push(samples) {
    const now = performance.now();
    for (let i = 0; !stopped && i < samples.length; i++) {
      const x = samples[i];
      energy += x * x;
      if (pos * 2 < pcm.length) view.setInt16(pos * 2, Math.max(-32768, Math.min(32767, x * 32768)), true);
      if (++pos % size === 0) windowEnd(now - (samples.length - i - 1) / 16);
    }
  }
  return {push, submit:() => submit(true), close() { stopped = true; reset(); }};
}

function openDialogueMic(handlers) {
  let ctx, stream, track, source, node, vad, paused = false, closed = false;
  let rejectStart;
  const ready = new Promise((resolve, reject) => {
    rejectStart = reject;
    queueMicrotask(() => start().then(resolve, error => {
      const reasons = new Map([
        ["NotAllowedError", "麦克风未获授权。请检查浏览器网站权限和系统麦克风权限。"],
        ["NotFoundError", "找不到麦克风。请连接设备并选为系统输入。"],
        ["NotReadableError", "无法读取麦克风。请检查设备是否可用或被占用。"],
        ["OverconstrainedError", "所选麦克风已不可用，请改选浏览器默认输入。"],
      ]);
      close(reasons.get(error?.name) || "无法使用麦克风，请检查权限和设备。");
    }));
  });
  const timer = setTimeout(() => close("麦克风授权超时，请重新开启对话。"), 20000);

  let watchdog;
  function watch() {
    if (!handlers.onLevel || closed) return;
    clearTimeout(watchdog);
    watchdog = setTimeout(lost, 3000);
  }
  function unplug() {
    clearTimeout(watchdog);
    if (!node) return;
    vad?.close();
    node.onprocessorerror = node.port.onmessage = null;
    node.port.close();
    source.disconnect();
    node.disconnect();
    node = null;
  }
  function close(message = "已停止听取。") {
    if (closed) return;
    closed = true;
    clearTimeout(timer);
    rejectStart(new Error(message));
    unplug();
    if (track) track.onended = track.onmute = null;
    stream?.getTracks().forEach(t => t.stop());
    if (ctx && ctx.state !== "closed") ctx.close().catch(() => {});
  }
  function lost() {
    if (closed) return;
    close();
    handlers.onLost("麦克风中断，请重新开启对话。");
  }
  function plug() {
    // The diagnostic path only measures energy. It has no PCM buffer or ASR callbacks.
    if (!handlers.probe) vad = dialogueVad(handlers);
    let count = 0, energy = 0;
    const input = node = new AudioWorkletNode(ctx, "mono-input");
    input.onprocessorerror = lost;
    input.port.onmessage = ({data}) => {
      if (input !== node || paused || closed) return;
      if (track.readyState !== "live" || track.muted) return lost();
      if (!data.length || (handlers.onLevel && ctx.state && ctx.state !== "running")) return;
      watch();
      if (vad) return vad.push(data);
      for (const x of data) {
        energy += x*x;
        if (++count === 1600) {
          handlers.onLevel(Math.sqrt(energy/count));
          energy = count = 0;
          if (closed) break;
        }
      }
    };
    source.connect(input).connect(ctx.destination);
    watch();
  }
  function pause(value) {
    if (closed || paused === value) return;
    paused = value;
    if (!track) return;
    track.enabled = !paused;
    if (paused) unplug();
    else {
      try { plug(); } catch { lost(); }
    }
  }
  async function start() {
    if (closed) return;
    ctx = new AudioContext({sampleRate: 16000});
    if (ctx.sampleRate !== 16000) throw Error();
    // A suspended context can leave resume() pending without a stream or an error.
    watch();
    await ctx.resume();
    if (closed) return;
    await ctx.audioWorklet.addModule("/mic.js");
    if (closed) return;
    if (handlers.onLevel) clearTimeout(watchdog); // Permission has its own deadline.
    const audio = {channelCount: 1, echoCancellation: true, noiseSuppression: true};
    if (handlers.device) audio.deviceId = {exact:handlers.device};
    stream = await navigator.mediaDevices.getUserMedia({audio, video:false});
    if (closed) return stream.getTracks().forEach(t => t.stop());
    [track] = stream.getAudioTracks();
    if (stream.getTracks().length !== 1 || !track || track.readyState !== "live" || track.muted) throw Error();
    track.onended = track.onmute = lost;
    track.enabled = !paused;
    source = ctx.createMediaStreamSource(stream);
    if (!paused) plug();
    clearTimeout(timer);
    return track.label || "麦克风";
  }
  return {ready, pause, close, submit() { if (!paused && !closed) vad?.submit(); }};
}

function makeDialogueSpeaker() {
  const tts = window.speechSynthesis;
  let active, timer, ended = -Infinity;

  function localVoice() {
    try {
      const voices = tts?.getVoices().filter(v => v.localService === true && /^zh([-_]|$)/i.test(v.lang));
      return voices?.find(v => /^zh[-_]CN$/i.test(v.lang) && v.name === "Tingting") ||
        voices?.find(v => /^zh[-_]CN$/i.test(v.lang)) || voices?.[0];
    } catch {
      return undefined;
    }
  }

  function stop() {
    if (!active) return;
    active = null;
    ended = performance.now();
    clearTimeout(timer);
    try { tts.cancel(); } catch { /* The browser may have closed the service. */ }
  }

  function speak(text, {onStart, onFinish} = {}) {
    stop();
    const voice = text && !document.hidden && localVoice();
    if (!voice) {
      onFinish?.(false);
      return false;
    }
    let line, started = false, failed = false;
    function finish(ok, cancel = false) {
      if (active !== line) return;
      failed = !ok;
      if (cancel) stop();
      else {
        clearTimeout(timer);
        active = null;
        ended = performance.now();
      }
      onFinish?.(ok);
    }
    try {
      line = new SpeechSynthesisUtterance(text);
      active = line;
      line.voice = voice;
      line.lang = voice.lang;
      line.onstart = () => {
        if (active !== line || started) return;
        started = true;
        clearTimeout(timer);
        timer = setTimeout(() => finish(false, true), 60000);
        onStart?.();
      };
      line.onend = () => finish(true);
      line.onerror = () => finish(false);
      timer = setTimeout(() => finish(false, true), 3000);
      tts.speak(line);
      return !failed;
    } catch {
      if (!line) onFinish?.(false);
      else finish(false, true);
      return false;
    }
  }

  return {
    speak, stop,
    get active() { return !!active; },
    get recent() { return !!active || performance.now() - ended < 650; },
    get available() { return !!localVoice(); },
  };
}
