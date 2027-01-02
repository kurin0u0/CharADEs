"use strict";
// Offline #111 components. Times are local monotonic milliseconds, positions
// are absolute 16 kHz sample boundaries. No DOM, permissions or transport.
const {createRecall} = require("./recall.js");
const size = 320, tail = 8 * size, max = 192000;
const finite = Number.isFinite;
const position = n => Number.isSafeInteger(n) && n >= 0;
function requireValid(ok, reason) {
  if (!ok) throw new Error(reason);
}

// Count every budget from just before dispatch, including time in flight.
// A ticket is an opaque local identity; the server validates its own refs.
class Lease {
  constructor(start, skew) {
    requireValid(finite(start) && finite(skew) && skew >= 0, "clock");
    this.notice = "本次只听一句，最多 12 秒，含前卷和句尾。之后仅检测插话。";
    this.now = start;
    this.skew = skew;
    this.total = start + 300000 - skew;
    this.stage = start + 5000 - skew;
    this.live = Infinity;
    this.expected = "prepare";
    this.cleanup = new Set();
    this.prepare = this.send("prepare", start);
  }
  get deadline() { return Math.min(this.total, this.stage, this.live); }
  get remaining() { return Math.max(0, this.total - this.now) / 1000; }

  cancel(why) {
    if (this.closed) return;
    this.closed = why || "stop";
    this.unknown = this.ticket?.kind === "adopt_delta";
    this.ticket = this.heartbeat = null;
    for (const dispose of this.cleanup) dispose();
    this.cleanup.clear();
  }
  fail(why) {
    this.cancel(why);
    throw new Error(why);
  }
  check(at) {
    if (this.closed) throw new Error(this.closed);
    if (!finite(at) || at < this.now) this.fail("clock");
    this.now = at;
    if (at >= this.total || at >= this.live) this.fail("expired");
    if (at >= this.stage) this.fail(this.expected + " expired");
  }
  send(kind, at) {
    this.check(at);
    const ticket = Object.freeze({kind, at});
    if (kind === "live") {
      if (!finite(this.live) || this.heartbeat) this.fail("heartbeat");
      this.heartbeat = ticket;
    } else {
      if (kind !== this.expected || this.ticket) this.fail("phase");
      this.ticket = ticket;
      const ms = {open:3000, turn:25000, target:5000}[kind];
      if (ms) this.stage = Math.min(this.stage, at + ms - this.skew);
    }
    this.check(at);
    return ticket;
  }
  accept(ticket, at) {
    this.check(at);
    if (ticket && ticket === this.heartbeat) {
      this.heartbeat = null;
      this.live = ticket.at + 3000 - this.skew;
    } else {
      if (!ticket || ticket !== this.ticket) this.fail("receipt");
      this.ticket = null;
      switch (ticket.kind) {
        case "prepare": this.expected = "mounted"; break;
        case "mounted":
          this.expected = "open";
          this.stage = this.prepare.at + 60000 - this.skew;
          break;
        case "open":
          this.expected = "turn";
          this.live = ticket.at + 3000 - this.skew;
          this.stage = Infinity;
          break;
        case "turn":
        case "target":
          this.expected = ticket.kind === "turn" ? "target" : "adopt_delta";
          this.stage = ticket.at + 30000 - this.skew;
          break;
        case "adopt_delta": return this.cancel("done");
      }
    }
    this.check(at);
  }
}

function limit(f, h, deadline, margin) {
  requireValid(position(f) && [h,deadline,margin].every(finite) && margin > 0, "calibration");
  const end = f + Math.max(0, Math.min(640, Math.floor(16 * (deadline - h - margin))));
  requireValid(position(end), "position");
  return end;
}

// Both ends derive boundaries from the same stream of window decisions.
// The host only advances after the corresponding packet is admissible.
class Boundaries {
  candidate = null;
  confirmed = false;
  ready = false;
  loud = 0;
  quiet = 0;
  interrupts = 0;
  remaining = 12;

  step(end, high, voiced) {
    if (this.ready) {
      if (high) this.interrupts++;
      this.loud = high ? this.loud + 1 : 0;
      requireValid(this.loud < 3, "interrupt");
      return;
    }
    if (this.candidate === null) {
      this.loud = high ? this.loud + 1 : 0;
      if (this.loud < 3) return;
      this.candidate = end;
      this.start = Math.max(this.origin, end - 63*size);
      this.voices = 2;
    }
    this.remaining = Math.max(0, Math.floor((max - (end - this.start) - tail) / 1600)) / 10;
    if (voiced) {
      requireValid(end - this.start + tail <= max, "12 seconds exceeded");
      this.confirmed = ++this.voices >= 7;
      this.t0 = end;
      this.quiet = 0;
    } else {
      ++this.quiet;
      requireValid(this.confirmed || this.quiet < 26, "false start");
      if (this.quiet === 50) {
        this.ready = true;
        this.loud = 0;
      }
    }
  }
}

// Source side. The ring can hold 12 s including the entire pre-roll and tail.
// There is no second audio buffer, streaming path or manual partial submit.
class Speech extends Boundaries {
  constructor(source, lease) {
    super();
    // The isolated adapter forwards terminal source faults and host cancellation.
    this.lease = lease;
    lease?.cleanup.add(() => this.stop());
    this.source = source;
    this.pcm = Buffer.alloc(max * 2);
    this.seq = this.energy = this.count = 0;
    this.idle = [];
    this.trigger = .012;
    this.release = .008;
  }
  stop() {
    this.stopped = true;
    this.pcm.fill(0);
    this.energy = 0;
    this.idle.length = 0;
  }
  grant(g) {
    if (this.stopped || !g || g.source !== this.source || !position(g.from) || !position(g.end) ||
        g.seq !== (this.granted?.seq ?? -1) + 1 || g.end <= g.from || g.end > g.from + 640 ||
        (this.granted && (g.from > this.next || g.from < this.granted.from ||
          this.next === this.granted.end))) {
      this.stop();
      this.lease?.cancel("grant");
      throw new Error("grant");
    }
    this.next ??= g.from;
    this.granted = g;
  }
  window(end) {
    const rms = Math.sqrt(this.energy / size);
    this.energy = this.count = 0;
    const high = rms >= this.trigger, voiced = rms >= this.release;
    if (this.candidate === null && !high) {
      // Same idle floor as dialogueVad, frozen at the first candidate.
      this.idle.push(rms);
      if (this.idle.length > 40) this.idle.shift();
      if (this.idle.length >= 5) {
        const floor = [...this.idle].sort((a,b) => a-b)[Math.floor(this.idle.length/5)];
        this.trigger = Math.max(.002, 3*floor);
        this.release = Math.max(.0014, 1.8*floor);
      }
    }
    this.step(end, high, voiced);
    if (this.candidate === null) {
      // Drop idle history beyond 60 windows, keeping the onset streak separately.
      const keep = end - (60 + this.loud)*size;
      while (this.oldest < keep) this.pcm.writeInt16LE(0, 2*(this.oldest++ % max));
    }
    return {end, high, voiced};
  }
  push(start, data) {
    try {
      const g = this.granted;
      requireValid(!this.stopped && g && position(start) && start >= g.from &&
        start === this.next && data instanceof Float32Array &&
        data.length && start + data.length <= g.end, "packet");
      this.origin ??= start;
      this.oldest ??= start;
      const windows = [];
      for (let i = 0; i < data.length; i++) {
        const x = data[i], at = start + i;
        requireValid(finite(x), "sample");
        if (!this.ready && (this.candidate === null || at - this.start < max))
          this.pcm.writeInt16LE(Math.max(-32768, Math.min(32767, x*32768)), 2*(at % max));
        this.energy += x*x;
        if (++this.count === size) windows.push(this.window(at+1));
      }
      this.next = start + data.length;
      return {source:this.source, grant:g.seq, seq:this.seq++, start, length:data.length,
        end:this.next, windows};
    } catch (error) {
      this.stop();
      this.lease?.cancel(error.message);
      throw error;
    }
  }
  take() {
    requireValid(!this.stopped && this.ready && !this.taken, "incomplete");
    this.taken = true;
    const length = (this.t0 + tail - this.start) * 2, offset = 2*(this.start % max);
    const result = Buffer.alloc(length);
    const copied = this.pcm.copy(result, 0, offset, offset + length);
    if (copied < length) this.pcm.copy(result, copied, 0, length - copied);
    this.pcm.fill(0);
    return result;
  }
}

// The first delivered packet and the next batch can each wait just under
// one message interval. Limit outstanding metadata separately from that gap.
const gapMs = 250, backlogMs = 2 * gapMs, backlogSamples = 16 * backlogMs;

// No foreign absolute clock enters this object. The injected observations
// already include outward rounding, render-quantum and read precision bounds.
class HostAudio extends Boundaries {
  constructor(lease, source, margin) {
    super();
    requireValid(!lease.closed && lease.expected === "turn" && !lease.ticket &&
      finite(margin) && margin > 0 && source, "not open");
    this.lease = lease;
    this.source = source;
    this.margin = margin;
    this.last = lease.now;
    this.anchors = [];
    this.seq = this.serial = 0;
    this.usedGrant = -1;
    lease.cleanup.add(() => { this.anchors.length = 0; this.gesture = null; });
  }
  observe(source, from, to, lo, hi) {
    const l = this.lease;
    l.check(hi);
    const prev = this.anchors.at(-1);
    if (source !== this.source || !position(from) || !position(to) || from > to ||
        !finite(lo) || lo > hi || lo < (prev?.hi ?? this.last) ||
        (prev && (prev.from > from || prev.to > to)))
      l.fail("clock");
    const end = limit(from, hi, l.deadline, this.margin);
    if (end <= from || hi - this.last >= gapMs) l.fail("stalled");
    const g = Object.freeze({source, from, to, lo, hi, end, deadline:l.deadline, seq:this.serial++});
    // The first grant declares the exact first sample of this synthetic source.
    this.next ??= from;
    // Retire grants only after progress rules out their reuse. Keep the
    // predecessor for the next end mapping, subject to the absolute age cap.
    while (this.anchors.length) {
      const [first,second] = this.anchors;
      const retired = first.seq < this.usedGrant || first.end <= this.next;
      if (hi - first.hi < backlogMs && !(retired && second?.to <= this.next)) break;
      this.anchors.shift();
    }
    // One observation per sample plus the two bracketing points is enough
    // even for 1-sample packets. Repeated readings cannot grow without bound.
    if (to - this.next > backlogSamples || this.anchors.length >= backlogSamples + 2)
      l.fail("backlog");
    this.anchors.push(g);
    return g;
  }
  map(end) {
    const left = this.anchors.findLast(a => a.to < end);
    const right = this.anchors.find(a => a.from >= end);
    if (!left || !right || left.hi > right.lo) this.lease.fail("anchor");
    return [left.lo, right.hi];
  }
  receive(m, arrived, now = arrived) {
    const l = this.lease;
    l.check(now);
    const g = this.anchors.find(a => a.seq === m?.grant);
    if (!g || !finite(arrived) || arrived < g.hi || arrived > now || arrived < this.last ||
        arrived - this.last >= gapMs || now - arrived >= gapMs || m.grant < this.usedGrant ||
        m.source !== this.source || m.seq !== this.seq ||
        !position(m.start) || !position(m.length) || !m.length || m.end !== m.start + m.length ||
        m.start < g.from || m.end > g.end || m.start !== this.next ||
        !Array.isArray(m.windows)) l.fail("continuity");
    if (now - g.hi >= backlogMs) l.fail("backlog");
    const [, latest] = this.map(m.end);
    if (latest >= g.deadline || latest > g.hi + (m.end - g.from)/16 + this.margin)
      l.fail("calibration");
    this.origin ??= m.start;
    this.covered ??= m.start;
    for (const w of m.windows) {
      if (!w || w.end !== this.covered + size || w.end > m.end ||
          typeof w.high !== "boolean" || typeof w.voiced !== "boolean" || (w.high && !w.voiced))
        l.fail("window");
      try { this.step(w.end, w.high, w.voiced); }
      catch (error) { l.fail(error.message); }
      this.covered = w.end;
      if (this.candidate === w.end) this.cutoff = this.map(w.end);
      if (this.t0 === w.end) this.lastVoice = this.map(w.end);
    }
    if (m.end - this.covered >= size) l.fail("missing window");
    this.next = m.end;
    this.last = arrived;
    this.usedGrant = m.grant;
    this.seq++;
  }
  check(at) {
    this.lease.check(at);
    if (at - this.last >= gapMs) this.lease.fail("stalled");
  }
  get caughtUp() { return this.next >= this.anchors.at(-1)?.to; }
  read(fetch, at) {
    this.check(at);
    if (!this.ready || this.readOnce || this.loud || !this.caughtUp) this.lease.fail("incomplete");
    this.readOnce = true;
    const pcm = fetch();
    this.check(this.lease.now);
    if (!this.caughtUp || this.loud) this.lease.fail("incomplete");
    if (!Buffer.isBuffer(pcm) || pcm.length !== 2*(this.t0 + tail - this.start))
      this.lease.fail("length");
    return pcm;
  }
  // frame is the upper bound of the click position, never a nominal sample.
  click(frame, at) {
    this.check(at);
    this.gesture = this.ready && !this.loud && position(frame) && frame >= this.anchors.at(-1)?.to
      ? {frame, interruptions:this.interrupts} : null;
    return this.gesture;
  }
  allowed(ticket, at) {
    if (this.lease.closed || !ticket || ticket !== this.gesture) return false;
    this.check(at);
    this.gesture = null;
    return this.caughtUp && ticket.interruptions === this.interrupts &&
      !this.loud && this.covered > ticket.frame;
  }
}

const empty = () => ({kind:"none", frame:null});
const white = frame => frame.data.every(x => x === 255);

// The original selector owns at most four references. The other two slots
// include a capture in progress. Metadata has no pixel references.
class Frames {
  // With a lease, model the host read. Without one this is the selector for
  // already materialized synthetic frames, with no authority to use a device.
  constructor(lease) {
    if (!lease) return;
    this.lease = lease;
    this.check(lease.now);
    lease.cleanup.add(() => this.close());
  }
  check(at) {
    if (!this.lease) return;
    this.lease.check(at);
    if (this.lease.expected !== "turn" || this.lease.ticket) this.lease.fail("not open");
  }
  selector = createRecall();
  queue = [];
  history = [];
  watermark = -Infinity;
  last = -Infinity;
  peak = 0; // Reserved upper bound, not a heap measurement.
  get pending() { return this.queue.length; }
  close() {
    this.closed = true;
    this.queue.length = this.history.length = 0;
    this.selector.clear();
  }
  fail() {
    this.close();
    this.lease?.cancel("unverifiable frames");
    throw new Error("unverifiable frames");
  }
  sample(lo, hi, read) {
    this.check(lo);
    if (this.closed || !finite(lo) || !finite(hi) || hi < lo || lo < this.last || lo < this.watermark) this.fail();
    if (lo - this.last < 125) return false;
    if (this.pending >= 2) this.fail();
    const slot = {lo, hi};
    this.queue.push(slot);
    this.peak = Math.max(this.peak, 4 + this.pending);
    this.last = lo;
    let f;
    try { f = read(); } catch { this.fail(); }
    this.check(hi);
    if (this.closed || !f || !position(f.width) || !position(f.height) ||
        !f.width || !f.height || Math.max(f.width,f.height) > 480 ||
        !(f.data instanceof Uint8ClampedArray) || f.data.length !== 4*f.width*f.height ||
        f.at !== lo || (this.width && (f.width !== this.width || f.height !== this.height)))
      this.fail();
    this.width = f.width;
    this.height = f.height;
    slot.frame = f;
    return true;
  }
  // Only advance past a frame after admitted VAD windows rule out an earlier
  // candidate. Never feed an arrival timestamp to the stateful selector.
  advance(bound) {
    if (this.closed || !finite(bound) || bound < this.watermark) this.fail();
    this.watermark = bound;
    while (this.pending && this.queue[0].hi < bound) {
      const {lo,hi,frame} = this.queue.shift();
      if (!frame) this.fail();
      if (finite(this.processed) && hi - this.processed > 250) {
        this.selector.clear();
        this.gap = true;
      }
      this.processed = lo;
      this.history.push({lo,hi});
      this.blank = white(frame);
      this.selector.push(frame);
    }
    // A pending capture can straddle the watermark. Never advance the
    // selector past its timestamp before its ordering has been resolved.
    // Retain age evidence for every frame the selector may still own.
    const tick = this.pending ? Math.min(bound, this.queue[0].lo) : bound;
    this.selector.expire(tick);
    while (this.history.length && tick - this.history[0].hi > 3000) this.history.shift();
  }
  expire(now) {
    this.check(now);
    if (!finite(now) || this.closed || now < this.watermark || now < this.last) this.fail();
    // advance() has retired all definitely expired frames at its safe tick.
    // Any remaining possible overrun means uncertainty or a stalled clock.
    if ((this.pending && now - this.queue[0].lo > 3000) ||
        (this.history.length && now - this.history[0].lo > 3000)) this.fail();
  }
  take([lo, hi]) {
    if (this.closed) return empty();
    try {
      if (!finite(lo) || !finite(hi) || hi < lo || lo < this.watermark) return empty();
      this.advance(lo);
      if (this.gap || (this.history.length && hi - this.history.at(-1).lo > 250)) return empty();
      for (const f of this.history)
        if (lo - f.hi <= 3000 && hi - f.lo > 3000) return empty();
      for (const slot of this.queue) {
        // Only an identical all-white repeat after a proved white sample
        // cannot add a candidate or supply the first restoration.
        if (slot.lo <= hi && !(this.blank && slot.frame && white(slot.frame))) return empty();
      }
      return this.selector.take(lo);
    } finally {
      this.close();
    }
  }
}

function elapsed(bounds, at) {
  requireValid(Array.isArray(bounds) && bounds.length === 2 && bounds.every(finite) &&
    finite(at) && bounds[0] <= bounds[1] && bounds[1] <= at, "latency");
  return [at - bounds[1], at - bounds[0]];
}

// Synthetic, exactly timed replay helpers for the isolated process only.
// Neither helper opens a device, extends a real lease, or dispatches a request.
function select(frames, cutoff) {
  const view = new Frames();
  try {
    for (const f of frames) {
      if (f.at > cutoff) break;
      view.advance(f.at);
      view.sample(f.at, f.at, () => f);
    }
    return view.take([cutoff,cutoff]);
  } finally {
    view.close();
  }
}

function utterance(samples) {
  requireValid(samples instanceof Float32Array, "mono float samples required");
  const l = new Lease(0, 0);
  l.accept(l.prepare, 0);
  for (const step of ["mounted","open"]) l.accept(l.send(step,0), 0);
  const host = new HostAudio(l, "synthetic", 10), proc = new Speech("synthetic", l);
  let nextLive = 1000;
  try {
    proc.grant(host.observe("synthetic", 0, 0, 0, 0));
    for (let i = 0; i < samples.length; i += 128) {
      const m = proc.push(i, samples.subarray(i, i+128)), now = m.end / 16;
      if (now >= nextLive) {
        l.accept(l.send("live", now), now);
        nextLive += 1000;
      }
      proc.grant(host.observe("synthetic", m.end, m.end, now, now));
      host.receive(m, now);
    }
    const pcm = host.read(() => proc.take(), l.now);
    return {pcm, candidate:host.candidate, t0:host.t0};
  } finally {
    proc.stop();
    l.cancel("done");
  }
}

module.exports = {Lease, Speech, HostAudio, Frames, limit, elapsed, utterance, select};
