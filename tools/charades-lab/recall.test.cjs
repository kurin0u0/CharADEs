"use strict";
const {test} = require("node:test");
const assert = require("node:assert/strict");
const {createRecall} = require("./recall.js");

// Tiny bitmap glyphs for dependency-free CI, unrelated to the browser score set.
function sample(at, draw = () => {}, width = 200, height = 120) {
  const data = new Uint8ClampedArray(width * height * 4).fill(255);
  function box(x, y, w, h) {
    for (let j = y; j < y+h; j++) {
      for (let i = x; i < x+w; i++) data.set([206,34,61,255], 4*(j*width+i));
    }
  }
  function label(x, y, text = "ERROR") {
    for (const char of text) {
      const glyph = {E:[7,4,7,4,7], R:[6,5,6,5,5], O:[7,5,5,5,7]}[char];
      glyph.forEach((row,j) => {
        for (let i = 0; i < 3; i++) if (row & (4 >> i)) box(x+2*i, y+2*j, 2, 2);
      });
      x += 8;
    }
  }
  draw(label, box);
  return Object.freeze({at, data, width, height});
}
const one = label => label(15, 44);
const other = label => label(15, 44, "EEOOR");
const empty = {kind:"none", frame:null};
function ambiguous(result) {
  assert.equal(result.kind, "multiple");
  assert.equal(result.frame, null);
}

function replay(...draws) {
  const recall = createRecall();
  draws.forEach((draw,i) => recall.push(sample(i * 100, draw)));
  return recall;
}

test("two matching samples, restoration and one-use snapshot", () => {
  for (const [y,kind] of [[10,"top"], [46,"middle"], [97,"bottom"]]) {
    const recall = replay(undefined);
    const original = sample(100, label => label(27,y));
    recall.push(original);
    recall.push(sample(300, label => label(27,y)));
    recall.push(sample(400));
    const result = recall.take(500);
    assert.equal(result.kind, kind);
    assert.equal(result.frame, original);
    assert.deepEqual(recall.take(500), empty);
  }
});

test("blank, solid motion, cursor, one sample and still-visible text do not qualify", () => {
  for (const draw of [undefined, (_,box) => box(48,60,50,15), (_,box) => box(90,42,2,24)]) {
    assert.deepEqual(replay(undefined, draw, draw, undefined).take(400), empty);
  }
  assert.deepEqual(replay(undefined, one, undefined).take(400), empty);
  assert.deepEqual(replay(one, one, one, undefined).take(400), empty);
  assert.deepEqual(replay(undefined, one, one).take(400), empty);
  assert.deepEqual(replay(undefined, one, other, undefined).take(400), empty);
});

test("separate events, replacement and multiple regions never return pixels", () => {
  assert.deepEqual(replay(undefined, one, one, undefined, other, undefined).take(600), empty);
  ambiguous(replay(undefined, one, one, other, undefined).take(500));
  const separate = [one,one,undefined,other,other];
  const split = label => { one(label); label(108,44); };
  const stacked = label => { one(label); label(15,90); };
  const stroke = (label, box) => { one(label); box(18,46,2,1); };
  for (const sequence of [separate, [one,one,other,other], [one,one,stroke,stroke],
      [split,split], [stacked,stacked]]) {
    ambiguous(replay(undefined, ...sequence, undefined).take(800));
  }
  ambiguous(replay(one, stacked, stacked, one).take(400));
});

test("expire without callbacks and roll older events out of the three-second window", () => {
  const ready = () => replay(undefined, one, one, undefined);
  assert.equal(ready().take(3100).kind, "middle");
  assert.deepEqual(ready().take(3101), empty);
  const recall = ready();
  recall.expire(3101);
  assert.deepEqual(recall.take(3101), empty);
  const twice = replay(undefined, one, one, undefined, other, other, undefined);
  assert.equal(twice.take(3201).frame.at, 400);
});

test("losing the first image must not hide another recent event", () => {
  const cursor = (_,box) => box(15,20,2,18);
  for (const interruption of [cursor,one]) {
    const r = replay(undefined, one, one, undefined, interruption, undefined, other, other, undefined);
    ambiguous(r.take(900));
  }
  const gap = replay(undefined, one, one, undefined);
  for (const [i,draw] of [undefined,other,other,undefined].entries()) gap.push(sample(800+i*100,draw));
  ambiguous(gap.take(1200));
});

test("ambiguity lasts three seconds after the last supporting sample", () => {
  const pair = () => replay(undefined, ...Array(19).fill(one), undefined, other, other, undefined);
  ambiguous(pair().take(3101));
  ambiguous(pair().take(4900));
  assert.equal(pair().take(4901).kind, "middle");
});

test("a brief overlap cannot be overwritten by the remaining label", () => {
  const upper = label => label(15,10);
  const lower = label => label(15,90);
  const both = label => { upper(label); lower(label); };
  ambiguous(replay(undefined,upper,both,lower,lower,undefined).take(600));
});

test("duplicate timestamp and missing samples cannot fake stability", () => {
  for (const second of [100, 700]) {
    const recall = replay(undefined, one);
    recall.push(sample(second, one));
    recall.push(sample(second + 100));
    assert.deepEqual(recall.take(second + 100), empty);
  }
});

test("a small field edit outside the restored warning band can remain", () => {
  function mark(x,y,w,h) {
    return (label,box) => {
      box(x,y,w,h);
    };
  }
  function afterEdit(draw) {
    const r = replay(undefined,one,one);
    const end = sample(300,draw);
    for (let i=0; i<end.data.length; i+=4) {
      if (end.data[i] !== 255) end.data.fill(0,i,i+3);
    }
    r.push(end);
    return r.take(400);
  }
  assert.equal(afterEdit(mark(15,15,12,10)).kind,"middle");
  assert.equal(afterEdit(mark(15,45,12,6)).kind,"none");
  assert.equal(afterEdit(mark(15,15,48,10)).kind,"middle");
  assert.equal(afterEdit(mark(15,15,49,10)).kind,"none");
  assert.equal(replay(undefined,one,one,mark(15,15,4,10)).take(400).kind,"none");
});

test("clear, gap, unknown activity, time reversal, invalid pixels, resize or scene switch drop evidence", () => {
  const ready = () => replay(undefined, one, one, undefined);
  assert.deepEqual(ready().take(290), empty);
  for (const frame of [sample(215), sample(900), sample(400, undefined, 190),
      sample(400, (_,box) => box(15,20,5,5)),
      sample(400, (_,box) => box(0,0,190,110)), {...sample(400), data:new Uint8ClampedArray(1)}]) {
    const recall = ready();
    recall.push(frame);
    assert.deepEqual(recall.take(950), empty);
  }
  const recall = ready();
  recall.clear();
  assert.deepEqual(recall.take(400), empty);
});
