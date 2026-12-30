"use strict";
const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const {createRecall} = require("./recall.js");
const script = fs.readFileSync(path.join(__dirname,"dialogue_frame.js"),"utf8");

// Fake clock, restricted track and pixel source. No device or application page.
function rig(options = {}) {
  let now = 0, id = 0, observer, ink = false, lost = 0, prompts = 0, restricted = false;
  const callbacks = new Map(), timers = new Map(), intervals = new Map();
  const scratches = [], times = [], expiry = [];
  const window = Object.assign(new EventTarget(), {devicePixelRatio:1});
  const frame = Object.assign(new EventTarget(), {
    src:"http://127.0.0.1:4545/" + "f".repeat(32) + "/",
    contentWindow:{}, hasAttribute:() => false, checkVisibility:() => true, matches:() => false,
    getBoundingClientRect:() => ({width:800,height:400,left:0,top:0,right:800,bottom:400})
  });
  const stage = {firstElementChild:frame, childElementCount:1, isConnected:true};
  const track = {
    kind:"video", readyState:"live", enabled:true, muted:false,
    getSettings:() => ({displaySurface:"browser"}),
    async restrictTo(target) {
      assert.equal(target, stage);
      assert.equal(video.srcObject, null);
      await options.restrict;
      restricted = true;
    },
    async applyConstraints() { assert.equal(restricted, true); },
    stop() { this.readyState = "ended"; },
  };
  const stream = {getTracks:() => [track]};
  const navigator = {onLine:true, mediaDevices:{async getDisplayMedia(grant) {
    prompts++;
    assert.equal(grant.audio, false);
    return stream;
  }}};
  const video = Object.assign(new EventTarget(), {
    videoWidth:800, videoHeight:400, srcObject:null,
    async play() { assert.equal(restricted,true); },
    requestVideoFrameCallback(fn) {
      assert.equal(restricted,true);
      assert.equal(callbacks.size,0);
      callbacks.set(++id, fn);
      return id;
    },
    cancelVideoFrameCallback(key) { callbacks.delete(key); }
  });
  const document = Object.assign(new EventTarget(), {hidden:false, createElement(name) {
    if (name === "video") return video;
    assert.equal(name, "canvas");
    const canvas = {getContext:() => ({
      drawImage(el) { assert.equal(el.srcObject,stream); },
      getImageData(x,y,w,h) {
        assert.equal(w,480);
        assert.equal(h,240);
        if (options.drawError) throw Error("unreadable");
        const data = new Uint8ClampedArray(w*h*4).fill(255);
        if (ink) {
          for (let j = 40; j < 50; j++) for (let i = 10; i < 52; i += 4) {
            data.set([201,7,7,255],4*(j*w+i));
          }
        }
        return {data};
      }
    })};
    scratches.push(canvas);
    return canvas;
  }});
  const env = vm.createContext({
    navigator, window, document, URL, AbortController, innerHeight:900, innerWidth:1440,
    location:{origin:"http://127.0.0.1:4444"}, performance:{now:() => now},
    RestrictionTarget:window.RestrictionTarget = {fromElement:async el => el},
    MutationObserver:class { constructor(fn) { observer = fn; } observe() {} disconnect() {} },
    setTimeout(fn, ms) { timers.set(++id, {fn,ms}); return id; },
    clearTimeout(key) { timers.delete(key); },
    setInterval(fn) { intervals.set(++id,fn); return id; },
    clearInterval(key) { intervals.delete(key); },
    createRecall() {
      const selector = createRecall();
      return {...selector,
        push(sample) { times.push(sample.at); selector.push(sample); },
        expire(at) { expiry.push(at); selector.expire(at); }};
    },
  });
  vm.runInContext(script,env);
  const visibleCanvas = {width:0,height:0,getContext:() => ({drawImage() {}})};
  const api = env.openDialogueFrame({stage,frame,canvas:visibleCanvas,onLost:() => lost++,
    pixelsOnly:true,...options.mode});
  function deliver(at, label=false, presentationTime=at) {
    now = at;
    ink = label;
    const [[key,fn]] = callbacks;
    callbacks.delete(key);
    fn(at,{presentationTime});
    assert.ok(scratches.every(c => !c.width && !c.height));
  }
  function flash() {
    deliver(100);
    deliver(200,true);
    deliver(300,true);
    deliver(400);
  }
  function tick(at) {
    now = at;
    for (const fn of [...intervals.values()]) fn();
  }
  function stopped(count=1) {
    assert.equal(lost,count);
    assert.equal(api.recallValid(),false);
    assert.equal(api.takeRecall().frame,null);
    assert.equal(track.readyState,"ended");
    assert.equal(video.srcObject,null);
    assert.equal(callbacks.size + timers.size + intervals.size,0);
  }
  return {api, frame, track, video, stream, window, document, navigator, visibleCanvas,
    times, callbacks, prompts:() => prompts, expiry, timers, intervals, deliver, flash, tick,
    stopped, mutate:() => observer()};
}

const recall = {mode:{recall:true}};

test("ordinary capture remains manual and does not sample history", async () => {
  const r = rig();
  await r.api.ready;
  assert.equal(r.callbacks.size + r.intervals.size + r.timers.size,0);
  assert.equal(r.api.recallValid(),false);
  const capture = r.api.capture();
  r.deliver(120);
  assert.equal((await capture).width,480);
  assert.equal(r.times.length,0);
  r.api.close();
  r.stopped(0);
});

test("pixel mode mandatory, restriction failure and late permission never attach media", async () => {
  const incompatible = rig({mode:{recall:true,pixelsOnly:false}});
  await assert.rejects(incompatible.api.ready);
  assert.equal(incompatible.prompts(),0);
  for (const late of [false,true]) {
    let resolve, reject;
    const restrict = new Promise((ok,fail) => { resolve = ok; reject = fail; });
    const r = rig({...recall,restrict});
    await new Promise(setImmediate);
    assert.equal(r.video.srcObject,null);
    assert.equal(r.callbacks.size,0);
    if (late) { r.api.close(); resolve(); }
    else reject(Error("restriction failed"));
    await assert.rejects(r.api.ready);
    r.stopped(late ? 0 : 1);
  }
});

test("detached samples, one-use snapshots and stale callback rejection", async () => {
  const r = rig(recall);
  await r.api.ready;
  await assert.rejects(r.api.capture());
  r.flash();
  const [stale] = r.callbacks.values();
  const result = r.api.takeRecall();
  assert.equal(result.kind,"top");
  assert.equal(result.frame.at,200);
  assert.equal(r.visibleCanvas.width,0);
  stale(500);
  r.deliver(510,true,350);
  r.deliver(900,true,520);
  assert.deepEqual(r.times,[100,200,300,400]);
  assert.equal(r.api.takeRecall().kind,"none");
  r.deliver(1000);
  r.api.clearRecall();
  assert.equal(r.callbacks.size,1);
  r.api.close();
  r.stopped(0);
});

test("stationary frames expire independently and authorization has a hard deadline", async () => {
  const r = rig(recall);
  await r.api.ready;
  r.flash();
  r.tick(3300);
  assert.deepEqual(r.expiry,[3300]);
  assert.equal(r.api.takeRecall().kind,"none");
  r.tick(300000);
  r.stopped();
});

test("pause discards all pixels and stale callbacks, resume starts clean", async () => {
  const r = rig(recall);
  await r.api.ready;
  r.flash();
  const [stale] = r.callbacks.values();
  const [oldTick] = r.intervals.values();
  r.api.pause(true);
  oldTick();
  assert.equal(r.track.enabled,false);
  assert.equal(r.callbacks.size + r.intervals.size,0);
  assert.equal(r.api.takeRecall().kind,"none");
  r.api.pause(false);
  stale(500);
  assert.equal(r.api.takeRecall().kind,"none");
  assert.equal(r.times.length,4);
  r.api.close();
  r.stopped(0);
});

test("source, restriction, visibility or geometry loss prevents old references", async () => {
  for (const invalidate of [
    r => { r.frame.src += "changed"; r.api.takeRecall(); },
    r => { r.stream.getTracks = () => [r.track, {}]; r.tick(500); },
    r => { r.video.srcObject = null; r.tick(500); },
    r => { r.video.videoWidth++; r.video.dispatchEvent(new Event("resize")); },
    r => { r.window.devicePixelRatio++; r.tick(500); },
    r => { r.track.onmute(); },
    r => { r.frame.dispatchEvent(new Event("load")); },
    r => { r.mutate(); },
    r => { r.document.hidden = true; r.document.dispatchEvent(new Event("visibilitychange")); },
    r => { r.window.dispatchEvent(new Event("offline")); },
  ]) {
    const r = rig(recall);
    await r.api.ready;
    r.flash();
    const [stale] = r.callbacks.values();
    invalidate(r);
    stale(500);
    r.stopped();
  }
  const error = rig({...recall,drawError:true});
  await error.api.ready;
  error.deliver(100);
  error.stopped();
});
