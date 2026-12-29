"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {test} = require("node:test");
const vm = require("node:vm");

function setup() {
  let at = 0, line = null;
  const spoken = [], document = {hidden:false};
  const root = vm.createContext({document, performance:{now:()=>at}});
  vm.runInContext(fs.readFileSync(path.join(__dirname,"spoken_progress.js"),"utf8"), root);
  const voice = root.makeSpokenProgress({
    get active() { return !!line; },
    speak(text, callbacks) {
      assert.equal(line,null);
      spoken.push(text);
      line = callbacks;
      return true;
    },
    stop() { line = null; },
  });
  const state = {voice_scope:"a", revision:3, error:"private-path", events:[{message:"private-log"}]};
  function sync(milestone, hold=false) { return voice.sync({...state,milestone},hold); }
  const end = () => { const old = line; line = null; old.onFinish(true); };
  return {voice, sync, spoken, state, end, document, advance() { at += 6000; }};
}

test("opt in, fixed vocabulary, dedupe, no history or replay", () => {
  const {voice, sync, spoken, state, end} = setup();
  sync("drafting");
  voice.enable(true);
  sync("drafting");
  sync("constructor");
  sync(state.error);
  assert.deepEqual(spoken,[]);
  sync("preparing"); sync("coding"); sync("coding"); end(); sync("coding");
  assert.deepEqual(spoken,["正在核对工作区。","正在生成代码。"]);
  voice.enable(false); sync("spec"); voice.enable(true); sync("spec");
  assert.equal(spoken.length,2);
});

test("user and answers take priority, only the latest fresh milestone survives", () => {
  const {voice,sync,spoken,end,advance} = setup();
  voice.enable(true); sync("idle"); sync("drafting",true);
  voice.answer("回答"); sync("spec"); sync("coding"); sync("candidate");
  assert.deepEqual(spoken,["回答"]);
  end();
  assert.deepEqual(spoken,["回答","候选已生成，请核对后再运行。"]);
  voice.interrupt(); sync("candidate");
  sync("preview",true); advance(); sync("preview");
  sync("failed",true); voice.interrupt(); sync("failed");
  assert.equal(spoken.length,2);
});

test("disable does not interrupt an answer or speak its pending cue", () => {
  const {voice,sync,spoken,end} = setup();
  sync("idle"); voice.enable(true); voice.answer("回答"); sync("ready");
  voice.enable(false); end(); voice.enable(true); sync("ready");
  assert.deepEqual(spoken,["回答"]);
});
