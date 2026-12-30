// Temporary Git + Vite, real project HTTP and a fresh Chrome. Only synthetic media.
// --local-model uses installed SenseVoice and Qwen3-VL, never a hosted provider.
"use strict";
const assert = require("node:assert/strict");
const {spawn, execFileSync} = require("node:child_process");
const {once} = require("node:events");
const fs = require("node:fs");
const path = require("node:path");
const {chromium} = require("playwright-core");
const local = process.argv[2] === "--local-model";
const python = process.env.PYLOCAL || "python3";

const serverFixture = String.raw`
import os, shutil, sys, threading
from pathlib import Path
from preview_recall import PROMPT
from project import ProjectLab
from project_server import ProjectServer
from test_vite_flow import APP, ViteFlowTests

os.defpath = str(Path(shutil.which("node")).parent) + ":" + os.defpath
f = ViteFlowTests()

def model(turn, *, text, phase, iteration, history, image, audio):
    assert text == PROMPT and not history and not audio
    assert iteration == 1 and phase == "PREVIEW_ALIGN"
    assert image.startswith(b"\x89PNG")
    yield "任务名称过长"

def external_edit():
    # Only the fixture can produce an unrelated hot update. No browser action.
    if os.read(0, 1) == b"2":
        f.draft("改为办妥")
        f.edit("完成", "办妥")

try:
    f.setUp()
    f.lab = ProjectLab(f.project, realtime="local")
    f.addCleanup(f.lab.close)
    f.act("select", file=APP)
    if sys.argv[1] == "local":
        from speech_server import load_decoder
        from realtime_local import local_model
        decode = load_decoder()
        model = f.enterContext(local_model())
    else:
        decode = lambda pcm: "刚才那个" if any(pcm) else ""
    with ProjectServer(f.lab, decode, model, captions=lambda: None) as server:
        f.first()
        threading.Thread(target=external_edit, daemon=True).start()
        print(server.origin + "/", flush=True)
        server.serve_forever()
except KeyboardInterrupt:
    pass
finally:
    f.doCleanups()
`;

function speech() {
  if (!local) return "";
  return execFileSync(python,["-B","-c",`
import sys, wave
from mandarin_probe import synthesize
pcm = synthesize("刚才那个", "Tingting", 190)
with wave.open(sys.stdout.buffer, "wb") as wav:
    wav.setparams((1, 2, 16000, 0, "NONE", "NONE"))
    wav.writeframes(pcm)
`],{cwd:__dirname}).toString("base64");
}

function synthetic(mock) {
  if (window !== top) return;
  const f = window.fixture;
  f.mode = "play";
  f.screens = 0;
  Object.defineProperty(window,"speechSynthesis",{value:{
    getVoices:() => [], cancel() {}, speak() { throw Error("Unexpected speaker"); },
  }});
  const create = AudioContext.prototype.createBuffer;
  if (mock) AudioContext.prototype.createBuffer = function(...args) {
    const buffer = create.apply(this,args);
    if (this === f.ctx) buffer.getChannelData(0).fill(0.2);
    return buffer;
  };
  window.RestrictionTarget = {fromElement: async el => el};
  navigator.mediaDevices.getDisplayMedia = async options => {
    if (options.audio !== false || options.video?.displaySurface !== "browser" ||
        !options.preferCurrentTab) throw Error("Unexpected capture");
    f.screens++;
    const c = document.createElement("canvas"), ctx = c.getContext("2d");
    c.width = 480;
    c.height = 270;
    const stream = c.captureStream(10);
    const track = f.video = stream.getVideoTracks()[0];
    track.getSettings = () => ({displaySurface:"browser"});
    track.restrictTo = async stage => {
      if (stage.id !== "stage" || stage.firstElementChild?.id !== "live") throw Error("Wrong area");
      f.restricted = track;
    };
    track.applyConstraints = async () => {};
    let i = 0;
    f.lines = 0;
    const timer = setInterval(() => {
      if (track.readyState === "ended") return clearInterval(timer);
      ctx.fillStyle = "white";
      ctx.fillRect(0,0,480,270);
      ctx.fillStyle = "black";
      ctx.font = "20px sans-serif";
      ctx.fillText("新增任务",30,45);
      ctx.strokeRect(30,60,420,45);
      // A tiny heartbeat keeps Chrome presenting even the blank frames.
      ctx.fillStyle = ++i % 2 ? "#001122" : "#061827";
      ctx.fillRect(472,3,5,5);
      ctx.fillStyle = "#bb0000";
      if (f.lines) ctx.fillText("任务名称过长",30,151);
      if (f.lines === 2) ctx.fillText("任务名称已存在",30,221);
    },60);
    return stream;
  };
  // Hold a real, complete answer until after a version change. Ignore abort
  // at this boundary to ensure the UI independently rejects late responses.
  const send = window.fetch;
  window.fetch = async (...args) => {
    const response = await send(...args);
    if (!f.delay || args[0] !== "/realtime/turn") return response;
    const body = await response.text();
    f.withheld = response.ok && body.trim().split("\n").some(line =>
      JSON.parse(line).delta?.includes("任务名称过长"));
    await new Promise(resolve => { f.release = resolve; });
    return new Response(body, {status:response.status, headers:response.headers});
  };
}

async function check(page, url, server) {
  const problems = [], turns = [], wav = speech();
  page.setDefaultTimeout(local ? 32000 : 12000);
  page.on("pageerror", error => problems.push(error.message));
  await page.route("**/*", async route => {
    const req = route.request(), address = req.url();
    if (address.startsWith(url)) {
      if (req.method() === "GET") return route.continue();
      const op = new URL(address).pathname;
      if (req.method() === "POST" && /^\/realtime\/(open|turn|cancel|close)$/.test(op)) {
        if (op === "/realtime/open") {
          const d = req.postDataJSON();
          if (!d.recall || d.provider !== "local" || d.hands_free || d.audio_only) problems.push("grant");
        }
        if (op === "/realtime/turn") {
          const h = req.headers(), kind = h["x-lab-recall"];
          const width = +h["x-lab-width"], height = +h["x-lab-height"];
          const body = req.postDataBuffer(), pixels = width * height * 3;
          // Verify the real selected frame contains the vanished middle line.
          let ink = 0;
          if (width === 480 && height === 270) {
            const rgb = body.subarray(-pixels);
            for (let i=480*123*3; i<480*160*3; i+=3) {
              if (rgb[i] >= 120 && rgb[i] - Math.max(rgb[i+1],rgb[i+2]) >= 70) ink++;
            }
          }
          turns.push([kind,width,height,ink > 32]);
        }
        return route.continue();
      }
    }
    if (req.method() === "GET" && /^http:\/\/127\.0\.0\.1:\d+\/[a-f0-9]{32}\//.test(address)
        && !req.headers()["x-lab-token"]) return route.continue();
    problems.push("Unexpected network request or project action");
    return route.abort();
  });
  await require("./speech_fixture.cjs")({addInitScript: f =>
    page.addInitScript("(" + f + ")();(" + synthetic + ")(" + !local + ");")});
  const field = id => page.locator("#" + id);
  const status = name => page.locator('#rtPanel[data-status="' + name + '"]').waitFor();
  const read = () => page.evaluate(async () => (await fetch("/state", {
    headers:{"X-Lab-Token":document.querySelector('meta[name="lab-token"]').content},
  })).json());
  async function start() {
    await field("rtRecall").click();
    await status("ready");
    assert(await page.evaluate(() => fixture.restricted === fixture.video));
    assert(await field("rtEnd").isVisible());
  }
  async function closed() {
    await status("off");
    assert.deepEqual(await page.evaluate(() => [fixture.track.readyState,fixture.video.readyState,
      document.getElementById("rtFrame").width]),["ended","ended",0]);
    for (const id of ["rtReply","rtHeard"]) assert.equal(await field(id).textContent(),"");
  }
  const expected = ["没看清刚才的提示，请再触发一次。","第 1 版，预览中部，可能是『任务名称过长』。",
    "刚才有多条提示，你指哪一条？请单独再触发一次。"];
  async function ask(lines, delayed=false) {
    const index = turns.length;
    await page.evaluate(async ({lines,wav,delayed}) => {
      const pause = ms => new Promise(resolve => setTimeout(resolve,ms));
      await pause(420);
      if (lines) {
        fixture.lines = lines;
        await pause(550);
        fixture.lines = 0;
        await pause(360);
      }
      fixture.delay = delayed;
      await fixture.play(wav);
    },{lines,wav,delayed});
    if (delayed) await page.waitForFunction(() => !!fixture.release);
    else await status("ready");
    assert.deepEqual(turns.slice(index), [lines === 1 ? ["middle",480,270,true] :
      [lines ? "multiple" : "none",0,0,false]]);
    assert(await field("rtNote").isHidden());
    if (!delayed) assert.equal(await field("rtReply").textContent(),expected[lines]);
  }

  await page.goto(url);
  const live = page.frameLocator("#live");
  await live.getByRole("button",{name:"完成"}).waitFor();
  const first = await read(), frame = page.frame({url:first.dev_url});
  const source = () => fs.readFileSync(path.join(first.worktree,"src/App.jsx"),"utf8");
  const before = source();
  async function gated() {
    // Exercise stale-click guards as well as the rendered disabled state.
    // CLI modes are exclusive. Simulate an occupied peer inside the fixture.
    return page.evaluate(() => {
      const buttons = ["rtRecall","rtRemount"].map(id => document.getElementById(id));
      const original = document.getElementById("live");
      const locked = () => {
        renderVoiceControls();
        remount();
        return buttons.every(b => b.disabled) && original === document.getElementById("live");
      };
      const results = [];
      const prior = unlock;
      unlock = performance.now()+1000;
      try { results.push(locked()); }
      finally { unlock = prior; }
      for (const owner of [visual,dialogue]) {
        const descriptor = Object.getOwnPropertyDescriptor(owner,"active");
        Object.defineProperty(owner,"active",{configurable:true,value:true});
        try { results.push(locked()); }
        finally { Object.defineProperty(owner,"active",descriptor); }
      }
      renderVoiceControls();
      return results;
    });
  }
  await field("rtRecall:enabled").waitFor();
  assert.deepEqual(await gated(),[true,true,true]);
  await frame.evaluate(() => { window.sameDocument = true; });
  assert.equal(await page.evaluate(() => fixture.calls + fixture.screens),0);
  await start();
  await ask(1);
  const latency = await field("rtLatency").textContent();
  assert.match(latency,/^完整回答 \d+ ms$/);
  if (!local) {
    await ask(0); // The previous observation has already been consumed.
    await ask(2);
    // Barge in before the old response is delivered. Releasing it must
    // neither restore the previous hint nor overwrite the new refusal.
    await ask(1,true);
    assert(await page.evaluate(() => fixture.withheld));
    await ask(0);
    await page.evaluate(() => {
      fixture.release();
      fixture.release = null;
      fixture.withheld = false;
    });
    assert.equal(await field("rtReply").textContent(),expected[0]);
  }
  await field("rtEnd").click();
  await closed();
  const current = await read();
  for (const key of ["revision","phase","spec","iteration","diff","branch","worktree","dev_url"]) {
    assert.deepEqual(current[key],first[key]);
  }
  assert.equal(source(),before);
  if (!local) {
    await start();
    await page.evaluate(() => fixture.video.dispatchEvent(new Event("ended")));
    await closed();
    await start();
    await ask(1,true);
    assert(await page.evaluate(() => fixture.withheld));
    server.stdin.write("2");
    await live.getByRole("button",{name:"办妥"}).waitFor();
    await field("iteration").filter({hasText:"第 2 版"}).waitFor();
    await closed();
    assert(await frame.evaluate(() => window.sameDocument));
    await page.evaluate(() => fixture.release());
    await field("rtRemount").waitFor();
    assert(await field("rtRecall").isHidden() || await field("rtRecall").isDisabled());
    assert.equal(await field("rtReply").textContent(),"");
    page.once("dialog", dialog => dialog.accept());
    await field("rtRemount").click();
    await field("rtRecall:enabled").waitFor();
    assert.deepEqual(await page.evaluate(() => [fixture.calls, fixture.screens]),[3,3]);
  }
  assert.deepEqual(problems,[]);
  console.log(local ? "PASS synthetic microphone and preview with local SenseVoice and Qwen3-VL" :
    "PASS one/no/multiple hints, release, revocation, late result and HMR remount", latency);
}

async function main() {
  const server = spawn(python,["-B","-c",serverFixture,local ? "local" : "mock"],
    {cwd:__dirname,stdio:["pipe","pipe","inherit"]});
  const exited = once(server,"exit");
  let browser;
  try {
    const [data] = await Promise.race([once(server.stdout,"data"),exited]);
    const url = String(data).trim();
    assert.match(url,/^http:\/\/127\.0\.0\.1:\d+\/$/);
    browser = await chromium.launch({channel:"chrome",headless:true});
    await check(await browser.newPage({viewport:{width:1280,height:720}}),url,server);
  } finally {
    server.kill("SIGINT");
    await browser?.close();
    await exited;
  }
}
main().catch(error => { console.error(error); process.exitCode=1; });
