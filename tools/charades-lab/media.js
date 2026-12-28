"use strict";

// Each permission request belongs to one generation. A late grant must be closed,
// even when another source has already started or the dialog has disappeared.
(() => {
  const el = id => document.getElementById(id);
  const button = name => el("media-" + name);
  const dialog = button("panel");
  const video = button("video");
  const release = stream => stream?.getTracks().forEach(t => t.stop());
  const visual = {generation: 0}, audio = {generation: 0};
  const labels = {camera: "摄像头", screen: "屏幕共享", mic: "麦克风", synthetic: "合成信号"};
  let synthCleanup;

  function status(slot, text, failed = false) {
    const node = button(slot === visual ? "visual-status" : "audio-status");
    node.textContent = text;
    node.toggleAttribute("data-error", failed);
  }

  function refresh() {
    for (const name of Object.keys(labels)) {
      button(name).setAttribute("aria-pressed", String(visual.name === name || audio.name === name));
    }
    button("stop").disabled = !visual.name && !audio.name;
  }

  function stop(slot) {
    slot.generation++;
    slot.name = null;
    slot.cleanup?.();
    slot.cleanup = null;
    release(slot.stream);
    slot.stream = null;
    status(slot, "");
    refresh();
  }

  function stopAll() {
    stop(visual);
    stop(audio);
    synthCleanup?.();
    synthCleanup = null;
  }

  function showVideo(slot) {
    const canvas = document.createElement("canvas");
    canvas.width = 64;
    canvas.height = 36;
    const ctx = canvas.getContext("2d", {willReadFrequently: true});
    let previous, count = 0;
    video.srcObject = slot.stream;
    video.hidden = false;
    button("placeholder").hidden = true;
    const timer = setInterval(() => {
      if (video.readyState < 2) return;
      ctx.drawImage(video, 0, 0, 64, 36);
      const frame = ctx.getImageData(0, 0, 64, 36).data;
      let delta = 0;
      if (previous) {
        for (let i = 0; i < frame.length; i += 4) {
          for (let j = 0; j < 3; j++) delta += Math.abs(frame[i+j] - previous[i+j]);
        }
      }
      if (!previous || delta / (64 * 36 * 3) >= 12) {
        button("keyframes").textContent = String(++count);
      }
      previous = frame;
    }, 200);
    slot.cleanup = () => {
      clearInterval(timer);
      video.pause();
      video.srcObject = null;
      video.hidden = true;
      previous = null;
      canvas.width = 0;
      button("placeholder").hidden = false;
      button("keyframes").textContent = "0";
    };
    return video.play();
  }

  // No connection to the speakers. RMS is measured locally; no samples leave the page.
  function monitor(stream, report) {
    const ctx = new AudioContext();
    const input = ctx.createMediaStreamSource(stream);
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 1024;
    input.connect(analyser);
    const data = new Float32Array(analyser.fftSize);
    const timer = setInterval(() => {
      analyser.getFloatTimeDomainData(data);
      let sum = 0;
      for (const x of data) sum += x * x;
      report(Math.sqrt(sum / data.length));
    }, 30);
    return () => {
      clearInterval(timer);
      input.disconnect();
      analyser.disconnect();
      ctx.close();
    };
  }

  function level(value) {
    const percentage = Math.min(100, Math.round(value * 350));
    button("level").value = percentage;
    button("level-text").textContent = percentage + "%";
  }

  async function start(slot, name, acquire) {
    stop(slot);
    const generation = slot.generation;
    slot.name = name;
    status(slot, "正在开启" + labels[name] + "…");
    refresh();
    try {
      const stream = await acquire();
      if (slot.generation !== generation || !dialog.open) {
        release(stream);
        return;
      }
      slot.stream = stream;
      for (const track of stream.getTracks()) {
        track.addEventListener("ended", () => {
          if (generation === slot.generation) name === "synthetic" ? stopAll() : stop(slot);
        }, {once: true});
      }
      if (slot === visual) {
        await showVideo(slot);
      } else {
        const disconnect = monitor(stream, level);
        slot.cleanup = () => { disconnect(); level(0); };
      }
      if (generation === slot.generation) {
        status(slot, name === "synthetic" && slot === audio ? "" : labels[name] + "已开启");
      }
    } catch {
      if (slot.generation !== generation) return;
      if (name === "synthetic") stopAll();
      else stop(slot);
      status(slot, labels[name] + "未开启，请检查授权或设备支持。", true);
    }
  }

  function choose(slot, name, acquire) {
    if (slot.name === name) return stop(slot);
    if (synthCleanup) stopAll();
    start(slot, name, acquire);
  }
  button("screen").onclick = () => choose(visual, "screen",
    () => navigator.mediaDevices.getDisplayMedia({video: true, audio: false}));
  button("camera").onclick = () => choose(visual, "camera",
    () => navigator.mediaDevices.getUserMedia({video: true, audio: false}));
  button("mic").onclick = () => choose(audio, "mic",
    () => navigator.mediaDevices.getUserMedia({audio: true, video: false}));

  button("synthetic").onclick = () => {
    if (synthCleanup) return stopAll();
    stopAll();
    const canvas = document.createElement("canvas");
    canvas.width = 640;
    canvas.height = 360;
    const ctx = canvas.getContext("2d");
    let tick = 0;
    function draw() {
      ctx.fillStyle = ["#e5ddc8", "#c6d8cb", "#eeae94"][tick % 3];
      ctx.fillRect(0, 0, 640, 360);
      ctx.fillStyle = "#232623";
      ctx.font = "bold 26px monospace";
      ctx.fillText("CharADEs / LOCAL TEST", 34, 55);
      ctx.font = "bold 124px Georgia, serif";
      ctx.fillText(String(tick).padStart(2, "0"), 32, 265);
      ctx.fillStyle = "#b43120";
      ctx.beginPath();
      ctx.arc(468, 201, 48 + 13 * (tick % 4), 0, Math.PI * 2);
      ctx.fill();
      tick++;
    }
    try {
      const context = new AudioContext();
      synthCleanup = () => context.close();
      const gain = context.createGain(), osc = context.createOscillator();
      const sink = context.createMediaStreamDestination();
      osc.connect(gain).connect(sink);
      gain.gain.value = 0.16;
      osc.start();
      const picture = canvas.captureStream(5);
      draw();
      const timer = setInterval(() => {
        draw();
        gain.gain.value = tick % 2 ? 0.12 : 0.27;
      }, 600);
      synthCleanup = () => {
        clearInterval(timer);
        osc.stop();
        release(picture);
        release(sink.stream);
        context.close();
      };
      start(visual, "synthetic", () => picture);
      start(audio, "synthetic", () => sink.stream);
    } catch {
      stopAll();
      status(visual, "当前浏览器不支持合成信号。", true);
    }
  };

  button("open").onclick = () => { stopBarge(); silence(); dialog.showModal(); };
  button("close").onclick = () => { stopAll(); dialog.close(); };
  button("stop").onclick = stopAll;
  dialog.addEventListener("close", () => { if (!dialog.open) stopAll(); });
  window.addEventListener("pagehide", stopAll);

  const tts = window.speechSynthesis;
  const speech = el("speak");
  const barge = el("barge");
  const hint = el("audio-note");
  let listening = 0, inputStream, disconnect, speaking = false;
  function voice() {
    return tts?.getVoices().find(v => v.localService && /^zh([-_]|$)/i.test(v.lang));
  }
  function silence() {
    if (speaking) tts?.cancel();
    speaking = false;
  }
  function say(message) {
    const local = voice();
    if (!speech.checked || !local || dialog.open || document.hidden) return;
    silence();
    const line = new SpeechSynthesisUtterance(message);
    line.voice = local;
    line.lang = local.lang;
    speaking = true;
    tts.speak(line);
  }
  function stopBarge() {
    listening++;
    barge.checked = false;
    disconnect?.();
    disconnect = null;
    release(inputStream);
    inputStream = null;
    hint.textContent = "";
  }
  barge.onchange = async () => {
    if (!barge.checked) return stopBarge();
    const request = ++listening;
    hint.textContent = "等待麦克风授权。只检测音量，不保留声音。";
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {echoCancellation: true, noiseSuppression: true}, video: false,
      });
      if (request !== listening || !barge.checked) return release(stream);
      inputStream = stream;
      stream.getAudioTracks()[0].onended = () => { if (request === listening) stopBarge(); };
      let loud = 0;
      disconnect = monitor(stream, rms => {
        loud = rms > 0.04 ? loud + 1 : 0;
        if (loud >= 2 && speaking && (tts.speaking || tts.pending)) {
          silence();
          hint.textContent = "检测到声音，已打断播报。任务状态未改变。";
        }
      });
      hint.textContent = "正在检测音量，建议戴耳机。取消勾选即可关闭麦克风。";
      say("已开启插话打断。试着在这句话结束前开口。");
    } catch {
      if (request !== listening) return;
      stopBarge();
      hint.textContent = "未能开启麦克风，仍可通过按钮操作。";
    }
  };
  speech.onchange = () => {
    if (!speech.checked || !voice()) {
      stopBarge();
      silence();
      if (speech.checked) hint.textContent = "没有可用的本机中文语音，仍可查看文字进度。";
      speech.checked = false;
    }
    el("barge-setting").hidden = !speech.checked;
    if (speech.checked) say("本机语音播报已开启。");
  };
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) { stopBarge(); silence(); }
  });
  window.addEventListener("pagehide", () => { stopBarge(); silence(); });
  window.localProgress = {say, silence, stopBarge};
})();
