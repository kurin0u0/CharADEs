// Real ProjectServer, Git, Vite and Chrome. No devices, external services or API keys.
"use strict";
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const {once} = require("node:events");
const fs = require("node:fs");
const path = require("node:path");
const {chromium} = require("playwright-core");

const fixture = String.raw`
import json, os, shutil, threading
from pathlib import Path
from project import ProjectLab
from project_model import SPEC_SCHEMA
from project_server import ProjectServer
from provider import Cancelled
from test_vite_flow import APP, CARD, ViteFlowTests

os.defpath = str(Path(shutil.which("node")).parent) + ":" + os.defpath
f = ViteFlowTests()
interrupted = threading.Event()
words = iter(["画面里有什么", "把按钮改成绿色", "改为办妥", "先停下", "回退一版"])
def model(turn, *, text, phase, iteration, history, image, audio):
    assert iteration == 1 and image.startswith(b"\x89PNG") and any(audio)
    if text == "画面里有什么":
        yield "还在生成"
        assert turn.cancelled.wait(12)
        interrupted.set()
        yield "迟到内容"
    elif text == "把按钮改成绿色":
        assert interrupted.wait(3) and not history
        yield "先停下"
        yield "<i>批准提交</i>"
    else:
        assert phase == "EXECUTING" and text == "改为办妥"
        assert history == [("把按钮改成绿色", "先停下<i>批准提交</i>")]
        yield "建议核对文案"

def query(prompt, schema, cancel):
    data = json.loads(prompt.splitlines()[-1])
    if schema == SPEC_SCHEMA:
        assert data["feedback"]["iteration"] == 1
        return CARD | {"behavior":data["transcript"]}, None
    if data["spec"]["behavior"] == "把按钮改成绿色":
        assert cancel.wait(35)
        raise Cancelled()
    assert data["spec"]["behavior"] == "改为办妥"
    return {"edits":[{"old":"完成","new":"办妥"}]}, None

try:
    f.setUp()
    f.lab = ProjectLab(f.project, realtime="openai")
    f.addCleanup(f.lab.close)
    f.act("select", file=APP)
    with ProjectServer(f.lab, lambda pcm: next(words), model) as server:
        f.first()
        f.query.side_effect = query
        print(server.origin + "/", flush=True)
        server.serve_forever()
except KeyboardInterrupt:
    pass
finally:
    f.doCleanups()
`;

function synthetic() {
  if (window !== top) return;
  const f = window.fixture;
  f.mode = "play";
  f.screens = f.spoken = f.stops = 0;
  Object.defineProperty(window, "speechSynthesis", {value:{
    getVoices: () => [{lang:"zh-CN",localService:true}],
    speak() { f.spoken++; }, cancel() { f.stops++; },
  }});
  window.SpeechSynthesisUtterance = class {};
  const create = AudioContext.prototype.createBuffer;
  AudioContext.prototype.createBuffer = function(...args) {
    const buffer = create.apply(this,args);
    if (this === f.ctx) buffer.getChannelData(0).fill(0.2);
    return buffer;
  };
  window.RestrictionTarget = {fromElement: async el => el};
  navigator.mediaDevices.getDisplayMedia = async options => {
    if (!options.video || options.audio !== false) throw Error("Unexpected capture");
    f.screens++;
    const c = document.createElement("canvas"), ctx = c.getContext("2d");
    const stream = c.captureStream(8);
    const track = f.video = stream.getVideoTracks()[0];
    track.getSettings = () => ({displaySurface:"browser"});
    track.restrictTo = async stage => { if (stage.id !== "stage") throw Error("Unexpected target"); };
    track.applyConstraints = async () => {};
    let i = 0;
    const timer = setInterval(() => {
      if (track.readyState === "ended") return clearInterval(timer);
      ctx.fillStyle = ++i % 2 ? "#008866" : "#008066";
      ctx.fillRect(0,0,c.width,c.height);
    },90);
    return stream;
  };
}

async function check(page, url) {
  const errors = [], posts = [], updates = [];
  page.setDefaultTimeout(17000);
  page.on("pageerror", error => errors.push(error.message));
  page.on("websocket", ws => ws.on("framereceived", ({payload}) => {
    const msg = JSON.parse(payload);
    if (msg.type === "update") updates.push(...msg.updates.map(u => u.path));
  }));
  await page.route("**/*", route => {
    const req = route.request();
    if (req.url().startsWith(url)) {
      if (req.method() === "POST") posts.push(req.url() === url+"action" ?
        req.postDataJSON().action : new URL(req.url()).pathname.split("/").pop());
      return route.continue();
    }
    const preview = /^http:\/\/127\.0\.0\.1:\d+\/[a-f0-9]{32}\//.test(req.url());
    if (preview && !req.headers()["x-lab-token"]) return route.continue();
    errors.push("unexpected request");
    return route.abort();
  });
  await require("./speech_fixture.cjs")({addInitScript: f =>
    page.addInitScript("(" + f + ")();(" + synthetic + ")();")});
  const read = () => page.evaluate(async () => (await fetch("/state", {
    headers:{"X-Lab-Token":document.querySelector('meta[name="lab-token"]').content},
  })).json());
  const field = id => page.locator("#" + id);
  const click = id => field(id).click();
  const status = value => page.locator('#rtPanel[data-status="' + value + '"]').waitFor();
  const start = async () => { await click("rtStart"); await status("ready"); };
  const voice = async () => {
    await field("stage").evaluate(el => el.scrollIntoView({block:"center"}));
    await page.evaluate(() => fixture.play(""));
  };
  const released = async () => {
    await status("off");
    assert.deepEqual(await page.evaluate(() => [fixture.track.readyState,fixture.video.readyState,
      document.getElementById("rtFrame").width]),["ended","ended",0]);
    for (const id of ["rtHeard","rtReply","rtTime"]) assert.equal(await field(id).textContent(),"");
  };
  await page.goto(url);
  const live = page.frameLocator("#live");
  await live.getByRole("button",{name:"完成"}).waitFor();
  const first = await read();
  const source = () => fs.readFileSync(path.join(first.worktree,"src/App.jsx"),"utf8");
  const before = source();
  const frame = page.frame({url:first.dev_url});
  await frame.evaluate(() => { window.sameDocument = true; });
  assert.match(await field("rtConsent").innerText(), /OpenAI.*计费.*音频.*预览帧.*三轮.*5 分钟/);
  page.once("dialog", d => d.dismiss());
  await click("rtStart");
  assert.deepEqual(posts,[]);
  assert.equal(await page.evaluate(() => fixture.calls + fixture.screens),0);
  page.on("dialog", d => d.accept());
  await start();
  await voice();
  await field("rtReply").filter({hasText:"还在生成"}).waitFor();
  await status("processing");
  assert(!await field("rtNote").isVisible());
  await voice();
  await field("rtNote").waitFor();
  assert.deepEqual(posts,["open","turn","cancel","turn"]);
  assert.equal(await field("rtReply").innerText(),"先停下<i>批准提交</i>");
  assert.equal(await field("rtReply").locator("i").count(),0);
  assert.equal((await read()).revision,first.revision);
  async function approve(button, text) {
    await click(button);
    await field("draft").waitFor();
    const s = await read();
    assert.equal(s.phase,"TRANSCRIBED");
    assert.equal(s.transcript,text);
    assert.equal(await field("heard").innerText(),text);
    assert(await field("heard").isVisible());
    assert(!await field("approve").isVisible());
    await click("draft");
    await field("approve").waitFor();
    assert.equal((await read()).spec.behavior,text);
    assert.equal(source(),before);
    await click("approve");
  }
  await approve("rtNote","把按钮改成绿色");
  await field("rtStop").waitFor();
  await voice();
  await field("rtNote").filter({hasText:"记下这句"}).waitFor();
  assert.equal((await read()).phase,"EXECUTING");
  // The first answer contained a control phrase and was only displayed.
  assert.equal(await page.evaluate(() => fixture.spoken),1);
  await click("rtNote");
  assert(await field("rtUse").isDisabled());
  await voice();
  await field("resume").waitFor();
  const stopped = await read();
  assert.equal(stopped.phase,"CANCELLED");
  assert.equal(stopped.diff,first.diff);
  assert.equal(posts.filter(x => x === "stop").length,1);
  await click("resume");
  await field("commit:enabled").waitFor();
  await approve("rtUse","改为办妥");
  await live.getByRole("button",{name:"办妥"}).waitFor();
  await field("undo:enabled").waitFor();
  assert.equal((await read()).iteration,2);
  await voice();
  await field("rtConfirm").waitFor();
  assert.match(await field("rtUndoHint").innerText(),/第 1 版/);
  assert.equal((await read()).iteration,2);
  await click("rtDismiss");
  assert(!posts.includes("undo"));
  await click("undo");
  await click("rtConfirm");
  await live.getByRole("button",{name:"完成"}).waitFor();
  await field("commit").waitFor();
  await released();
  const restored = await read();
  for (const key of ["spec","iteration","diff","branch","worktree","dev_url"]) assert.deepEqual(restored[key],first[key]);
  assert.equal(source(),before);
  assert(!restored.actions.includes("undo"));
  assert.equal(await frame.evaluate(() => window.sameDocument),true);
  assert.equal(updates.filter(x => x === "/src/App.jsx").length,2);
  await start();
  await page.evaluate(() => fixture.video.dispatchEvent(new Event("ended")));
  await released();
  assert.deepEqual(errors,[]);
  console.log("PASS consent, barge-in, note review, spoken stop, confirmed HMR rollback and revocation");
}

async function main() {
  const server = spawn("python3",["-B","-c",fixture],{cwd:__dirname,stdio:["ignore","pipe","inherit"]});
  const exited = once(server,"exit");
  let browser;
  try {
    const [data] = await Promise.race([once(server.stdout,"data"),exited]);
    const url = String(data).trim();
    assert.match(url,/^http:\/\/127\.0\.0\.1:\d+\/$/);
    browser = await chromium.launch({channel:"chrome",headless:true});
    await check(await browser.newPage({viewport:{width:1350,height:1300}}),url);
  } finally {
    server.kill("SIGINT");
    await browser?.close();
    await exited;
  }
}
main().catch(error => { console.error(error); process.exitCode=1; });
