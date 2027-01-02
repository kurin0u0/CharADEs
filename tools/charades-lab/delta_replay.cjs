"use strict";

// Deterministic input generator, not used to score the selected image.
const {select, utterance} = require("./preview_delta.cjs");
const {scene, pictures, samples} = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const raw = Buffer.from(samples,"base64");
const audio = raw.length ? utterance(Float32Array.from(
  new Int16Array(raw.buffer,raw.byteOffset,raw.length/2), n => n/32768
)) : null;
const width = 480, height = 270, size = width*height*4;
const cutoff = 1845 + (scene === "expired" ? 4000 : 0);
const keys = Object.keys(pictures);

function* frames() {
  for (let at=0; at<cutoff; at+=125) {
    let i = -1;
    if (scene === "one") i = at === 625 ? 0 : -1;
    else if (scene === "both" || scene === "reverse")
      i = at >= 125 && at < 845 ? 0 : at >= 1000 && at < 1720 ? 1 : -1;
    else if (at >= 625 && at < 1345) i = scene === "switch" && at >= 1000 ? 1 : 0;
    const text = i >= 0 && pictures[keys[i]];
    const data = text ? new Uint8ClampedArray(Buffer.from(text,"base64")) :
      new Uint8ClampedArray(size).fill(255);
    if (data.length !== size) throw new Error("invalid tile");
    yield {at,data,width,height};
  }
}
// Place synthetic audio on the same timeline by its actual third window boundary.
const origin = audio ? cutoff - audio.candidate/16 : null;
const {kind,frame} = select(frames(),audio ? origin + audio.candidate/16 : cutoff);
const rgb = frame ? Buffer.from(frame.data.filter((_,i)=>i%4!==3)) : Buffer.alloc(0);
process.stdout.write(JSON.stringify({
  kind, rgb:rgb.toString("base64"), pcm:audio ? audio.pcm.toString("base64") : "",
  samples:Math.ceil(cutoff/125), candidate:audio?.candidate, t0:audio?.t0, origin
}));
