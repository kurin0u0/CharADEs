"use strict";

// Mono, 16 kHz. Split variable AudioWorklet messages into 20 ms RMS windows.
// Retain 200 ms before onset and up to 160 ms after the last voiced window.
function dialogueVad({onVoice, onTurn, onLong}) {
  const size = 320, pre = 10, onset = 3, limit = 400, tail = 8;
  const pcm = new Uint8Array((pre + limit + tail) * size * 2);
  const view = new DataView(pcm.buffer);
  let pos = 0, energy = 0, loud = 0, quiet = 0, first = -1, last = 0, lastMs = 0, stopped = false;
  function reset() {
    pcm.fill(0);
    pos = energy = loud = quiet = last = lastMs = 0;
    first = -1;
  }
  function windowEnd(time) {
    const frame = pos / size;
    const rms = Math.sqrt(energy / size);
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
    }
    if (rms >= 0.008) {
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

  function unplug() {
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
      vad.push(data);
    };
    source.connect(input).connect(ctx.destination);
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
    await ctx.resume();
    if (closed) return;
    await ctx.audioWorklet.addModule("/mic.js");
    if (closed) return;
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
  let active;
  function stop() {
    if (!active) return;
    active = null;
    try { tts.cancel(); } catch { /* The browser may have closed the service. */ }
  }
  function speak(text) {
    stop();
    if (!text || document.hidden) return false;
    try {
      const voice = tts?.getVoices().find(v => v.localService === true && /^zh([-_]|$)/i.test(v.lang));
      if (!voice) return false;
      const line = new SpeechSynthesisUtterance(text);
      line.voice = voice;
      line.lang = voice.lang;
      line.onend = line.onerror = () => { if (active === line) active = null; };
      active = line;
      tts.speak(line);
      return true;
    } catch {
      active = null;
      return false;
    }
  }
  return {speak, stop};
}
