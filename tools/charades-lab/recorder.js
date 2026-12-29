"use strict";

// One take, at most eight seconds of mono PCM16LE. No network or storage.
function recordSpeech({onReady, onTick, onAudio, onCancel, device}) {
  const pcm = new DataView(new ArrayBuffer(16000 * 2 * 8));
  let bytes = 0, seconds = 8, ended = false;
  let ctx, stream, node, tick, timeout;

  function release() {
    ended = true;
    clearTimeout(timeout);
    clearInterval(tick);
    document.removeEventListener("visibilitychange", visibility);
    window.removeEventListener("pagehide", leave);
    if (node) {
      node.onprocessorerror = null;
      node.port.onmessage = null;
      node.port.close();
      node.disconnect();
    }
    stream?.getTracks().forEach(track => {
      track.onended = null;
      track.stop();
    });
    if (ctx && ctx.state !== "closed") ctx.close().catch(() => {});
  }

  function cancel(message = "") {
    if (ended) return;
    release();
    onCancel(message);
  }
  function leave() { cancel("已离开页面，听写已取消。"); }
  function visibility() { if (document.hidden) leave(); }
  function lost() { cancel("麦克风中断，请重说。"); }

  function finish() {
    if (ended) return;
    if (document.hidden) return leave();
    if (!bytes) return cancel("没有可用音频，请重说。");
    release();
    onAudio(pcm.buffer.slice(0, bytes));
  }

  async function start() {
    if (ended) return;
    if (document.hidden) return leave();
    try {
      ctx = new AudioContext({sampleRate: 16000});
      if (ctx.sampleRate !== 16000) throw Error();
      await ctx.resume();
      if (ended) return;
      await ctx.audioWorklet.addModule("/mic.js");
      if (ended) return;
      const audio = {channelCount: 1};
      if (device) audio.deviceId = {exact:device};
      stream = await navigator.mediaDevices.getUserMedia({audio, video:false});
      if (ended) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      if (document.hidden) return leave();
      if (!stream.active) return lost();
      stream.getAudioTracks()[0].onended = lost;
      node = new AudioWorkletNode(ctx, "mono-input");
      node.onprocessorerror = lost;
      node.port.onmessage = ({data}) => {
        if (ended) return;
        for (const x of data) {
          pcm.setInt16(bytes, Math.max(-32768, Math.min(32767, x * 32768)), true);
          bytes += 2;
          if (bytes === pcm.byteLength) return finish();
        }
      };
      ctx.createMediaStreamSource(stream).connect(node).connect(ctx.destination);
      tick = setInterval(() => onTick(Math.max(0, --seconds)), 1000);
      timeout = setTimeout(finish, 8000);
      onReady();
    } catch {
      cancel("无法使用麦克风，请检查权限并用桌面版 Chrome 重试。");
    }
  }

  document.addEventListener("visibilitychange", visibility);
  window.addEventListener("pagehide", leave);
  queueMicrotask(start); // Return the handle before even an immediate failure can notify the caller.
  return {finish, cancel: () => cancel()};
}
