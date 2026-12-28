"use strict";

// Inject before navigation. No microphone, speakers, camera or user media.
module.exports = async function installFixture(p) {
  await p.addInitScript(() => {
    const f = window.fixture = {calls: 0, mode: "deny"};
    Object.defineProperty(navigator, "mediaDevices", {value: {
      async getUserMedia(opts) {
        f.calls++;
        if (opts.video || !opts.audio) throw Error("Unexpected capture");
        if (f.mode === "deny") throw new DOMException("Denied", "NotAllowedError");
        const ctx = f.ctx = new AudioContext({sampleRate: 16000});
        const dest = ctx.createMediaStreamDestination();
        f.track = dest.stream.getAudioTracks()[0];
        if (f.mode === "hold") {
          await new Promise(resolve => { f.grant = resolve; });
        }
        f.play = async wav => {
          await ctx.resume();
          const src = ctx.createBufferSource();
          src.buffer = wav ? await ctx.decodeAudioData(Uint8Array.from(atob(wav), c => c.charCodeAt(0)).buffer)
            : ctx.createBuffer(1, 4000, 16000);
          src.connect(dest);
          await new Promise(resolve => {
            src.onended = resolve;
            src.start(ctx.currentTime + 0.15);
          });
          await new Promise(resolve => setTimeout(resolve, 200));
        };
        return dest.stream;
      }
    }});
  });
};
