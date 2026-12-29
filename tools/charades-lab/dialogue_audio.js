"use strict";

// Mono, 16 kHz. Split variable AudioWorklet messages into 20 ms RMS windows.
// Retain 200 ms before onset and up to 160 ms after the last voiced window.
function dialogueVad({onVoice, onTurn, onLong, onLevel, onLimit}) {
  const size = 320, pre = 10, onset = 3, limit = 400, tail = 8;
  const pcm = new Uint8Array((pre + limit + tail) * size * 2);
  const view = new DataView(pcm.buffer);
  let pos = 0, energy = 0, loud = 0, quiet = 0, first = -1, last = 0, lastMs = 0, stopped = false;
  let frames = 0, total = 0;
  function reset() {
    pcm.fill(0);
    pos = energy = loud = quiet = last = lastMs = 0;
    first = -1;
  }
  function windowEnd(time) {
    const frame = pos / size;
    const rms = Math.sqrt(energy / size);
    if (onLevel) {
      total += energy;
      if (++frames === 5) {
        onLevel(Math.sqrt(total / (frames * size)));
        frames = total = 0;
        if (stopped) return;
      }
    }
    energy = 0;
    if (first < 0) {
      loud = rms >= 0.012 ? loud + 1 : 0;
      if (loud < onset) {
        if (frame >= pre + onset) {
          pcm.copyWithin(0, size * 2, pos * 2);
          pos -= size;
        }
        return;
      }
      first = frame - onset;
      onVoice();
      if (stopped) return;
    }
    if (rms >= 0.008) {
      // Warn while speaking, but wait for silence before discarding the entire turn.
      if (last - first <= limit && frame - first > limit) onLimit?.();
      last = frame;
      lastMs = time;
      quiet = 0;
    } else if (++quiet === 26) {
      // Never send a truncated command or start a new one inside an overlong utterance.
      if (last - first > limit) {
        reset();
        return onLong();
      }
      const end = Math.min(last + tail, first + limit);
      const audio = pcm.slice(Math.max(0, end - limit) * size * 2, end * size * 2).buffer;
      const when = lastMs;
      reset();
      onTurn(audio, when);
    }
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
  return {push, close() { stopped = true; reset(); }};
}

function openDialogueMic(handlers) {
  let ctx, stream, track, source, node, vad, paused = false, closed = false;
  let rejectStart;
  const ready = new Promise((resolve, reject) => {
    rejectStart = reject;
    queueMicrotask(() => start().then(resolve, () => close("无法使用麦克风，请检查权限和设备。")));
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
    vad.close();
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
    vad = dialogueVad(handlers);
    const input = node = new AudioWorkletNode(ctx, "mono-input");
    input.onprocessorerror = lost;
    input.port.onmessage = ({data}) => {
      if (input !== node || paused || closed) return;
      if (track.readyState !== "live" || track.muted) return lost();
      if (!data.length || (handlers.onLevel && ctx.state && ctx.state !== "running")) return;
      watch();
      vad.push(data);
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
    stream = await navigator.mediaDevices.getUserMedia({
      audio: {channelCount: 1, echoCancellation: true, noiseSuppression: true}, video: false,
    });
    if (closed) return stream.getTracks().forEach(t => t.stop());
    [track] = stream.getAudioTracks();
    if (stream.getTracks().length !== 1 || !track || track.readyState !== "live" || track.muted) throw Error();
    track.onended = track.onmute = lost;
    track.enabled = !paused;
    source = ctx.createMediaStreamSource(stream);
    if (!paused) plug();
    clearTimeout(timer);
  }
  return {ready, pause, close};
}

function makeDialogueSpeaker() {
  const tts = window.speechSynthesis;
  let active, timer;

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
    get available() { return !!localVoice(); },
  };
}
