// Exercise the real AudioWorklet consumer with synthetic frames and no devices.
"use strict";
const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const source = fs.readFileSync(path.join(__dirname, "dialogue_audio.js"), "utf8");

function rig(handlers = {}) {
  const calls = [], voices = [], spoken = [];
  let now = 0, input, stream, media, ctx, resume;
  const timers = new Map();
  function timeout(ms = 20000) {
    const id = [...timers.keys()].find(key => timers.get(key) === ms);
    assert.ok(id, "missing " + ms + " ms timer");
    timers.delete(id);
    id.fn();
  }
  class AudioContext {
    constructor() { ctx = this; }
    state = "running";
    sampleRate = 16000;
    audioWorklet = {addModule: async url => assert.equal(url, "/mic.js")};
    async resume() { return resume; }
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
    setTimeout(fn, ms) { const id = {fn}; timers.set(id, ms); return id; },
    clearTimeout(id) { timers.delete(id); },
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
    ...handlers,
  });
  function frames(count, volume) {
    for (let i = 0; i < count * 320; i += 128) {
      const data = new Float32Array(Math.min(128,count * 320 - i)).fill(volume);
      now += data.length / 16;
      input.port.onmessage({data});
    }
  }
  return {mic, speaker, voices, spoken, track, frames, calls, port: () => input.port.onmessage,
    timers, timeout, stream, waitFor(value) { media = value; },
    synth: env.window.speechSynthesis, suspend() { ctx.state = "suspended"; },
    pendingResume() { resume = new Promise(() => {}); }};
}

test("a false onset releases its hint and cannot anchor the next real question", async () => {
  const events = [];
  const {mic, frames} = rig({
    adaptive:true, onCandidate() { events.push("candidate"); },
    onVoice() { events.push("voice"); }, onFalseStart() { events.push("drop"); },
  });
  await mic.ready;
  frames(3,0.2); frames(27,0);
  frames(12,0.2); frames(30,0);
  assert.deepEqual(events, ["candidate","drop","candidate","voice"]);
  mic.close();
});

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

test("local soft speech keeps a quiet negative prefix and ends above a nonzero noise floor", async () => {
  const {mic, frames, calls} = rig({adaptive:true});
  await mic.ready;
  frames(75,0.0005);
  frames(12,0.0015); // An initial syllable too soft for onset.
  frames(30,0.0005);
  assert.deepEqual(calls,[]);
  frames(10,0.004); frames(26,0.0005);
  assert.equal(calls[0],"voice");
  assert.equal(calls[1].bytes.readInt16LE(18*640),49);
  assert.equal(calls[1].bytes.length,(60+10+8)*640);
  frames(60,0.009);
  assert.equal(calls.length,2);
  frames(15,0.045); frames(26,0.009);
  assert.equal(calls.length,4);
  mic.close();
  const other = rig();
  await other.mic.ready;
  other.frames(75,0.0005); other.frames(10,0.004); other.frames(26,0);
  assert.deepEqual(other.calls,[]);
  other.mic.close();
});

test("manual finish only submits an active complete turn once, never silence, overrun or a late turn", async () => {
  const {mic, frames, calls} = rig({adaptive:true});
  await mic.ready;
  mic.submit();
  frames(10,0.1);
  mic.submit(); mic.submit();
  assert.equal(calls[1].bytes.length,10*640);
  frames(15,0.15); // Late syllables must not form an independent command.
  frames(26,0);
  assert.equal(calls.length,2);
  frames(3001,0.1); mic.submit();
  frames(20,0.1); frames(26,0);
  assert.deepEqual(calls.slice(2),["voice","long"]);
  frames(10,0.1); mic.close(); mic.submit();
  assert.deepEqual(calls.slice(4),["voice","closed"]);
});

test("local long turns keep the prefix and tail in one turn, including manual finish after 8s", async () => {
  const {mic, frames, calls} = rig({adaptive:true});
  await mic.ready;
  frames(90,0); frames(12,0.0015); frames(30,0);
  frames(3000,0.1); frames(26,0);
  assert.equal(calls.length,2);
  assert.equal(calls[1].bytes.length,(60+3000+8)*640);
  assert.equal(calls[1].bytes.readInt16LE(18*640),49);
  assert.equal(calls[1].bytes.readInt16LE(3059*640),3276);
  frames(777,0.1); mic.submit(); mic.submit();
  assert.equal(calls.length,4);
  assert.equal(calls[3].bytes.length,777*640);
  mic.close();
});

test("local overrun offers only a bounded prefix after silence and never dispatches the tail", async () => {
  let prefix, warnings = 0;
  const {mic, frames, calls} = rig({adaptive:true, onLimit:() => warnings++, onLong:pcm => { prefix = pcm; }});
  await mic.ready;
  frames(3000,0.1); frames(1,-0.5); mic.submit(); frames(20,0); frames(20,-0.5);
  assert.equal(warnings,1);
  assert.equal(prefix,undefined);
  frames(26,0);
  assert.deepEqual(calls,["voice"]);
  assert.equal(prefix.byteLength,3000*640);
  assert.equal(Buffer.from(prefix).readInt16LE(prefix.byteLength-2),3276);
  frames(28,0.2); frames(26,0);
  assert.equal(calls.length,3);
  mic.close();
});

test("a click followed by thirteen quiet bursts cannot start thirteen additional turns", async () => {
  const {mic, frames, calls} = rig({adaptive:true});
  await mic.ready;
  frames(48,0.0002); frames(28,0.025); mic.submit();
  for (let i=0; i<13; i++) {
    frames(56,0.0002); frames(3,0.0021); frames(26,0.0002);
  }
  assert.equal(calls.length,2);
  frames(18,0.035); frames(26,0.0002);
  assert.equal(calls.length,4);
  mic.close();
});

test("short overlap keeps playing, sustained barge-in stops once at 220 ms", async () => {
  const {mic, speaker, voices, frames, calls} = rig({
    adaptive:true,
    onCandidate: () => speaker.recent,
  });
  await mic.ready;
  voices.push({localService:true,lang:"zh-CN"});
  speaker.speak("开");
  frames(3,0.03);
  assert.deepEqual(calls,[]);
  frames(5,0.03); frames(26,0);
  assert.deepEqual(calls,[]);
  frames(10,0.03);
  assert.equal(speaker.active,true);
  frames(1,0.03);
  assert.deepEqual(calls,["silence","voice"]);
  frames(26,0);
  assert.equal(calls.length,3);
  mic.close();
});

test("permission and input failures give actionable messages without device details", async () => {
  for (const [name,pattern] of [["NotAllowedError",/未获授权/],["NotFoundError",/找不到/],["NotReadableError",/无法读取/]]) {
    const {mic, waitFor} = rig();
    waitFor(Promise.reject(new DOMException("device-private-details",name)));
    await assert.rejects(mic.ready, e => pattern.test(e.message) && !e.message.includes("private"));
  }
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

test("100 ms local RMS, one warning per overlong turn and no command from its tail", async () => {
  const levels = [];
  let warnings = 0;
  const {mic, frames, calls, timers} = rig({
    onLevel: rms => levels.push(rms), onLimit: () => warnings++,
  });
  await mic.ready;
  frames(4,0);
  assert.deepEqual(levels,[]);
  frames(1,0.5);
  assert.ok(Math.abs(levels[0] - Math.sqrt(0.05)) < 1e-6);
  frames(5,0);
  frames(400,0.1);
  assert.equal(warnings,0);
  frames(1,0.1);
  assert.equal(warnings,1);
  frames(10,0); frames(50,0.12); frames(25,0);
  assert.equal(warnings,1);
  assert.deepEqual(calls,["voice"]);
  frames(1,0);
  assert.deepEqual(calls,["voice","long"]);
  frames(401,0.1); frames(26,0);
  assert.equal(warnings,2);
  assert.deepEqual(calls,["voice","long","voice","long"]);
  mic.close();
  assert.equal(timers.size,0);
});

test("audio watchdog covers stuck resume, no first packet, stalled input and paused context", async () => {
  const waiting = rig({onLevel() {}});
  waiting.pendingResume();
  await new Promise(setImmediate);
  waiting.timeout(3000);
  await assert.rejects(waiting.mic.ready);
  assert.deepEqual(waiting.calls,["closed","lost"]);
  assert.equal(waiting.timers.size,0);

  for (const mode of ["no data", "stalled", "suspended"]) {
    const {mic, timeout, frames, calls, track, timers, suspend, port} = rig({onLevel() {}});
    await mic.ready;
    const first = [...timers.keys()][0];
    if (mode === "stalled") frames(1,0);
    if (mode === "suspended") { suspend(); frames(5,0.2); }
    assert.equal(timers.has(first),mode !== "stalled");
    assert.equal(timers.size,1);
    const late = port();
    timeout(3000);
    late({data:new Float32Array(3200).fill(0.1)});
    mic.close();
    assert.equal(track.readyState,"ended");
    assert.deepEqual(calls,["closed","lost"]);
    assert.equal(timers.size,0);
  }
});

test("audio watchdog excludes permission prompt and manual pause", async () => {
  const {mic, timers, stream, waitFor} = rig({onLevel() {}});
  let grant;
  waitFor(new Promise(r => { grant = r; }));
  await new Promise(setImmediate);
  assert.deepEqual([...timers.values()],[20000]);
  grant(stream);
  await mic.ready;
  assert.deepEqual([...timers.values()],[3000]);
  mic.pause(true);
  assert.equal(timers.size,0);
  mic.pause(false);
  assert.deepEqual([...timers.values()],[3000]);
  mic.close();
  assert.equal(timers.size,0);
});

test("TTS uses local zh-CN and ignores out-of-order events after stop and replacement", async () => {
  const {mic, speaker, spoken, voices, timers} = rig();
  await mic.ready;
  const marks = [];
  const hooks = {onStart: () => marks.push("start"), onFinish: ok => marks.push(ok)};
  assert.equal(speaker.available,false);
  assert.equal(speaker.speak("无语音", hooks),false);
  voices.push({localService:true, lang:"zh-TW"}, {localService:true, lang:"zh-CN"});
  assert.equal(speaker.available,true);
  assert.equal(speaker.speak("播报一", hooks),true);
  assert.equal(spoken[0].voice, voices[1]);
  assert.equal(speaker.active,true);
  spoken[0].onstart(); spoken[0].onstart(); spoken[0].onend();
  assert.equal(speaker.active,false);
  speaker.speak("播报二",hooks);
  speaker.stop();
  speaker.speak("播报三",hooks);
  speaker.speak("播报四",hooks);
  for (const line of spoken.slice(0,3)) { line.onend(); line.onstart(); line.onerror(); }
  assert.equal(speaker.active,true);
  spoken[3].onerror(); spoken[3].onend();
  assert.equal(speaker.active,false);
  assert.deepEqual(marks,[false,"start",true,false]);
  assert.equal(timers.size,0);
  mic.close();
});

test("TTS releases on exceptions and missing start or completion callbacks", async () => {
  const {mic, speaker, spoken, voices, synth, timeout, timers} = rig();
  await mic.ready;
  voices.push({localService:true,lang:"zh-CN"});
  const done = [], hooks = {onFinish: ok => done.push(ok)};
  for (const started of [false,true]) {
    assert.equal(speaker.speak("超时",hooks),true);
    const line = spoken.at(-1);
    if (started) line.onstart();
    timeout(started ? 60000 : 3000);
    line.onstart(); line.onend(); line.onerror();
    assert.equal(speaker.active,false);
  }
  synth.speak = () => { throw Error(); };
  assert.equal(speaker.speak("异常",hooks),false);
  assert.deepEqual(done,[false,false,false]);
  assert.equal(speaker.active,false);
  assert.equal(timers.size,0);
  mic.close();
});

test("stream once through a thinking pause, keep the full turn and respect manual mode", async () => {
  const packets = [];
  const a = rig({adaptive:true,onChunk:data=>packets.push(Buffer.from(data))});
  await a.mic.ready;
  a.frames(60,0); a.frames(50,0.25); a.frames(75,0);
  assert.deepEqual(a.calls,["voice"]);
  assert.ok(packets.length>2);
  a.frames(80,-0.25); a.frames(119,0);
  assert.equal(a.calls.length,1);
  a.frames(1,0);
  assert.equal(a.calls.length,2);
  const all = Buffer.concat(packets);
  assert.deepEqual(all.subarray(0,a.calls[1].bytes.length),a.calls[1].bytes);
  assert.equal(a.calls[1].bytes.length,(60+50+75+80+8)*640);
  a.mic.close();
  const b = rig({adaptive:true,onChunk:()=>{},pauseMs:0});
  await b.mic.ready;
  b.frames(20,0.2); b.frames(310,0); b.frames(30,0.2);
  assert.deepEqual(b.calls,["voice"]);
  b.mic.submit(); b.mic.submit();
  assert.equal(b.calls[1].bytes.length,360*640);
  assert.equal(b.calls.length,2);
  b.mic.close();
});

test("streaming 180s limit includes pre-roll separately, overflow never becomes a command", async () => {
  const a = rig({adaptive:true,onChunk:()=>{},pauseMs:5000});
  await a.mic.ready;
  a.frames(70,0); a.frames(9000,0.18); a.frames(249,0);
  assert.equal(a.calls.length,1);
  a.frames(1,0);
  assert.equal(a.calls[1].bytes.length,5803520);
  a.frames(9001,0.18); a.mic.submit(); a.frames(250,0);
  assert.deepEqual(a.calls.slice(2),["voice","long"]);
  a.mic.close();
});
