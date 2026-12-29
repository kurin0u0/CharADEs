"use strict";

// A one-use port binds the reply to this request, sent only to the pinned preview origin.
function dialogueFocus(frame, origin) {
  if (!frame.matches(":hover")) return Promise.resolve(null);
  const {port1, port2} = new MessageChannel();
  return new Promise(resolve => {
    const timer = setTimeout(() => finish(null), 180);
    function finish(focus) {
      clearTimeout(timer);
      port1.close();
      resolve(focus);
    }
    port1.onmessage = ({data}) => {
      if (!data || Object.keys(data).length !== 2 ||
          !["button","heading","link","field"].includes(data.kind) ||
          typeof data.label !== "string" || !data.label.trim() || data.label.length > 48 ||
          !/^[\p{L}\p{N}_ +./-]+$/u.test(data.label)) return finish(null);
      finish({kind:data.kind, label:data.label});
    };
    frame.contentWindow.postMessage("charades:focus", origin, [port2]);
  });
}

function openDialogueFrame({stage, frame, canvas, onLost, pixelsOnly=false}) {
  const src = frame.src, preview = frame.contentWindow;
  const video = document.createElement("video");
  video.muted = true;
  let track, closed = false, paused = false, version = 0, pending;
  const life = new AbortController();
  const observer = new MutationObserver(() => { if (!mounted()) lost(); });
  const mounted = () => stage.isConnected && stage.childElementCount === 1 &&
    stage.firstElementChild === frame && frame.contentWindow === preview && frame.src === src &&
    !frame.hasAttribute("srcdoc") && !document.hidden && navigator.onLine;
  function visible() {
    const box = frame.getBoundingClientRect();
    return mounted() && frame.checkVisibility({opacityProperty:true, visibilityProperty:true}) &&
      box.width > 0 && box.height > 0 && box.bottom > 0 && box.right > 0 &&
      box.top < innerHeight && box.left < innerWidth;
  }
  function valid() {
    return !closed && !paused && track?.readyState === "live" && track.enabled && !track.muted &&
      track.getSettings().displaySurface === "browser" && visible();
  }

  function reset() {
    version++;
    canvas.width = canvas.height = 0;
    if (pending !== undefined) video.cancelVideoFrameCallback(pending);
    pending = undefined;
  }
  function pause(value) {
    if (closed || paused === value) return;
    paused = value;
    if (track) track.enabled = !paused;
    reset();
  }
  function close() {
    if (closed) return;
    closed = true;
    life.abort();
    observer.disconnect();
    frame.removeEventListener("load", lost);
    if (track) {
      track.onended = track.onmute = null;
      track.stop();
    }
    video.srcObject = null;
    reset();
  }
  function lost() {
    if (closed) return;
    close();
    onLost("无法继续获取预览，请保持预览可见，重新授权共享当前标签页。");
  }
  async function limited(work, ms) {
    let timer, abort;
    try {
      return await Promise.race([work, new Promise((_, reject) => {
        abort = () => reject(new Error("共享已结束。"));
        life.signal.addEventListener("abort", abort, {once:true});
        timer = setTimeout(() => reject(new Error("预览取帧超时。")), ms);
      })]);
    } finally {
      clearTimeout(timer);
      life.signal.removeEventListener("abort", abort);
    }
  }

  async function start() {
    if (!visible() || !window.RestrictionTarget || !video.requestVideoFrameCallback ||
        !/^http:\/\/127\.0\.0\.1:\d+\/[a-f0-9]{32}\/$/.test(src) || new URL(src).origin === location.origin) {
      throw new Error("需要支持 Element Capture 的 Chrome 和可见的预览。");
    }
    observer.observe(stage, {childList:true});
    observer.observe(frame, {attributes:true, attributeFilter:["src","srcdoc"]});
    const targetReady = RestrictionTarget.fromElement(stage);
    const source = navigator.mediaDevices.getDisplayMedia({
      video: {displaySurface:"browser", frameRate:{ideal:8, max:10}}, audio:false,
      selfBrowserSurface:"include", preferCurrentTab:true, surfaceSwitching:"exclude",
      monitorTypeSurfaces:"exclude",
    }).then(stream => {
      const tracks = stream.getTracks();
      if (closed || !visible() || tracks.length !== 1 || tracks[0].kind !== "video" ||
          tracks[0].getSettings().displaySurface !== "browser") {
        tracks.forEach(t => t.stop());
        throw new Error("请选择当前标签页。");
      }
      track = tracks[0];
      track.onended = track.onmute = lost;
      return stream;
    });
    const [stream, target] = await limited(Promise.all([source, targetReady]), 45000);
    if (closed || track.readyState !== "live") throw new Error("共享已结束。");
    // Chrome rejects targets from a different tab. Never attach an unrestricted stream.
    await limited(track.restrictTo(target), 4000);
    if (closed) throw new Error("共享已结束。");
    await limited(track.applyConstraints({frameRate:{min:6,max:10}}), 2000);
    if (closed || !visible()) throw new Error("预览已失效。");
    video.srcObject = stream;
    await limited(video.play(), 4000);
    if (!valid()) throw new Error("无法取帧。");
    frame.addEventListener("load", lost);
  }

  async function capture() {
    const current = version;
    try {
      if (!valid() || pending !== undefined) throw new Error("预览未就绪。");
      const [focus] = await Promise.all([pixelsOnly ? null : dialogueFocus(frame, new URL(src).origin),
        limited(new Promise(resolve => {
          pending = video.requestVideoFrameCallback(() => { pending = undefined; resolve(); });
        }), 750)]);
      const {videoWidth:w, videoHeight:h} = video;
      if (current !== version || !valid() || !w || !h) throw new Error("预览已失效。");
      const scale = Math.min(1,(pixelsOnly ? 480 : 640) / Math.max(w,h));
      canvas.width = Math.max(1,Math.round(w * scale));
      canvas.height = Math.max(1,Math.round(h * scale));
      canvas.getContext("2d", {alpha:false}).drawImage(video, 0, 0, canvas.width, canvas.height);
      return {width:canvas.width, height:canvas.height, focus:frame.matches(":hover") ? focus : null};
    } catch (error) {
      if (current === version) lost();
      throw error;
    }
  }
  const ready = start().catch(error => { lost(); throw error; });
  return {ready, pause, capture, close, visible};
}
