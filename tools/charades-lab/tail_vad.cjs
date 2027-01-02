// One synthetic stream on stdin. Replay the product VAD without opening any device.
"use strict";
const fs = require("node:fs");
const vm = require("node:vm");
const {performance} = require("node:perf_hooks");
const {setTimeout: delay} = require("node:timers/promises");

const env = {performance};
vm.runInNewContext(fs.readFileSync(require.resolve("./dialogue_audio.js"), "utf8"), env);
const raw = fs.readFileSync(0);
const source = new Int16Array(raw.buffer, raw.byteOffset, raw.length / 2);
const pcm = Float32Array.from(source, x => x / 32768);
const send = data => process.stdout.write(JSON.stringify(data) + "\n");
const encode = b => Buffer.from(b).toString("base64");

async function play() {
  const paced = process.argv[2] === "paced";
  const vad = env.dialogueVad({
    adaptive: true, onVoice() {}, onLong() { send({invalid: true}); },
    onChunk(b) { send({chunk: encode(b)}); },
    onTurn(b, when) {
      const submitted = performance.now();
      send({turn: encode(b), submit_ms: submitted - start, voice_ms: when - start});
    },
  });
  const start = performance.now();
  let packets = 0, maxLate = 0, sumLate = 0;
  for (let i = 0; i < pcm.length; i += 128) {
    const due = start + Math.min(i + 128, pcm.length) / 16;
    if (paced) {
      while (performance.now() < due) await delay(Math.max(1, due - performance.now()));
      const late = performance.now() - due;
      maxLate = Math.max(maxLate, late);
      sumLate += late;
    }
    packets++;
    vad.push(pcm.subarray(i, i + 128));
  }
  send({packets, max_late_ms: maxLate, mean_late_ms: sumLate / packets,
        elapsed_ms: performance.now() - start});
}
play().catch(() => { process.exitCode = 1; });
