// Dedicated controller and real Vite sample. No real device or existing project.
"use strict";
const assert = require("node:assert/strict");
const {spawn,execFileSync} = require("node:child_process");
const {once} = require("node:events");
const {chromium} = require("playwright-core");
const local = process.argv.includes("--local-model");
const python = process.env.PYLOCAL || "python3";

const fixture = `
import os, shutil, sys
from contextlib import nullcontext
from recall_trial import load_decoder, local_model, preview
os.defpath = os.path.dirname(shutil.which("node")) + ":" + os.defpath
local = sys.argv[1] == "local"
with local_model() if local else nullcontext(None) as model:
    with preview(load_decoder() if local else None, model) as server:
        print(server.origin + "/", flush=True)
        sys.stdin.buffer.read(1)
`;

function fakeMedia() {
  if (window !== top) return;
  const f = window.fixture;
  f.mode = "play";
  f.shared = 0;
  window.RestrictionTarget = {fromElement:async el => el};
  navigator.mediaDevices.getDisplayMedia = async () => {
    f.shared++;
    const canvas = document.createElement("canvas"), context = canvas.getContext("2d");
    const app = document.getElementById("live");
    canvas.width = app.clientWidth;
    canvas.height = app.clientHeight;
    const stream = canvas.captureStream(10);
    const track = f.trackVideo = stream.getVideoTracks()[0];
    track.getSettings = () => ({displaySurface:"browser"});
    track.restrictTo = async stage => {
      if (stage.firstElementChild !== app) throw Error("Wrong preview");
    };
    track.applyConstraints = async () => {};
    f.paint = async bytes => {
      const image = await createImageBitmap(new Blob([Uint8Array.from(atob(bytes), x => x.charCodeAt(0))]));
      context.drawImage(image,0,0);
      image.close();
    };
    // Continue presenting unchanged frames without recording anything.
    let tick = 0;
    const timer = setInterval(() => {
      if (track.readyState === "ended") return clearInterval(timer);
      context.fillStyle = ++tick % 2 ? "#444" : "#fff";
      context.fillRect(0,0,1,1);
    },80);
    return stream;
  };
}

function speech() {
  return execFileSync(python,["-B","-c",`
import sys, wave
from mandarin_probe import synthesize
pcm = synthesize("刚才那个","Tingting",190)
with wave.open(sys.stdout.buffer,"wb") as wav:
    wav.setparams((1,2,16000,0,"NONE","NONE"))
    wav.writeframes(pcm)
`],{cwd:__dirname}).toString("base64");
}

async function check(page, url, stop) {
  const problems = [], pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  const field = id => page.locator("#" + id);
  const app = page.frameLocator("#live");
  const labels = [["触发超长","任务名称过长"],["触发重名","任务名称已存在"]];
  const captureCount = () => page.evaluate(() => fixture.calls + fixture.shared);
  page.on("pageerror", e => problems.push(e.message));
  page.setDefaultTimeout(local ? 28000 : 10000);
  await require("./speech_fixture.cjs")(page);
  await page.addInitScript(fakeMedia);
  let blocked = !local;
  await page.route("**/*", route => {
    const req = route.request(), address = req.url();
    if (address.startsWith(url) && (req.method() === "GET" ||
        (local && /^\/realtime\/(open|turn|close|cancel)$/.test(new URL(address).pathname)))) {
      return route.continue();
    }
    if (req.method() === "GET" && /^http:\/\/127\.0\.0\.1:\d+\/[0-9a-f]{32}\//.test(address) &&
        !req.headers()["x-lab-token"]) {
      if (blocked && new URL(address).pathname.endsWith("/src/main.jsx")) return route.abort();
      return route.continue();
    }
    problems.push("Unexpected network request or project action");
    return route.abort();
  });
  await page.goto(url);
  if (blocked) {
    // An iframe load event alone does not mean React actually rendered.
    await field("live").waitFor();
    await page.evaluate(() => window.postMessage("charades:sample-mounted", location.origin));
    await field("runtime").filter({hasText:"样例未加载"}).waitFor();
    assert(await field("rtRecall").isHidden() || await field("rtRecall").isDisabled());
    assert.equal(await captureCount(),0);
    blocked = false;
    page.once("dialog", d => d.accept());
    await field("rtRemount").click();
  }
  const trigger = label => app.getByRole("button",{name:label});
  await trigger(labels[0][0]).waitFor();
  await field("rtRecall:enabled").waitFor();
  assert.equal(await page.title(),"刚才那个 · CharADEs");
  assert.deepEqual(await page.locator("button:visible").allTextContents(),["开麦并共享预览 · 只读回看"]);
  assert.equal(await captureCount(),0);
  const wav = local && speech();
  const paint = async () => {
    // In-memory only, restricted to this generated, isolated iframe.
    const image = await field("live").screenshot();
    await page.evaluate(b => fixture.paint(b),image.toString("base64"));
  };
  if (local) {
    await field("rtRecall").click();
    await page.locator('#rtPanel[data-status=ready]').waitFor();
  }
  for (const [label,text] of labels) {
    if (local) { await paint(); await pause(650); }
    await trigger(label).click();
    const red = app.getByRole("alert").filter({hasText:text});
    await red.waitFor();
    if (local) await paint();
    await red.waitFor({state:"hidden"});
    if (local) {
      await paint();
      await pause(320);
      await page.evaluate(w => fixture.play(w),wav);
      await field("rtReply").filter({hasText:text}).waitFor();
      console.log("PASS", label,await field("rtReply").innerText(),await field("rtLatency").innerText());
      await pause(1000);
    }
  }
  if (local) {
    await field("rtEnd").click();
    await field("rtRecall:enabled").waitFor();
    assert.deepEqual(await page.evaluate(() => [fixture.trackVideo.readyState,fixture.track.readyState]),
      ["ended","ended"]);
  } else {
    assert.equal(await captureCount(),0);
    for (const width of [1024, 820, 390]) {
      await page.setViewportSize({width,height:800});
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      assert(await trigger("触发重名").isVisible());
    }
  }
  await stop();
  await field("message").filter({hasText:"Recall.command"}).waitFor();
  assert(await field("trialGuide").isHidden());
  assert.equal(await field("live").count(),0);
  assert.equal(await page.locator("button:visible").count(),0);
  assert.deepEqual(problems,[]);
  console.log("PASS trial mount, read-only controls, transient messages and relaunch guidance");
}

async function main() {
  const server = spawn(python,["-EBs","-c",fixture,local ? "local" : "mock"],
    {cwd:__dirname,stdio:["pipe","pipe","inherit"]});
  const exited = once(server,"exit");
  let browser;
  const stop = async () => {
    if (!server.stdin.writableEnded) server.stdin.end();
    assert.equal((await exited)[0],0);
  };
  try {
    const [data] = await Promise.race([once(server.stdout,"data"),exited]);
    const url = String(data).trim();
    assert.match(url,/^http:\/\/127\.0\.0\.1:\d+\/$/);
    browser = await chromium.launch({channel:"chrome",headless:true});
    await check(await browser.newPage({viewport:{width:1280,height:720}}),url,stop);
  } finally {
    await browser?.close();
    await stop();
  }
}

main().catch(error => { console.error(error); process.exitCode=1; });
