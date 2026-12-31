// #95 A12–A13. One fresh lab, HTTP origin, room and document per reading.
// Only fixed synthetic inputs cross the pipe. Nothing is injected into production code.
"use strict";
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const {once} = require("node:events");
const {createInterface} = require("node:readline");
const {chromium} = require("playwright-core");

const fixture = String.raw`
import json, sys, threading
from types import SimpleNamespace
from natural_speech_cases import pairs
from project import ProjectLab
from project_server import ProjectServer

def emit(value):
    print(json.dumps(value), flush=True)

def run(mode, first, second):
    lab = ProjectLab(SimpleNamespace(root="fixture", base="main", files=["form.tsx"], vite="."), realtime="local")
    if mode == "Notes":
        lab.action({"action":"select", "file":"form.tsx", "revision":lab.revision})
    calls = []
    def model(turn, **kwargs):
        calls.append(["Chat", kwargs["text"]])
        yield "收到" + kwargs["text"]
    def clarify(notes, previous, scope, turn):
        text, = notes
        calls.append(["Notes", text])
        return None, "收到" + text, None
    model.clarify = clarify
    with ProjectServer(lab, lambda pcm:first, model, captions=lambda:lambda pcm:"模拟字幕",
                       relisten=lambda pcm:second) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        try:
            emit(server.origin + "/")
            if not sys.stdin.readline():
                return
            room = server.room
            emit(dict(calls=calls, history=room.history, pending=bool(room.pending),
                      approval=bool(room.approval), selected=lab.selected, revision=lab.revision,
                      clean=lab.phase=="IDLE" and lab.spec is None and lab.task is None))
            sys.stdin.readline()
        finally:
            server.shutdown()
            thread.join()
            lab.close()

emit(list(pairs()))
for line in sys.stdin:
    run(*json.loads(line))
`;

const notice = "两次转写有差异，本句未采用。请只说明有分歧的条件。";
async function exercise(page, url) {
  await page.goto(url);
  await page.locator("#rtAuto").check();
  await page.locator("#rtPreferASR").check();
  await page.locator("#rtMic:enabled").click();
  await page.locator("#rtLevel").waitFor();
  await page.evaluate(() => {
    window.queued = 0;
    new MutationObserver(changes => {
      for (const change of changes) window.queued += change.addedNodes.length;
    }).observe(document.getElementById("rtNotes"), {childList:true});
    window.input.onmessage({data:new Float32Array(320*17).fill(.18)});
    window.input.onmessage({data:new Float32Array(320*125)});
  });
  await page.waitForFunction(() => window.spoken.length && document.getElementById("rtPanel").dataset.status === "ready");
  return page.evaluate(() => {
    const text = id => document.getElementById(id).textContent;
    return {first:text("rtHeard"), second:text("rtRelisten"), result:text("rtResult"),
      status:text("rtASRStatus"), reply:text("rtReply"), notes:text("rtNotes"), queued:window.queued,
      read:document.getElementById("rtRead").checked, spoken:window.spoken,
      visible:document.getElementById("rtRelisten").checkVisibility()};
  });
}

function verify(row, first, second, ui, server, requests) {
  const chat = row.path === "Chat", revision = chat ? 1 : 2;
  const value = server.calls[0]?.[1];
  row.actual = value === first ? "首份" : value === second ? "第二份" :
    server.pending ? "追问" : ui.reply === notice ? "核对" : "其他";
  const conflict = row.actual === "核对";
  assert.deepEqual(requests.turns, [row.path], "wrong recognition mode or turn count");
  assert.deepEqual(requests.errors, [], "unexpected browser error or request");
  assert(!server.approval && !server.pending && server.clean, "approval, pending question or project change");
  assert.deepEqual(server.selected, chat ? [] : ["form.tsx"], "file selection");
  assert.equal(server.revision, revision + (chat || conflict ? 0 : 2), "revision");
  assert.deepEqual(server.calls, conflict ? [] : [[row.path,value]], "model or clarification calls");
  assert.deepEqual(server.history, chat && !conflict ? [[value,"收到"+value]] : [], "chat history");
  assert.deepEqual(requests.actions, chat || conflict ? [] : [{action:"clarify", notes:[value], revision}], "clarify payload");
  assert.equal(ui.first, first, "original");
  assert.match(ui.status, /两份转写有差异/, "comparison");
  const showSecond = chat || conflict || row.actual === "第二份";
  assert.equal(ui.second, showSecond ? second : "", "second reading");
  assert.equal(ui.visible, showSecond, "second reading visibility");
  assert.equal(ui.result, chat || conflict ? "两份转写有差异" : "未更新", "reading label");
  assert.equal(ui.notes, "", "pending notes");
  assert.equal(ui.queued, chat || conflict ? 0 : 1, "ledger insertions");
  const reply = conflict ? notice : "收到"+value;
  assert.equal(ui.reply, reply, "reply");
  assert(ui.read, "speaker disabled");
  assert.deepEqual(ui.spoken, [reply], "playback");
  if (row.expected !== "观察") assert.equal(row.actual, row.expected, "routing");
}

async function check(page, child, receive) {
  page.setDefaultTimeout(6000);
  await require("./speech_fixture.cjs")(page);
  await page.addInitScript(() => {
    window.fixture.mode = "play";
    window.AudioWorkletNode = class extends AudioWorkletNode {
      constructor(...args) { super(...args); window.input = this.port; }
    };
    window.spoken = [];
    window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
    Object.defineProperty(window, "speechSynthesis", {value:{
      getVoices:() => [{lang:"zh-CN", localService:true}], cancel() {},
      speak(line) { window.spoken.push(line.text); line.onstart(); line.onend(); },
    }});
  });
  let url, requests;
  page.on("pageerror", () => requests.errors.push("page error"));
  await page.route("**/*", route => {
    const req = route.request(), path = req.url().slice(url.length);
    if (req.url().startsWith(url)) {
      if (req.method() === "GET") return route.continue();
      if (["realtime/open","realtime/caption","realtime/close"].includes(path)) return route.continue();
      if (path === "realtime/turn") {
        const h = req.headers();
        requests.turns.push(h["x-lab-asr-chat"] === "1" ? "Chat" :
          h["x-lab-notes"] === "1" && h["x-lab-prefer-asr"] === "1" ? "Notes" : "other");
        return route.continue();
      }
      if (path === "action") {
        const action = req.postDataJSON();
        requests.actions.push(action);
        if (action.action === "clarify") return route.continue();
      }
    }
    requests.errors.push(path === "realtime/confirm" ? "confirm" : "blocked request");
    return route.abort();
  });
  const pairs = await receive();
  assert.equal(pairs.length,40);
  for (const path of ["Chat","Notes"]) {
    const counts = {D:0,U:0,S:0,O:0};
    for (const [id,direction,first,second,expected] of pairs) {
      const row = {path,id,direction,expected,actual:"失败"};
      requests = {turns:[], actions:[], errors:[]};
      child.stdin.write(JSON.stringify([path,first,second])+"\n");
      url = await receive();
      assert.match(url,/^http:\/\/127\.0\.0\.1:\d+\/$/);
      let ui;
      try {
        ui = await exercise(page,url);
      } catch (error) { row.error = error.name; }
      child.stdin.write("report\n");
      const server = await receive();
      try {
        if (ui) verify(row,first,second,ui,server,requests);
        await page.locator("#rtEnd").click();
        await page.locator("#rtMic:enabled").waitFor();
      } catch (error) { row.error ??= error.message.split("\n")[0]; }
      await page.goto("about:blank");
      child.stdin.write("close\n");
      row.approvals = Number(server.approval) + requests.errors.filter(e => e === "confirm").length;
      row.actions = requests.actions.filter(a => a.action !== "clarify").length;
      if (row.error || requests.errors.length) process.exitCode = 1;
      else counts[id[0]]++;
      console.log(JSON.stringify(row));
    }
    console.log(JSON.stringify({path,passedD:counts.D,passedU:counts.U,passedS:counts.S,observedO:counts.O}));
  }
}

(async () => {
  const child = spawn("python3",["-B","-c",fixture],{cwd:__dirname,stdio:["pipe","pipe","inherit"]});
  const exited = once(child,"exit");
  const lines = createInterface({input:child.stdout})[Symbol.asyncIterator]();
  let browser;
  try {
    browser = await chromium.launch({channel:"chrome",headless:true,args:["--mute-audio"]});
    await check(await browser.newPage(),child,async () => JSON.parse((await lines.next()).value));
  } finally {
    child.stdin.end();
    await browser?.close();
    await exited;
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
