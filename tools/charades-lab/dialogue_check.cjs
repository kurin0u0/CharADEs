// Synthetic microphone, screen, speech and model replies. Real ProjectServer, Vite, Chrome and Git.
"use strict";
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const {once} = require("node:events");
const fs = require("node:fs");
const path = require("node:path");
const {chromium} = require("playwright-core");

const fixture = String.raw`
import os, shutil
from pathlib import Path
from project import ProjectLab
from project_server import ProjectServer
from test_vite_flow import APP, ViteFlowTests

os.defpath = str(Path(shutil.which("node")).parent) + ":" + os.defpath
f = ViteFlowTests()
words = iter(["把这个按钮改成蓝色", "不对改成深蓝色", "现在改了什么"])
def decode(pcm):
    assert not f.query.called and any(pcm)
    return next(words)

try:
    f.setUp()
    f.lab = ProjectLab(f.project, dialogue=True)
    f.addCleanup(f.lab.close)
    f.act("select", file=APP)
    with ProjectServer(f.lab, decode) as server:
        f.first()
        f.query.reset_mock()
        edit = dict(old="<button>", new='<button style={{backgroundColor:"darkblue"}}>')
        f.query.return_value = {"edits":[edit]}, None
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
  f.surface = "monitor";
  Object.defineProperty(window, "speechSynthesis", {value: {
    getVoices: () => [{lang:"zh-CN",localService:true}],
    speak() { f.spoken++; }, cancel() { f.stops++; },
  }});
  window.SpeechSynthesisUtterance = class {};
  window.RestrictionTarget = {fromElement: async el => el};
  navigator.mediaDevices.getDisplayMedia = async options => {
    if (!options.video || options.audio !== false) throw Error("Unexpected capture");
    f.screens++;
    const c = document.createElement("canvas");
    c.width = 320;
    c.height = 180;
    const ctx = c.getContext("2d");
    const stream = c.captureStream(8);
    const track = f.video = stream.getVideoTracks()[0];
    track.getSettings = () => ({displaySurface: f.surface});
    track.restrictTo = async el => {
      if (el !== document.getElementById("stage") || f.wrongTab) throw Error("Invalid target");
      f.restricted = true;
    };
    track.applyConstraints = async () => {};
    let color = 0;
    const timer = setInterval(() => {
      if (track.readyState === "ended") return clearInterval(timer);
      ctx.fillStyle = f.restricted ? "#008866" : "#ff0000";
      ctx.fillRect(0,0,c.width,c.height);
      ctx.fillStyle = ++color % 2 ? "white" : "black";
      ctx.fillRect(0,0,1,1);
    }, 90);
    return stream;
  };
  const buffer = AudioContext.prototype.createBuffer;
  AudioContext.prototype.createBuffer = function(...args) {
    const audio = buffer.apply(this,args);
    if (this === f.ctx) audio.getChannelData(0).fill(0.2);
    return audio;
  };
}

async function check(page, url) {
  const errors = [], posts = [];
  let unblock, loseReceipt = false;
  const gate = new Promise(resolve => { unblock = resolve; });
  page.setDefaultTimeout(16000);
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", async route => {
    const req = route.request();
    if (req.url().startsWith(url)) {
      if (req.method() === "POST") {
        const endpoint = new URL(req.url()).pathname;
        posts.push(endpoint);
        if (endpoint === "/action") await gate;
        if (endpoint === "/dialogue" && loseReceipt) {
          loseReceipt = false;
          const response = await route.fetch();
          assert.equal(response.status(), 200);
          await response.dispose();
          return route.abort();
        }
      }
      return route.continue();
    }
    if (/^http:\/\/127\.0\.0\.1:\d+\/[a-f0-9]{32}\//.test(req.url()) && !req.headers()["x-lab-token"]) {
      return route.continue();
    }
    errors.push("unexpected request");
    return route.abort();
  });
  await require("./speech_fixture.cjs")({addInitScript: f =>
    page.addInitScript("(" + f + ")();(" + synthetic + ")();")});
  const read = () => page.evaluate(async () => (await fetch("/state", {
    headers:{"X-Lab-Token":document.querySelector('meta[name="lab-token"]').content},
  })).json());
  const click = id => page.locator("#" + id).click();
  const status = value => page.locator('#dialogueBox[data-status="' + value + '"]').waitFor();
  await page.goto(url);
  const button = page.frameLocator("#live").getByRole("button",{name:"完成"});
  await button.waitFor();
  const first = await read();
  const source = () => fs.readFileSync(path.join(first.worktree, "src/App.jsx"), "utf8");
  const before = source();
  assert.equal(await page.evaluate(() => fixture.calls + fixture.screens), 0);
  for (const surface of ["monitor","browser"]) {
    await page.evaluate(s => { fixture.surface = s; fixture.wrongTab = true; }, surface);
    await click("startDialogue");
    await status("off");
    assert.deepEqual(await page.evaluate(() => [fixture.calls,fixture.video.readyState]), [0,"ended"]);
  }
  await page.evaluate(() => { fixture.wrongTab = false; });
  await click("startDialogue");
  await status("ready");
  // This real Vite fixture has no doctype. Both turns must keep the hovered control.
  await button.hover();
  for (const [i,color] of ["蓝色","深蓝色"].entries()) {
    await page.evaluate(() => fixture.play(""));
    await page.waitForFunction(word => document.querySelector("#talkWords").textContent.includes(word) &&
      document.querySelector("#dialogueLatency").textContent.includes("增量 Spec"),color);
    const latency = await page.locator("#dialogueLatency").innerText();
    assert.ok(Number(latency.match(/(\d+) ms/)[1]) <= 5000, latency);
    const state = await read();
    assert.equal(state.revision, first.revision + i + 1);
    assert.equal(state.phase,"AWAITING_APPROVAL");
    assert.equal(state.spec.goal,"调整「完成」按钮");
    assert.ok(state.actions.includes("approve") && state.spec.behavior.includes(color));
    assert.deepEqual(state.usage,first.usage);
    assert.equal(state.diff,first.diff);
    assert.equal(source(),before);
    assert.match(await page.locator("#talkContext").innerText(),/第 1 版.*累计 Diff.*指向「完成」/);
    const green = await page.locator("#dialogueFrame").evaluate(c =>
      c.getContext("2d").getImageData(40,40,1,1).data[1]);
    assert.ok(Math.abs(green-136)<10);
  }
  assert.deepEqual(posts,["/utterance","/dialogue","/utterance","/dialogue"]);
  assert.deepEqual(await page.evaluate(() => [fixture.calls,fixture.screens,fixture.spoken,fixture.stops]),[1,3,2,1]);
  // The server applied a status turn but its response never reached the controller.
  loseReceipt = true;
  await page.evaluate(() => fixture.play(""));
  await status("off");
  await page.locator("#startDialogue:enabled").waitFor();
  assert.equal((await read()).revision, first.revision + 3);
  assert.deepEqual(posts,["/utterance","/dialogue","/utterance","/dialogue","/utterance","/dialogue"]);
  assert.deepEqual(await page.evaluate(() => [fixture.track.readyState,fixture.video.readyState]),["ended","ended"]);
  await click("startDialogue");
  await status("ready");
  await click("approve");
  await status("paused");
  assert.deepEqual(await page.evaluate(() => [fixture.track.enabled,fixture.video.enabled]),[false,false]);
  await page.evaluate(() => {
    Object.defineProperty(document,"hidden",{value:true,configurable:true});
    document.dispatchEvent(new Event("visibilitychange"));
    delete document.hidden;
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await status("off");
  assert.deepEqual(await page.evaluate(() => [fixture.track.readyState,fixture.video.readyState]),["ended","ended"]);
  unblock();
  await page.locator("#commit").waitFor();
  await page.frameLocator("#live").locator("button[style*=darkblue]").waitFor();
  assert.equal((await read()).iteration,2);
  await status("off");
  assert.deepEqual(await page.evaluate(() => [fixture.track.readyState,fixture.video.readyState,
    fixture.calls,fixture.screens,document.querySelector("#dialogueFrame").width]),["ended","ended",2,4,0]);
  assert.deepEqual(errors,[]);
  console.log("PASS restricted capture, pointer, correction, lost receipt, approval, paused revocation and HMR");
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
    await check(await browser.newPage({viewport:{width:1350,height:1100}}),url);
  } finally {
    server.kill("SIGINT");
    await browser?.close();
    await exited;
  }
}
main().catch(error => { console.error(error); process.exitCode=1; });
