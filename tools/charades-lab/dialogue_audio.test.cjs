// Exercise the real AudioWorklet consumer with synthetic frames and no devices.
"use strict";
const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const source = fs.readFileSync(path.join(__dirname, "dialogue_audio.js"), "utf8");

function rig() {
  const calls = [], voices = [], spoken = [];
  let now = 0, timeout, input, stream, media;
  class AudioContext {
    sampleRate = 16000;
    audioWorklet = {addModule: async url => assert.equal(url, "/mic.js")};
    async resume() {}
    createMediaStreamSource() { return {connect: node => node, disconnect() {}}; }
    async close() { calls.push("closed"); }
  }
  class AudioWorkletNode {
    port = {close() {}};
    constructor() { input = this; }
    connect() {}
    disconnect() {}
  }
  const track = {enabled:true, readyState:"live", stop() { this.readyState = "ended"; }};
  stream = {getTracks: () => [track], getAudioTracks: () => [track]};
  const env = vm.createContext({
    queueMicrotask, AudioContext, AudioWorkletNode, performance: {now: () => now},
    setTimeout(fn) { timeout = fn; }, clearTimeout() { timeout = null; },
    navigator: {mediaDevices: {getUserMedia(opts) {
      assert.equal(opts.video, false);
      assert.equal(opts.audio.echoCancellation, true);
      return media || stream;
    }}},
    window: {speechSynthesis: {
      getVoices: () => voices, speak: line => spoken.push(line), cancel: () => calls.push("silence")
    }},
    document: {hidden:false},
    SpeechSynthesisUtterance: class { constructor(text) { this.text = text; } },
  });
  vm.runInContext(source, env);
  const speaker = env.makeDialogueSpeaker();
  const mic = env.openDialogueMic({
    onVoice() { speaker.stop(); calls.push("voice"); },
    onTurn(pcm, at) { calls.push({bytes:Buffer.from(pcm), at}); },
    onLong() { calls.push("long"); },
    onLost() { calls.push("lost"); },
  });
  function frames(count, volume) {
    for (let i = 0; i < count * 320; i += 128) {
      const data = new Float32Array(Math.min(128,count * 320 - i)).fill(volume);
      now += data.length / 16;
      input.port.onmessage({data});
    }
  }
  return {mic, speaker, voices, spoken, track, frames, calls, port: () => input.port.onmessage,
    timeout: () => timeout(), stream, waitFor(value) { media = value; }};
}

test("two speech turns, short pause, pre-roll, little endian and last voice clock", async () => {
  const {mic, frames, calls} = rig();
  await mic.ready;
  frames(45,0); frames(1,0.5); frames(20,0);
  assert.deepEqual(calls, []);
  frames(5,0.5); frames(17,0); frames(4,-0.5); frames(25,0);
  assert.deepEqual(calls, ["voice"]);
  frames(1,0);
  const {bytes, at} = calls[1];
  assert.equal(at, (45+1+20+5+17+4)*20);
  assert.equal(bytes.length, (10+5+17+4+8)*640);
  assert.equal(bytes.readInt16LE(10*640),16384);
  assert.equal(bytes.readInt16LE((10+5+17)*640),-16384);
  frames(10,0.2); frames(26,0);
  assert.equal(calls[2],"voice");
  assert.equal(calls.length,4);
  mic.close();
});

test("discard an overlong turn through silence, never dispatch its tail", async () => {
  const {mic, frames, calls} = rig();
  await mic.ready;
  frames(505,0.1); frames(10,0); frames(25,0.1);
  assert.deepEqual(calls,["voice"]);
  frames(26,0);
  assert.deepEqual(calls,["voice","long"]);
  frames(400,0.1); frames(26,0);
  assert.equal(calls[3].bytes.length,256000);
  mic.close();
});

test("pause drops held samples and delayed messages, track loss ends capture once", async () => {
  const {mic, frames, track, calls, port} = rig();
  await mic.ready;
  frames(6,0.1);
  const late=port();
  mic.pause(true); assert.equal(track.enabled,false);
  mic.pause(false); assert.equal(track.enabled,true);
  late({data:new Float32Array(3200).fill(0.1)});
  frames(26,0);
  assert.deepEqual(calls,["voice"]);
  track.onended();
  mic.close();
  assert.equal(track.readyState,"ended");
  assert.deepEqual(calls,["voice","closed","lost"]);
});

test("permission timeout stops a late grant", async () => {
  const {mic, waitFor, track, stream, timeout} = rig();
  let grant;
  waitFor(new Promise(r => { grant = r; }));
  await new Promise(setImmediate);
  timeout();
  await assert.rejects(mic.ready,/超时/);
  grant(stream);
  await new Promise(setImmediate);
  assert.equal(track.readyState,"ended");
});

test("TTS requires local Chinese and speech onset cancels the current utterance", async () => {
  const {mic, speaker, voices, spoken, frames, calls} = rig();
  await mic.ready;
  voices.push({localService:false,lang:"zh-CN"},{localService:true,lang:"en-US"},{lang:"zh"});
  assert.equal(speaker.speak("不播报"),false);
  assert.deepEqual(spoken,[]);
  voices.push({localService:true,lang:"zh-CN"});
  assert.equal(speaker.speak("测试"),true);
  assert.equal(spoken[0].voice,voices.at(-1));
  frames(2,0.1);
  assert.deepEqual(calls,[]);
  frames(1,0.1);
  assert.deepEqual(calls,["silence","voice"]);
  speaker.stop();
  assert.equal(calls.length,2);
  mic.close();
});
