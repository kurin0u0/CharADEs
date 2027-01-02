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
    calls, final, pieces = [], [], []
    release = threading.Event()
    def primary(pcm):
        final.append(pcm)
        return first.pop(0) if isinstance(first, list) else first
    def secondary(pcm):
        pieces.append(pcm)
        value = second.pop(0) if isinstance(second, list) else second
        if value is None:
            emit("in-flight")
            if not release.wait(5):
                raise TimeoutError
            return "链接"
        return value
    def model(turn, **kwargs):
        calls.append(["Chat", kwargs["text"]])
        yield "收到" + kwargs["text"]
    def clarify(notes, previous, scope, turn):
        text, = notes
        calls.append(["Notes", text])
        return None, "收到" + text, None
    model.clarify = clarify
    with ProjectServer(lab, primary, model, captions=lambda:lambda pcm:"模拟字幕",
                       relisten=secondary) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        try:
            emit(server.origin + "/")
            if not sys.stdin.readline():
                return
            room = server.room
            release.set()
            if not room.relisten.slot.acquire(timeout=2):
                raise RuntimeError("Undrained relisten")
            room.relisten.slot.release()
            emit(dict(calls=calls, lengths=list(map(len, pieces)), closed=room.sid is None,
                      sizes=list(map(len,final)), covered=b"".join(final)==b"".join(pieces),
                      history=room.history, pending=bool(room.pending),
                      approval=bool(room.approval), selected=lab.selected, revision=lab.revision,
                      clean=lab.phase=="IDLE" and lab.spec is None and lab.task is None))
            sys.stdin.readline()
        finally:
            release.set()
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

// Additional A19 fixtures have their own denominator. Never add them to D/U/S/O.
async function tailCases(page, child, receive, reset) {
  const first = "给页首加个帮助链结", prefix = "给页首加个帮助", second = prefix + "链接";
  const push = frames => page.evaluate(n => {
    window.input.onmessage({data:new Float32Array(320*n).fill(.18)});
    window.input.onmessage({data:new Float32Array(320*125)});
  }, frames);
  const ready = () => page.locator('#rtPanel[data-status="ready"]').waitFor();
  const see = (id,hasText) => page.locator("#"+id).filter({hasText}).waitFor();
  for (const path of ["Chat","Notes"]) {
    for (const scenario of ["complete","missing-tail","withdrawn","failed-answer"]) {
      const answer = scenario === "failed-answer", closed = scenario === "withdrawn";
      const words = answer ? ["标题最多十五个字符","十六"] : [first];
      const parts = answer ? ["标题最多五十个字符",""] :
        [prefix, closed ? null : scenario === "complete" ? "链接" : ""];
      child.stdin.write(JSON.stringify([path,words,parts])+"\n");
      const url = await receive();
      assert.match(url,/^http:\/\/127\.0\.0\.1:\d+\/$/);
      const requests = reset(url);
      await page.goto(url);
      await page.locator("#rtAuto").check();
      await page.locator("#rtPreferASR").check();
      await page.locator("#rtMic:enabled").click();
      await page.locator("#rtLevel").waitFor();
      await page.locator("#rtRead").uncheck();
      await push(answer ? 17 : 650);
      const expected = scenario === "complete" ? second : first;
      if (closed) {
        assert.equal(await receive(),"in-flight");
        const closing = page.waitForResponse(r => r.url() === url+"realtime/close");
        await page.locator("#rtEnd").click();
        assert.equal((await closing).status(),200);
        await page.locator("#rtMic:enabled").waitFor();
      } else if (answer) {
        await see("rtReply","请只补充数字");
        await ready();
        await push(17);
        await see("rtReply","没能完整复听这次补答");
        await ready();
      } else {
        await see("rtReply","收到"+expected);
        await ready();
        await see("rtASRStatus",scenario === "complete" ? "已拼接 2 段" : "本句仅有原始转写");
        assert.equal(await page.locator("#rtHeard").textContent(),first);
      }
      child.stdin.write("report\n");
      const server = await receive();
      assert.equal(server.closed,closed);
      assert.equal(server.lengths.length,2);
      assert(server.covered, "relisten segments must cover the actual final bytes");
      if (answer) assert.deepEqual(server.lengths,server.sizes);
      else {
        assert.equal(server.sizes.length,1);
        assert(server.sizes[0] > 12*32000 && server.lengths.every(n => n > 0 && n <= 12*32000));
      }
      assert.deepEqual(requests.turns,answer ? [path,path] : [path]);
      assert.deepEqual(requests.errors,[]);
      assert(!server.approval && !server.pending && server.clean);
      const delivered = !closed && !answer;
      assert.equal(server.revision,path === "Chat" ? 1 : delivered ? 4 : 2);
      assert.deepEqual(server.selected,path === "Chat" ? [] : ["form.tsx"]);
      assert.deepEqual(server.calls,delivered ? [[path,expected]] : []);
      assert.deepEqual(server.history,delivered && path === "Chat" ? [[expected,"收到"+expected]] : []);
      assert.deepEqual(requests.actions,delivered && path === "Notes" ?
        [{action:"clarify",notes:[expected],revision:2}] : []);
      if (!closed) await page.locator("#rtEnd").click();
      await page.locator("#rtMic:enabled").waitFor();
      await page.goto("about:blank");
      child.stdin.write("close\n");
      console.log(JSON.stringify({path,scenario,pass:true}));
    }
  }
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
      if (process.argv.includes("--tail") && path === "realtime/cancel") return route.continue();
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
  if (process.argv.includes("--tail")) {
    return tailCases(page,child,receive,origin => {
      url = origin;
      requests = {turns:[],actions:[],errors:[]};
      return requests;
    });
  }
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
