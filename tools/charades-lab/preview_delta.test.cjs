"use strict";
// A: synthetic clocks, samples and pixels only. No tracks or browser permissions.
const {test} = require("node:test");
const assert = require("node:assert/strict");
const {Lease, Frames, Speech, HostAudio, limit, elapsed, select, utterance} =
  require("./preview_delta.cjs");

function mounted(end = 0, delay = 0) {
  const lease = new Lease(0, 0);
  assert.match(lease.notice, /一句.*12 秒.*前卷.*句尾/);
  lease.accept(lease.prepare, delay);
  lease.accept(lease.send("mounted", delay), end);
  return lease;
}

function open(start = 0, delay = 0) {
  const lease = mounted(delay, delay);
  lease.accept(lease.send("open", start), start);
  return lease;
}

function live(lease, until) {
  for (let at = lease.now + 1000; at <= until; at += 1000)
    lease.accept(lease.send("live", at), at);
}

test("G1: prepare latency is charged to mounting, opening and total time", () => {
  for (const delay of [0, 400]) {
    const lease = mounted(4999, delay);
    lease.accept(lease.send("open", 20000), 20999);
    live(lease, 299000);
    lease.accept(lease.send("live", 299400), 299401);
    lease.check(299999);
    assert.throws(() => lease.check(300000), /expired/);
    assert.throws(() => lease.send("turn", 300200));
  }
  for (const at of [5000, 5200]) assert.throws(() => mounted(at, 400));
  open(59999, 400);
  for (const at of [60000, 60200]) assert.throws(() => open(at, 400));
  for (const skew of [NaN, Infinity, -1]) assert.throws(() => new Lease(0, skew));
  assert.throws(() => new Lease(0, 2).check(4998));
  assert.throws(() => open(1).check(0));
  assert.throws(() => new Lease(0, 0).send("open", 0));
  for (const kind of ["mounted", "open"]) assert.throws(() => open().send(kind, 1));
});

test("G1: only a verified live receipt can refresh from the send instant", () => {
  const lease = mounted();
  lease.accept(lease.send("open", 0), 2800);
  assert.throws(() => lease.check(3000));
  for (const at of [2900, 3000, 3001]) {
    const l = open(), receipt = l.send("live", 1000);
    if (at < 3000) {
      l.accept(receipt, at);
      l.check(3999);
      assert.throws(() => l.check(4000));
    } else assert.throws(() => l.accept(receipt, at));
  }
  assert.throws(() => mounted().send("live", 1000));
  assert.throws(() => open().accept(open().send("live", 1), 2));
});

test("G1/Z5: independent turn and draft timeouts, both 30 s references start early", () => {
  for (const kind of ["turn", "target"]) {
    const duration = kind === "turn" ? 25000 : 5000;
    for (const delta of [-100, 0, 1]) {
      const lease = open();
      if (kind === "target") lease.accept(lease.send("turn", 0), 0);
      const ticket = lease.send(kind, 0), end = duration + delta;
      live(lease, Math.min(end, duration) - 1);
      if (delta >= 0) {
        assert.throws(() => lease.accept(ticket, end), new RegExp(kind));
      } else {
        lease.accept(ticket, end);
        live(lease, 29999);
        lease.check(29999);
        assert.throws(() => lease.check(30000));
      }
    }
  }
  const lease = open();
  lease.accept(lease.send("turn", 0), 1);
  live(lease, 29000);
  assert.throws(() => lease.accept(lease.send("target", 29999), 30000));
});

test("L: cancellation at each phase is final, including late in-flight successes", () => {
  const reasons = ["close", "revoked", "blur", "hidden", "ended", "mute", "source",
    "restriction", "offline", "suspended", "interrupt", "stop", "hmr", "remount",
    "runtime", "rollback", "selection", "applied", "base", "diff", "task", "unknown"];
  for (const phase of ["turn", "target", "adopt_delta"]) for (const why of reasons) {
    const l = open();
    if (phase !== "turn") l.accept(l.send("turn", 1), 2);
    if (phase === "adopt_delta") l.accept(l.send("target", 3), 4);
    const ticket = l.send(phase, 5);
    l.cancel(why);
    assert.throws(() => l.accept(ticket, 6));
    assert.throws(() => l.send("live", 7));
    assert.equal(l.unknown, phase === "adopt_delta");
  }
  const l = mounted();
  l.cancel("revoked");
  assert.throws(() => l.send("open", 1));
});

const windows = (n, volume = 0) => new Float32Array(n * 320).fill(volume);
const voiced = n => windows(n, 0.1);
const concat = (...parts) => Float32Array.from(parts.flatMap(p => Array.from(p)));

// Synthetic case only. Anchor samples bound each rendered quantum independently
// from message arrival. The processor never receives the host clock.
function rig() {
  const lease = open(), audio = new HostAudio(lease, "a", 10), proc = new Speech("a", lease);
  let cursor = 0;
  function advance() {
    const t = cursor / 16;
    if (lease.now >= 1000 && lease.deadline - t <= 1500)
      lease.accept(lease.send("live", t), t);
    const grant = audio.observe("a", cursor, cursor, t, t);
    proc.grant(grant);
    return grant;
  }
  const initial = advance();
  function push(samples, deliver = true) {
    const meta = proc.push(cursor, samples);
    cursor += samples.length;
    advance();
    if (deliver) audio.receive(meta, cursor / 16);
    return meta;
  }
  function feed(samples, quantum = 128) {
    for (let i = 0; i < samples.length; i += quantum) push(samples.subarray(i, i + quantum));
  }
  return {proc, audio, lease, push, feed, initial, now:() => cursor / 16};
}

test("G1: fixed sample ceiling, missing and stale grants, suspended host", () => {
  for (const [remaining, samples] of [[50,640],[26,256],[10,0],[9,0]])
    assert.equal(limit(16000, 3000-remaining, 3000, 10), 16000+samples);
  for (const m of [0, NaN, Infinity]) assert.throws(() => limit(0, 0, 3000, m));
  const packet = new Float32Array(128);
  assert.throws(() => new Speech("a").push(0, packet));
  for (const change of [{source:"b"}, {}, {seq:5}]) {
    const {proc, initial} = rig();
    assert.throws(() => proc.grant({...initial, ...change}));
  }
  const {proc, audio} = rig();
  for (let i = 0; i < 5; i++) proc.push(i * 128, packet);
  assert.throws(() => proc.push(640, packet));
  assert.throws(() => proc.grant(audio.observe("a", 640, 640, 40, 40)));
  const half = rig().proc;
  half.push(0, new Float32Array(601));
  assert.throws(() => half.push(601, packet));
});

test("G1/G2: invalid clocks, missing anchors, calibration and stale metadata fail closed", () => {
  for (const args of [["b",128,128,8,8],["a",128,120,8,8],["a",128,128,8,7],
                     ["a",128,128,-1,8],["a",128,128,8,Infinity]])
    assert.throws(() => rig().audio.observe(...args));
  const bare = rig();
  assert.throws(() => bare.audio.map(1));
  for (const lag of [11, 3000]) {
    const {proc,audio} = rig(), m = proc.push(0, new Float32Array(128));
    assert.throws(() => {
      audio.observe("a", 128, 128, 8, 8 + lag);
      audio.receive(m, 8 + lag);
    });
  }
  const {audio} = rig();
  audio.observe("a", 120, 127, 7, 8);
  audio.observe("a", 127, 130, 8, 9);
  audio.observe("a", 130, 134, 9, 10);
  assert.deepEqual(audio.map(128), [7,10]);
});

test("G2: actual message interval, payload continuity, source and sample sequence", () => {
  for (const gap of [249,249.1,250,251,258.5]) {
    const {push, audio} = rig(), messages = [];
    for (let i = 0; i < 31; i++) messages.push(push(new Float32Array(128), false));
    if (gap < 250) messages.forEach(m => audio.receive(m, gap));
    else assert.throws(() => audio.receive(messages[0], gap));
  }
  for (const change of [{source:"b"},{seq:1},{start:1},{length:0},{length:129}]) {
    const {audio,push} = rig(), m = push(new Float32Array(128), false);
    assert.throws(() => audio.receive({...m,...change}, 8));
  }
  for (const order of [[1],[0,2],[0,0],[0,1,0]]) {
    const {audio,push} = rig();
    const packets = Array.from({length:3}, () => push(new Float32Array(128), false));
    assert.throws(() => order.forEach(i => audio.receive(packets[i], 24)));
  }
  for (const chunk of [new Float32Array(0), Float32Array.of(NaN)]) assert.throws(() => rig().push(chunk));
});

test("G2: both ends enforce the first sample declared by the initial grant", () => {
  const data = new Float32Array(128);
  assert.throws(() => rig().proc.push(1, data), /packet/);
  const shifted = rig(), m = shifted.push(data, false);
  shifted.audio.observe("a", 256, 256, 16, 16);
  assert.throws(() => shifted.audio.receive({...m, start:1, end:129}, 16), /continuity/);

  const lease = open(), audio = new HostAudio(lease,"a",10), proc = new Speech("a", lease);
  proc.grant(audio.observe("a", 16000, 16000, 0, 0));
  const packet = proc.push(16000, data);
  audio.observe("a", 16128, 16128, 8, 8);
  audio.receive(packet, 8);
  assert.equal(audio.next, 16128);
});

test("G2: adaptive onset, exact pre-roll, variable quantum, false starts and no partial PCM", () => {
  const {audio,push,proc} = rig();
  for (let n = 0; n < 65; n++) push(windows(1));
  for (let n = 1; n <= 7; n++) {
    const meta = push(windows(1, .003));
    assert.equal(Object.hasOwn(meta, "pcm"), false);
    assert.equal(audio.candidate, n < 3 ? null : 68*320);
    assert.equal(audio.confirmed, n >= 7);
  }
  assert.throws(() => proc.take());
  for (const n of [1,2]) {
    const result = utterance(concat(voiced(n), windows(75), voiced(8), windows(50)));
    assert.equal(result.pcm.length, (60+8+8)*640);
    assert.equal(result.candidate, (n+75+3)*320);
  }
  assert.throws(() => utterance(concat(voiced(3), windows(26), voiced(10), windows(50))), /false/);
  const varied = rig();
  varied.feed(concat(voiced(8), windows(50)), 131);
  assert.equal(varied.audio.read(() => varied.proc.take(), varied.now()).length, 16*640);
});

test("G2: 49 vs 50 quiet windows, mixed endpoints, no second upload", () => {
  for (const pause of [30,49,50,51]) {
    const input = concat(voiced(10), windows(pause), voiced(10), windows(50));
    if (pause >= 50) assert.throws(() => utterance(input), /interrupt/);
    else {
      const {pcm,t0} = utterance(input);
      assert.equal(t0, (20+pause)*320);
      assert.equal(pcm.length, 2*(t0+2560));
      assert.equal(pcm.readInt16LE(0), 3276);
      assert.equal(pcm.readInt16LE(10*640), 0);
    }
  }
  const mixed = concat(voiced(11).subarray(160), windows(50), voiced(11).subarray(160), windows(50));
  assert.equal(utterance(mixed).t0, 71*320);
});

test("Z1–Z4: countdown and 12 s final limit include pre-roll, pauses and tail", () => {
  const {audio,feed,lease} = rig();
  feed(concat(windows(3),voiced(7)));
  assert.equal(audio.remaining, 11.6);
  assert.ok(lease.remaining > 299);
  feed(concat(windows(25),voiced(25)));
  assert.equal(audio.remaining, 10.6);
  feed(voiced(528));
  assert.equal(audio.remaining, 0);
  assert.equal(audio.ready, false);
  for (const n of [531,532,533]) {
    const input = concat(windows(60), voiced(n), windows(50));
    if (n > 532) assert.throws(() => utterance(input), /12/);
    else assert.equal(utterance(input).pcm.length, (60+n+8)*640);
  }
  assert.throws(() => utterance(concat(voiced(592),windows(10),voiced(1),windows(50))), /12/);
  assert.throws(() => utterance(voiced(592)), /incomplete/);
});

function ready() {
  const r = rig();
  r.feed(concat(voiced(10),windows(50)));
  assert.equal(r.audio.ready, true);
  return r;
}

test("G1/G2: no buffer read on late notice or cancellation, duration is checked", () => {
  for (const late of [false,true]) {
    const {audio,lease,now} = ready();
    let reads = 0;
    if (!late) lease.cancel("stop");
    assert.throws(() => audio.read(() => { reads++; }, late ? 3000 : now()));
    assert.equal(reads, 0);
  }
  assert.throws(() => ready().audio.read(() => Buffer.alloc(2), 1200));
  const r = ready();
  r.audio.read(() => r.proc.take(), r.now());
  assert.throws(() => r.audio.read(() => r.proc.take(), r.now()));
  const gap = ready();
  assert.throws(() => gap.audio.receive(gap.push(windows(1), false), 1450));
});

test("K1/K2: a click needs a fresh covered quiet window, no replay after an interruption", () => {
  for (const n of [1,2,3,5,7]) {
    const {audio,feed,now} = ready();
    const request = audio.click(n*320 + 60*320 - 1, now());
    if (n >= 3) assert.throws(() => feed(voiced(n)), /interrupt/);
    else feed(voiced(n));
    assert.equal(audio.allowed(request, now()), false);
    if (n < 3) {
      feed(windows(1));
      assert.equal(audio.allowed(request, now()), false);
      const fresh = audio.click(now()*16, now());
      feed(windows(1));
      assert.equal(audio.allowed(fresh, now()), true);
      assert.equal(audio.allowed(fresh, now()), false);
    }
  }
});

function pixel(at, ink = at >= 625 && at < 1345) {
  const width = 72, height = 54, data = new Uint8ClampedArray(width*height*4).fill(255);
  if (ink) for (let x = 4; x < 39; x += 6)
    for (let y = 21; y < 30; y++) data.set([220,30,30,255], 4*(y*width+x));
  return {at,width,height,data};
}

test("G2: 125 ms floor, two slots including in-progress capture, overflow rejects", () => {
  for (const [times,expected] of [[[10,110,210],[10,210]], [[0,50,100,150,200],[0,150]]]) {
    const frames = new Frames(), seen = [];
    for (const t of times) frames.sample(t,t,() => { seen.push(t); return pixel(t); });
    assert.deepEqual(seen, expected);
    assert.equal(frames.pending, 2);
    assert.throws(() => frames.sample(350,350,() => { seen.push(350); return pixel(350); }));
    assert.deepEqual(seen, expected);
  }
  const frames = new Frames();
  for (const t of [0,125]) frames.sample(t,t,() => pixel(t));
  frames.advance(249);
  frames.sample(250,250,() => pixel(250));
  assert.equal(frames.pending, 1);
  assert.equal(frames.peak, 6);
});

function sequence(cutoff, delay, range = [cutoff,cutoff]) {
  const frames = new Frames();
  for (let t = 0; t <= cutoff+delay; t += 125) {
    frames.advance(Math.min(t-delay,range[0]));
    frames.sample(t,t,() => pixel(t));
  }
  return frames.take(range);
}

test("G2: freeze at third window, never use a future restoration or ambiguous boundary", () => {
  for (const delay of [0,100]) {
    for (const [cutoff,kind] of [[1320,"none"],[1420,"middle"],[1845,"middle"]])
      assert.equal(sequence(cutoff,delay).kind, kind);
  }
  for (const range of [[1374,1376],[1374,1375],[1375,1376],[1375,1375]])
    assert.equal(sequence(1375,100,range).kind, "none");
  const frames = Array.from({length:16}, (_,i) => pixel(i*125));
  assert.equal(select(frames,1845).frame, frames[5]);
  assert.equal(select(frames,1875).kind, "middle"); // An identical white frame adds no evidence.
  const gap = frames.filter(f => f.at !== 250 && f.at !== 375);
  assert.equal(select(gap,1845).kind, "none");
});

test("G2: age, sample gap, and D5 latency use outward bounds", () => {
  for (const [t,kind] of [[3625,"middle"],[3626,"none"]]) {
    const frames = Array.from({length:29}, (_,i) => pixel(i*125));
    assert.equal(select(frames,t).kind, kind);
  }
  const frames = new Frames();
  for (const t of [0,125,250,375,500,625,750,875,1000,1125,1250,1375]) {
    frames.advance(t);
    frames.sample(t, t === 1375 ? 1376 : t, () => pixel(t));
  }
  assert.equal(frames.take([1375,1376]).kind, "none");
  assert.deepEqual(elapsed([2000,2002],7001), [4999,5001]);
  assert.deepEqual(elapsed([2000,2002],7000), [4998,5000]);
  assert.deepEqual(elapsed([2000,2002],3501), [1499,1501]);
  assert.throws(() => elapsed(null, 7000));
});

test("G1: old pre-roll is erased, cancellation clears audio and stops the source", () => {
  const {proc,lease,feed} = rig();
  feed(windows(68, 0.0001));
  assert.ok(proc.pcm.subarray(0,8*640).every(x => x === 0));
  assert.ok(proc.pcm.subarray(8*640).some(x => x !== 0));
  lease.cancel("stop");
  assert.ok(proc.pcm.every(x => x === 0));
  assert.throws(() => proc.push(68*320, voiced(1)));
});

test("G2: resolving an observation inside a capture must not rewind the selector", () => {
  const f = new Frames();
  for (let t = 0; t <= 1375; t += 125) {
    f.advance(t);
    f.sample(t,t+2,() => pixel(t));
    f.advance(t+1);
  }
  assert.equal(f.take([1400,1400]).kind, "middle");
  assert.equal(f.take([1400,1400]).kind, "none");
});

test("G1: a stale grant or an in-flight heartbeat cannot admit old metadata", () => {
  const r = rig();
  const packets = Array.from({length:3}, () => r.push(new Float32Array(128),false));
  for (const packet of packets.slice(0,2)) r.audio.receive(packet,24);
  assert.throws(() => r.audio.receive({...packets[2],grant:0},24), /continuity/);

  const stale = rig(), m = stale.push(new Float32Array(128),false);
  assert.throws(() => stale.audio.receive(m,8,258), /continuity/);

  const lease = open();
  lease.check(2980);
  const host = new HostAudio(lease,"a",10), proc = new Speech("a",lease);
  proc.grant(host.observe("a",0,0,2980,2980));
  const packet = proc.push(0,new Float32Array(160));
  lease.accept(lease.send("live",2985),2986);
  host.observe("a",160,160,3000,3000);
  assert.throws(() => host.receive(packet,3000), /calibration/);
  assert.ok(proc.stopped);
});

test("G1: total and heartbeat deadlines bound both sides of a pixel read", () => {
  assert.throws(() => new Frames(mounted()));
  for (const delay of [0,400]) {
    for (const [start,end,count] of [[299999,300000,1],[300000,300000,0],[300200,300200,0]]) {
      const lease = open(20000,delay), frames = new Frames(lease);
      live(lease,299000);
      lease.accept(lease.send("live",299400),299401);
      let reads = 0;
      frames.sample(299800,299801,() => pixel(299800));
      assert.throws(() => frames.sample(start,end,() => { reads++; return pixel(start); }));
      assert.equal(reads,count);
      assert.equal(lease.closed,"expired");
      assert.equal(frames.pending,0);
      assert.equal(frames.take([start,end]).kind,"none");
    }
  }
  const lease = open(), frames = new Frames(lease);
  let reads = 0;
  assert.throws(() => frames.sample(3000,3000,() => { reads++; return pixel(3000); }));
  assert.equal(reads,0);
});

test("G2: uncertainty spanning 250 ms or 3000 ms cannot turn into unique evidence", () => {
  for (const [lo,hi,kind] of [[1624,1625,"middle"],[1625,1626,"none"],
                               [3624,3625,"middle"],[3625,3626,"none"]]) {
    const frames = new Frames();
    const last = lo < 2000 ? 1375 : 3500;
    for (let t = 0; t <= last; t += 125) {
      frames.advance(t);
      frames.sample(t,t,() => pixel(t));
    }
    assert.equal(frames.take([lo,hi]).kind,kind);
  }
});

test("G2: delaying candidate and last-voice notices does not move their source bounds", () => {
  for (const delay of [0,100]) {
    for (const [time,kind] of [[1320,"none"],[1420,"middle"],[1845,"middle"]]) {
      const lease = open(), start = time - 60;
      lease.check(start);
      const host = new HostAudio(lease,"a",10), proc = new Speech("a",lease);
      proc.grant(host.observe("a",0,0,start,start));
      const backlog = [];
      for (let n = 1; n <= 7 + delay/20; n++) {
        const at = start + 20*n, end = n*320;
        const packet = proc.push(end-320, n <= 7 ? voiced(1) : windows(1));
        proc.grant(host.observe("a",end,end,at,at));
        backlog.push(packet);
        if (n > delay/20) host.receive(backlog.shift(),at);
      }
      assert.equal(host.candidate,3*320);
      assert.equal(host.t0,7*320);
      assert.deepEqual(host.cutoff,[time-20,time]);
      assert.equal(sequence(time,delay,host.cutoff).kind,kind);
      assert.deepEqual(elapsed(host.lastVoice,time+5080),[5000,5020]);
    }
  }
});

test("G2: delayed first receipt and independent next gap, 31 phases × 12 gaps", () => {
  const gaps = [12,40,125,200,232,240,248,249,249.1,249.9,250,251];
  const silence = new Float32Array(128);
  const counts = {admitted:0, earlyStop:0, stopped:0, latePass:0};
  for (let first = 8; first <= 248; first += 8) for (const gap of gaps) {
    const r = rig(), pending = [];
    function render(until) {
      while (r.now() + 8 <= until) pending.push(r.push(silence,false));
    }
    render(first);
    r.audio.receive(pending.shift(),first);
    render(first + gap);
    try {
      for (const m of pending) r.audio.receive(m,first + gap);
      assert.equal(r.audio.next,r.now()*16);
      counts[gap < 250 ? "admitted" : "latePass"]++;
    } catch (error) {
      if (!r.lease.closed) throw error;
      counts[gap < 250 ? "earlyStop" : "stopped"]++;
    }
  }
  assert.deepEqual(counts,{admitted:310, earlyStop:0, stopped:62, latePass:0});
});

test("G2: a trickle cannot revive obsolete grants or grow timing metadata indefinitely", () => {
  const r = rig(), pending = [], silence = new Float32Array(128);
  for (const at of [248,496]) {
    while (r.now() < at) pending.push(r.push(silence,false));
    r.audio.receive(pending.shift(),at);
  }
  assert.throws(() => r.audio.receive(pending.shift(),516), /backlog/);
  assert.equal(r.audio.anchors.length,0);

  const repeated = rig();
  assert.throws(() => {
    for (let i = 0; i < 8002; i++) repeated.audio.observe("a",0,0,0,0);
  }, /backlog/);
  assert.equal(repeated.audio.anchors.length,0);
});

test("G2: unread metadata blocks PCM access and cannot authorize a click", () => {
  const early = ready();
  early.push(voiced(1),false);
  let reads = 0;
  assert.throws(() => early.audio.read(() => { reads++; return early.proc.take(); },early.now()));
  assert.equal(reads,0);

  const late = ready();
  assert.throws(() => late.audio.read(() => {
    const pcm = late.proc.take();
    late.push(voiced(1),false);
    return pcm;
  },late.now()));

  const r = ready(), ticket = r.audio.click(r.now()*16,r.now());
  r.push(windows(1));
  const pending = r.push(voiced(1),false);
  assert.equal(r.audio.allowed(ticket,r.now()),false);
  assert.equal(r.audio.click(r.now()*16-1,r.now()),null);
  r.audio.receive(pending,r.now());
  r.push(windows(1));
  assert.equal(r.audio.allowed(ticket,r.now()),false);
  const fresh = r.audio.click(r.now()*16,r.now());
  r.push(windows(1));
  assert.equal(r.audio.allowed(fresh,r.now()),true);
});

test("G2: a click spanning two windows needs quiet through its upper bound", () => {
  for (const scenario of ["pending", "interrupted", "quiet"]) {
    const {audio, proc, feed, now} = ready();
    const nominal = now()*16, upper = nominal + 320;
    proc.grant(audio.observe("a", nominal, upper, now(), now()));
    assert.equal(audio.click(nominal, now()), null);
    const ticket = audio.click(upper, now());
    assert.ok(ticket);
    feed(windows(1), 320);
    if (scenario === "interrupted") feed(voiced(1));
    if (scenario === "quiet") feed(windows(1));
    assert.equal(audio.allowed(ticket, now()), scenario === "quiet");
  }
});

test("G2: the first audio anchor starts at or after activation, including its lower bound", () => {
  const early = open(100), host = new HostAudio(early,"a",10);
  assert.throws(() => host.observe("a",0,0,99.9,101), /clock/);
  assert.equal(early.closed,"clock");
  for (const start of [100,101]) {
    const lease = open(100), audio = new HostAudio(lease,"a",10), proc = new Speech("a",lease);
    proc.grant(audio.observe("a",0,0,start,start));
    const m = proc.push(0,new Float32Array(128));
    audio.observe("a",128,128,start+8,start+8);
    audio.receive(m,start+14);
    // A later observation can straddle receipt of a delayed earlier packet.
    audio.observe("a",256,256,start+12,start+16);
    assert.deepEqual(audio.map(256),[start+8,start+16]);
  }
});

function restored(span = 0) {
  const f = new Frames();
  for (let t = 0; t <= 3500; t += 125) {
    f.advance(t);
    f.sample(t,t === 625 ? t+span : t,() => pixel(t));
  }
  f.advance(3625);
  return f;
}

function expectCleared(f, now) {
  assert.throws(() => f.expire(now), /unverifiable frames/);
  assert.equal(f.closed,true);
  assert.equal(f.pending,0);
  assert.equal(f.history.length,0);
  assert.equal(f.selector.take(now).kind,"none");
  assert.throws(() => f.sample(now+125,now+125,() => pixel(now+125)));
}

test("G2: the 625 ms representative survives exactly 3000 ms without a new frame", () => {
  const exact = restored();
  exact.expire(3625);
  assert.equal(exact.take([3625,3625]).frame.at,625);
  const gone = restored();
  gone.advance(3625.1);
  gone.expire(3625.1);
  assert.equal(gone.take([3625.1,3625.1]).kind,"none");
  const stalled = restored();
  stalled.expire(3625);
  expectCleared(stalled,3625.1);
  const pending = new Frames();
  pending.sample(625,625,() => pixel(625));
  pending.expire(3625);
  assert.equal(pending.pending,1);
  expectCleared(pending,3625.1);
});

test("G2: a pending capture can pin the selector behind the VAD watermark", () => {
  const outcomes = [3627,3628,3749,3750,3751].map(now => {
    const f = restored();
    f.sample(3625,3627,() => pixel(3625));
    f.advance(3626);
    let stopped = false;
    try { f.expire(now); }
    catch (error) {
      assert.match(error.message,/unverifiable frames/);
      stopped = f.closed && !f.pending && !f.history.length;
    }
    // Probe at the selector's own last tick. Using now would mask a leak.
    return [stopped, f.selector.take(3625).kind];
  });
  assert.deepEqual(outcomes,Array(5).fill([true,"none"]));
});

test("G2: independent cleanup rejects a capture whose age may straddle the limit", () => {
  const f = restored(2);
  f.advance(3626);
  expectCleared(f,3626);
});
