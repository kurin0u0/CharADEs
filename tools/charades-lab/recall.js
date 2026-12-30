"use strict";

// Immutable RGBA samples from the restricted preview only. The host calls expire
// even when video callbacks stall, and clear on any interruption or scope change.
function createRecall() {
  const windowMs = 3000, maxGap = 250;
  let clock, lastAt, base, pending, active, saved, recentAt;

  function clear() {
    clock = lastAt = recentAt = -Infinity;
    base = pending = active = saved = null;
  }
  clear();

  function expire(at) {
    if (!Number.isFinite(at) || at < clock) return clear();
    clock = at;
    if (at - recentAt > windowMs) recentAt = -Infinity;
    if (base && at - base.at > windowMs) base = pending = active = null;
    if (saved && at - saved.at > windowMs) saved = null;
  }

  function red(p, i) {
    return p[i] >= 120 && p[i] - Math.max(p[i+1], p[i+2]) >= 70;
  }

  // Group nearby strokes into lines, then split distant labels on the same line.
  function bands(counts, gap) {
    const result = [];
    let last;
    for (let i = 0; i < counts.length; i++) {
      if (!counts[i]) continue;
      if (!last || i - last.end > gap + 1) {
        last = {start:i};
        result.push(last);
      }
      last.end = i;
    }
    return result;
  }

  function inspect({data, width, height}) {
    const old = base.data;
    const rows = new Uint16Array(height);
    const changedRows = new Uint8Array(height);
    let changed = 0;
    for (let i = 0; i < data.length; i += 4) {
      if (Math.abs(old[i] - data[i]) > 36 || Math.abs(old[i+1] - data[i+1]) > 36 ||
          Math.abs(old[i+2] - data[i+2]) > 36) {
        changed++;
        changedRows[Math.floor(i / (4 * width))] = 1;
      }
      if (red(data,i)) rows[Math.floor(i / (4 * width))]++;
    }
    if (changed > width * height / 8) return "reset";
    if (changed <= 3) return "restored";
    // A few pixels of the input field may change with the warning. Require
    // the entire warning band to return to baseline, with no residual red.
    if (active && active.kind !== "multiple" && changed <= width * height / 50 && !rows.some(Boolean)) {
      const prior = active.frame.data;
      let top = height, bottom = -1;
      for (let i=0; i<prior.length; i+=4) {
        if (!red(prior,i)) continue;
        bottom = Math.floor(i / (4 * width));
        top = Math.min(top,bottom);
      }
      if (bottom >= top && !changedRows.subarray(top,bottom+1).some(Boolean)) return "restored";
    }

    let lines = 0, region = null;
    for (const {start:y, end:b} of bands(rows, 1)) {
      const h = b - y + 1;
      if (h < 6) continue;
      const cols = new Uint16Array(width);
      for (let r = y; r <= b; r++) {
        for (let x = 0; x < width; x++) if (red(data, 4*(r*width + x))) cols[x]++;
      }
      for (const {start:x, end:right} of bands(cols, h)) {
        const w = right - x + 1;
        if (w < 1.5 * h) continue;
        let ink = 0, added = 0, splitRows = 0;
        for (let r = y; r <= b; r++) {
          let runs = 0;
          for (let c = x; c <= right; c++) {
            const i = 4*(r*width + c);
            if (!red(data,i)) continue;
            ink++;
            if (!red(old,i)) added++;
            if (c === x || !red(data,i-4)) runs++;
          }
          if (runs >= 4) splitRows++;
        }
        // A cursor, solid rectangle or outline is not a line of text.
        if (splitRows < 2 || ink < 32 || ink > w*h*0.72) continue;
        lines++;
        if (added >= ink*0.8) region = ["top","middle","bottom"][Math.floor(1.5*(y+b)/height)];
      }
    }
    // Even unchanged text could distract a model reading the entire frame.
    return region && lines > 1 ? "multiple" : region;
  }

  function sameInk(a, b) {
    // Even one short stroke can change a digit in a long message.
    for (let i = 0; i < a.length; i += 4) {
      if (red(a,i) !== red(b,i)) return false;
    }
    return true;
  }

  function push(frame) {
    const {at, width, height, data} = frame;
    if (!Number.isFinite(at) || at < clock || !Number.isInteger(width) ||
        !Number.isInteger(height) || width < 1 || height < 1 || Math.max(width,height) > 480 ||
        !(data instanceof Uint8ClampedArray) || data.length !== width * height * 4) return clear();
    if (base && (width !== base.width || height !== base.height)) clear();
    // A gap invalidates every image, but cannot make a second event unique.
    if (at - lastAt > maxGap) base = pending = active = saved = null;
    if (at === lastAt) return;
    expire(at);
    lastAt = at;
    if (!base) {
      base = frame;
      return;
    }
    const kind = inspect(frame);
    if (kind === "reset") {
      clear();
      clock = lastAt = at;
      base = frame;
    } else if (kind === "restored") {
      if (active) {
        saved = active;
      } else if (pending) saved = null; // A later, unreadable flash supersedes the old one.
      base = frame;
      pending = active = null;
    } else if (!kind) {
      // Unknown activity after a completed event can change the referent.
      saved = null;
      pending = null;
      if (!active) base = frame;
      else active.kind = "multiple";
    } else {
      const matches = pending && pending.kind === kind && sameInk(pending.frame.data,data);
      // Preserve overlapping labels and replacements even before the first
      // stable pair. A single mixed sample must not certify either text.
      const mixed = kind === "multiple" || (pending && (pending.mixed || !matches));
      if (matches && !active) active = {...pending, priorAt:recentAt};
      if (active) {
        if (mixed) active.kind = "multiple";
        recentAt = at;
      }
      pending = {kind, frame, at, mixed};
    }
  }

  // At most four retained samples: baseline, last candidate, stable event and
  // most recent completed event. Only a timestamp survives for an earlier event.
  function take(at) {
    expire(at);
    let kind = "none", frame = null;
    if (saved) {
      if (active || saved.kind === "multiple" || at - saved.priorAt <= windowMs) kind = "multiple";
      else if (!pending) ({kind, frame} = saved);
    }
    clear();
    return {kind, frame};
  }
  return {push, take, clear, expire};
}

if (typeof module !== "undefined") module.exports = {createRecall};
