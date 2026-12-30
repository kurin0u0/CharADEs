// R1, fixed by #75. Only synthetic pixels and timestamps reach the selector.
"use strict";
const assert = require("node:assert/strict");
const {chromium} = require("playwright-core");
const path = require("node:path");

function replay({withModel}) {
  const width = 480, height = 270;
  function context(w, h) {
    const c = document.createElement("canvas");
    c.width = w;
    c.height = h;
    return c.getContext("2d", {willReadFrequently:true});
  }
  const ctx = context(width, height), scaled = context(64, 36);
  const hints = ["任务名称过长", "任务名称已存在"];
  function paint(y, at, events, noise) {
    ctx.fillStyle = "white";
    ctx.fillRect(0, 0, width, height);
    ctx.fillStyle = "black";
    ctx.font = "16px sans-serif";
    ctx.fillText("新增任务", 30, Math.max(16, y-78));
    ctx.strokeRect(30, Math.max(21, y-71), 420, Math.min(45,y-45));
    ctx.fillStyle = "#bb0000";
    for (const [start, stop, line, text] of events) {
      if (at >= start && at < stop) ctx.fillText(text, 30, line);
    }
    if (noise === "caret" && at < 2400 && Math.floor(at/500)%2) ctx.fillRect(40, 88, 2, 24);
    if (noise === "motion" && at >= 500 && at < 2000) ctx.fillRect(25+at/8, 142, 70, 14);
    return {width, height, at, data:ctx.getImageData(0, 0, width, height).data};
  }
  function wire(f) {
    if (!withModel || !f) return null;
    const rgb = new Uint8Array(width*height*3);
    for (let i=0,j=0; i<f.data.length; i+=4) {
      rgb[j++] = f.data[i];
      rgb[j++] = f.data[i+1];
      rgb[j++] = f.data[i+2];
    }
    let raw = "";
    for (let i=0; i<rgb.length; i+=16384) raw += String.fromCharCode(...rgb.subarray(i,i+16384));
    return btoa(raw);
  }
  const same = (a,b) => a.data.every((v,i) => v === b.data[i]);
  let previousStart;
  function run(y, events, when, noise, expected, pair=null) {
    const selector = createRecall();
    let start, last, oracle, previous, globalHit = false, samples = 0, captured = 0;
    for (let at=0; at<=2875; at+=125) {
      last = paint(y, at, events, noise);
      start ??= last;
      if (at > when) continue;
      samples++;
      if (pair !== null && at >= events[0][0] && at < events[0][1] && !same(start,last)) {
        oracle ??= last;
        captured++;
      }
      scaled.drawImage(ctx.canvas, 0, 0, 64, 36);
      const small = scaled.getImageData(0,0,64,36).data;
      if (previous) {
        let delta = 0;
        for (let i=0; i<small.length; i++) delta += Math.abs(previous[i]-small[i]);
        globalHit ||= delta/(64*36*3) >= 12;
      }
      previous = small;
      selector.push(last);
    }
    const {kind,frame} = selector.take(when);
    if (!same(start,last)) throw Error("R1 endpoint mismatch");
    if (pair !== null) {
      if (previousStart && !same(start,previousStart)) throw Error("R1 paired starts differ");
      previousStart = previousStart ? null : start;
    }
    return {pair, expected, kind, samples, captured, globalHit,
      selected:!!(oracle && frame && same(oracle,frame)),
      text:pair === null ? "" : events[0][3], end:wire(last), oracle:wire(oracle), chosen:wire(frame)};
  }
  let pair = 0;
  const rows = [];
  for (const [y,zone] of [[70,"top"],[151,"middle"],[231,"bottom"]]) {
    for (const duration of [375,625]) {
      for (const delay of [250,1000]) {
        for (const hint of hints) {
          rows.push(run(y, [[625,625+duration,y,hint]], 625+duration+delay, "", zone, pair));
        }
        pair++;
      }
    }
  }
  const [a,b] = hints;
  for (const noise of ["blank","caret","motion"]) rows.push(run(151, [], 2500, noise, "none"));
  rows.push(run(151, [[500,625,151,a]], 2500, "", "none"));
  for (const events of [
    [[500,1000,151,a],[1375,1875,151,b]],
    [[500,1000,151,b],[1375,1875,151,a]],
    [[500,1000,151,a],[1000,1500,151,b]],
    [[500,1000,70,a],[500,1000,231,b]],
  ]) rows.push(run(151, events, 2500, "", "multiple"));
  return rows;
}

async function main() {
  const browser = await chromium.launch({channel:"chrome", headless:true});
  const withModel = process.argv[2] === "--pipe" && !process.stdout.isTTY;
  try {
    const page = await browser.newPage({offline:true});
    await page.addScriptTag({path:path.join(__dirname, "recall.js")});
    const rows = await page.evaluate(replay, {withModel});
    assert.equal(rows.length,32);
    if (withModel) return process.stdout.write(JSON.stringify(rows));
    for (const [i,r] of rows.entries()) {
      assert.equal(r.kind, r.expected, "R1 case "+i);
      if (r.pair !== null) assert.ok(r.selected && r.captured >= 3);
    }
    console.log("R1 pixels: 12/12 pairs, 8/8 negatives. Global hits:",rows.filter(r=>r.globalHit).length);
  } finally {
    await browser.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
