"use strict";

function setupVisual({onChange, send}) {
  const $ = id => document.getElementById(id);
  const dialog = $("visualDialog"), capture = $("capture"), submit = $("sendVisual");
  const frame = $("visualFrame"), crop = $("visualCrop"), mark = $("visualMark");
  let state, active, drag, timer, arm;

  function stop(stream) {
    stream.getTracks().forEach(track => track.stop());
  }

  function release(job) {
    clearTimeout(job.timeout);
    const {stream} = job;
    job.stream = null;
    if (stream) stop(stream);
    if (job.video) job.video.srcObject = null;
    job.video = null;
  }

  function clear() {
    const job = active;
    active = drag = null;
    clearInterval(timer);
    clearTimeout(arm);
    release(job);
    frame.width = frame.height = crop.width = crop.height = 0;
    mark.hidden = submit.disabled = true;
    $("visualWords").textContent = $("visualFiles").textContent = "";
    if (dialog.open) dialog.close();
  }

  function cancel(message = "") {
    if (!active) return;
    clear();
    onChange(message);
  }

  function current(job) {
    if (!job || active !== job) return false;
    if (Date.now() >= job.deadline) cancel("框选已超时，请重新选择画面。");
    else if (document.hidden || !navigator.onLine) cancel("页面已隐藏或离线，请重新选择画面。");
    return active === job;
  }

  function tick() {
    const seconds = Math.ceil((active.deadline - Date.now()) / 1000);
    if (seconds <= 0) cancel("框选已超时，请重新选择画面。");
    else $("visualTime").textContent = seconds + " 秒后清除";
  }

  function review(ready) {
    clearTimeout(arm);
    submit.disabled = true;
    $("visualSource").hidden = ready;
    crop.hidden = submit.hidden = $("reselectVisual").hidden = $("visualReview").hidden = !ready;
    $("visualTitle").textContent = ready ? "核对发送内容" : "框出你说的地方";
    $("visualInstruction").textContent = ready
      ? "将发送下方选区 · " + crop.width + " × " + crop.height + " px"
      : "已停止共享。拖动选取一个矩形，只框住需要说明的内容。";
    dialog.scrollTop = 0;
    if (!ready) {
      crop.width = crop.height = 0;
      return;
    }
    $("visualWords").textContent = state.transcript;
    $("visualFiles").textContent = state.selected.join("、");
    $("visualFeedback").hidden = !state.iteration;
    // Avoid accepting the gesture that finished the crop as consent.
    arm = setTimeout(() => { if (current(active)) submit.disabled = false; }, 650);
  }

  function validSource(stream) {
    const tracks = stream.getTracks();
    const track = tracks[0];
    return tracks.length === 1 && track.kind === "video" && track.readyState === "live" &&
      ["browser", "window"].includes(track.getSettings().displaySurface);
  }

  capture.onclick = async event => {
    if (!event.isTrusted || capture.disabled || capture.hidden || document.hidden) return;
    if (active) return cancel();
    const job = active = {revision: state.revision, deadline: Date.now() + 120000};
    timer = setInterval(tick, 1000);
    tick();
    onChange("");
    try {
      // Leave the current tab unobstructed until its single frame has been copied.
      const controller = window.CaptureController && new CaptureController();
      controller?.setFocusBehavior?.("no-focus-change");
      const stream = await navigator.mediaDevices.getDisplayMedia({
        video: {displaySurface: "browser"}, audio: false, controller,
        monitorTypeSurfaces: "exclude", surfaceSwitching: "exclude", selfBrowserSurface: "include",
      });
      if (!current(job)) return stop(stream);
      job.stream = stream;
      if (!validSource(stream)) return cancel("只能选择单个浏览器标签页或窗口，请勿共享整个屏幕或声音。");
      const aborted = () => {
        if (active === job && job.stream) cancel("共享已结束或取帧超时，请重新选择。");
      };
      stream.getTracks()[0].onended = aborted;
      job.timeout = setTimeout(aborted, 5000);
      const video = job.video = document.createElement("video");
      video.muted = true;
      video.srcObject = stream;
      await video.play();
      if (!current(job)) return;
      if (!validSource(stream) || stream.getTracks()[0].muted) return aborted();
      const {videoWidth: w, videoHeight: h} = video;
      if (!w || !h || w > 8192 || h > 8192 || w * h > 16777216) return cancel("无法读取画面，请选择较小的窗口。");
      frame.width = w;
      frame.height = h;
      frame.getContext("2d", {alpha: false}).drawImage(video, 0, 0);
      release(job);
      review(false);
      dialog.showModal();
    } catch {
      if (active === job) cancel("未获取画面。请检查浏览器共享权限，或仅用文字生成 Spec。");
    }
  };

  function point(event) {
    const box = frame.getBoundingClientRect();
    return {
      x: Math.max(0, Math.min(1, (event.clientX - box.left) / box.width)),
      y: Math.max(0, Math.min(1, (event.clientY - box.top) / box.height)),
    };
  }

  frame.onpointerdown = event => {
    if (event.button || !event.isPrimary || drag || !current(active)) return;
    frame.setPointerCapture(event.pointerId);
    drag = {id: event.pointerId, ...point(event)};
  };
  frame.onpointermove = event => {
    if (event.pointerId !== drag?.id) return;
    const {x, y} = point(event);
    mark.style.inset = [Math.min(drag.y, y), 1 - Math.max(drag.x, x),
      1 - Math.max(drag.y, y), Math.min(drag.x, x)].map(value => 100 * value + "%").join(" ");
    mark.hidden = false;
  };
  frame.onpointercancel = frame.onlostpointercapture = () => {
    mark.hidden = true;
    drag = null;
  };
  frame.onpointerup = event => {
    if (event.pointerId !== drag?.id || !current(active)) return;
    const {x, y} = point(event);
    const left = Math.ceil(Math.min(x, drag.x) * frame.width);
    const top = Math.ceil(Math.min(y, drag.y) * frame.height);
    const width = Math.floor(Math.max(x, drag.x) * frame.width) - left;
    const height = Math.floor(Math.max(y, drag.y) * frame.height) - top;
    drag = null;
    mark.hidden = true;
    if (width < 1 || height < 1) {
      $("visualInstruction").textContent = "选区太小，请重新拖动框选。";
      return;
    }
    // Isolate whole selected pixels before any interpolation at the crop edges.
    const region = document.createElement("canvas");
    try {
      region.width = width;
      region.height = height;
      const context = region.getContext("2d");
      context.imageSmoothingEnabled = false;
      context.drawImage(frame, left, top, width, height, 0, 0, width, height);
      const ratio = Math.min(1, 960 / Math.max(width, height));
      crop.width = Math.max(1, Math.round(width * ratio));
      crop.height = Math.max(1, Math.round(height * ratio));
      crop.getContext("2d", {alpha: false}).drawImage(region, 0, 0, crop.width, crop.height);
      review(true);
    } catch {
      cancel("无法裁剪，请重新选择画面。");
    } finally {
      region.width = region.height = 0;
    }
  };

  submit.onclick = event => {
    if (!event.isTrusted || submit.disabled || submit.hidden || !dialog.open || !current(active)) return;
    submit.disabled = true;
    const {width, height} = crop;
    const {revision} = active;
    try {
      const {data} = crop.getContext("2d").getImageData(0, 0, width, height);
      const rgb = new Uint8Array(width * height * 3);
      for (let i = 0, j = 0; i < data.length; i += 4) {
        rgb[j++] = data[i];
        rgb[j++] = data[i+1];
        rgb[j++] = data[i+2];
      }
      if (!current(active)) return;
      clear();
      send({revision, width, height, rgb});
      // fetch copies the request body synchronously. Drop our copy before awaiting a response.
      rgb.fill(0);
    } catch {
      cancel("无法读取选区，请重新选择画面。");
    }
  };

  $("reselectVisual").onclick = () => { if (current(active)) review(false); };
  $("cancelVisual").onclick = () => cancel();
  dialog.oncancel = event => { event.preventDefault(); cancel(); };
  dialog.onclose = () => { if (!dialog.open && frame.width) cancel(); };
  window.addEventListener("offline", () => cancel("已断线，请重新选择画面。"));
  window.addEventListener("pagehide", () => cancel());
  // A tab picker can briefly obscure the page before any stream exists.
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && (active?.stream || dialog.open)) cancel();
  });

  return {
    get active() { return !!active; },
    sync(next, blocked, locked) {
      state = next;
      const visible = next.visual && next.phase === "TRANSCRIBED" && next.actions.includes("draft");
      if (active && (!visible || blocked || next.revision !== active.revision)) clear();
      capture.hidden = $("visualHint").hidden = !visible;
      capture.disabled = !visible || blocked || locked;
      capture.textContent = active ? "取消取帧" : "框选画面";
    },
  };
}
