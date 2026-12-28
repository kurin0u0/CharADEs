// No real devices. Only --live uses SenseVoice and consumes one approved Codex turn.
"use strict";
const assert = require("node:assert/strict");
const {spawn, execFileSync} = require("node:child_process");
const {once} = require("node:events");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const {chromium} = require("playwright-core");

const live = process.argv.length === 3 && process.argv[2] === "--live";
const mock = `
import sys
import spoken
from provider import Cancelled
from speech_server import SpeechServer, SpokenLab, serve
from pathlib import Path
SpokenLab.exports = Path(sys.argv.pop())
def fake(step, limit, cancel):
    if step == 5 and cancel.wait(5):
        raise Cancelled()
    return f"return min(value + {step}, {limit})", None
spoken.generate = fake
inputs = iter(["不要每次加三，最多加到十", "每次加五，最多加到二十", "每次加三，最多加到十", "每次加五，最多加到二十"])
serve(SpokenLab, lambda lab: SpeechServer(lab, lambda _: next(inputs)), "fixture")
`;

function sample(root, text) {
  if (!live) return "";
  const source = path.join(root, "test.aiff"), wav = source + ".wav";
  execFileSync("/usr/bin/say", ["-v", "Tingting", "-o", source, text]);
  execFileSync("/usr/bin/afconvert", ["-f", "WAVE", "-d", "LEI16@16000", "-c", "1", source, wav]);
  return fs.readFileSync(wav).toString("base64");
}

async function check(url, browser, root) {
  const p = await browser.newPage({viewport: {width: 1220, height: 820}});
  p.setDefaultTimeout(8000);
  const posts = [], problems = [];
  p.on("pageerror", e => problems.push(e.message));
  await p.route("**/*", async route => {
    const r = route.request();
    if (!r.url().startsWith(url)) {
      problems.push("Unexpected external request");
      return route.abort();
    }
    if (r.method() === "POST") {
      if (r.url() === url + "speech") {
        const size = r.postDataBuffer().length;
        if (!size || size % 2 || size > 256000) problems.push("Bad PCM");
        posts.push("speech");
      } else {
        const {action} = r.postDataJSON();
        posts.push(action);
        if (action === "approve" && !live && !posts.includes("commit")) {
          await route.fetch(); // A lost acknowledgement must only be followed by a read.
          return route.abort();
        }
      }
    }
    return route.continue();
  });
  await p.addInitScript(() => {
    const f = window.fixture = {calls: 0, mode: "deny"};
    Object.defineProperty(navigator, "mediaDevices", {value: {
      async getUserMedia(opts) {
        f.calls++;
        if (opts.video || !opts.audio) throw Error("Unexpected capture");
        if (f.mode === "deny") throw new DOMException("Denied", "NotAllowedError");
        const ctx = f.ctx = new AudioContext({sampleRate: 16000});
        const dest = ctx.createMediaStreamDestination();
        f.track = dest.stream.getAudioTracks()[0];
        if (f.mode === "hold") {
          await new Promise(resolve => { f.grant = resolve; });
        }
        f.play = async wav => {
          await ctx.resume();
          const src = ctx.createBufferSource();
          src.buffer = wav ? await ctx.decodeAudioData(Uint8Array.from(atob(wav), c => c.charCodeAt(0)).buffer)
            : ctx.createBuffer(1, 4000, 16000);
          src.connect(dest);
          await new Promise(resolve => {
            src.onended = resolve;
            src.start(ctx.currentTime + 0.15);
          });
          await new Promise(resolve => setTimeout(resolve, 200));
        };
        return dest.stream;
      }
    }});
  });
  const click = id => p.locator("#" + id).click();
  const visible = (id, timeout = 8000) => p.locator("#" + id).waitFor({timeout});
  const label = id => p.locator("#" + id).innerText();
  const ended = async () => {
    await p.waitForFunction(() => fixture.track.readyState === "ended", null, {polling: 50});
    await p.evaluate(() => fixture.ctx.close());
  };
  await p.goto(url);
  await visible("listen");
  assert.equal(await p.evaluate(() => fixture.calls), 0);
  await click("listen");
  await visible("message");
  assert.match(await label("message"), /权限/);
  await p.evaluate(() => { fixture.mode = "hold"; });
  await click("listen");
  await p.waitForFunction(() => !!fixture.grant, null, {polling: 50});
  await click("cancel");
  await visible("listen");
  await p.evaluate(() => fixture.grant());
  await ended();
  await p.evaluate(() => { fixture.mode = "play"; });
  await click("listen");
  await visible("finish");
  await p.evaluate(() => window.dispatchEvent(new Event("pagehide")));
  await ended();
  await visible("listen");
  assert(!posts.includes("speech"));
  assert(!posts.includes("approve"));

  // A second tab started a new draft. The stale tab should recover by GET, without a retry.
  await p.evaluate(async () => {
    const token = document.querySelector('meta[name="lab-token"]').content;
    const headers = {"X-Lab-Token": token, "Content-Type": "application/json"};
    const {revision} = await (await fetch("/state", {headers})).json();
    const response = await fetch("/action", {method: "POST", headers,
      body: JSON.stringify({revision, action: "listen"})});
    if (!response.ok) throw Error("Could not advance draft");
  });
  await click("listen");
  await visible("cancel");
  assert.match(await label("message"), /卡片版本/);
  await click("cancel");
  await visible("listen");

  async function speak(text, target) {
    const wav = sample(root, text);
    await click("listen");
    await visible("finish");
    assert(!await p.locator("#approve").isVisible());
    await p.evaluate(w => fixture.play(w), wav);
    const start = Date.now();
    await click("finish");
    await visible(target ? "approve" : "message");
    const ms = Date.now() - start;
    console.log("ASR to card", ms, "ms", await label("heard"));
    await ended();
    if (target) assert.equal(await label("target"), target);
    else assert(!await p.locator("#approve").isVisible());
  }
  await speak("不要每次加三，最多加到十。", null);
  await speak("计数器每次加五，最多加到二十。", "每次 +5，上限 20");
  await speak("计数器每次加三，最多加到十。", "每次 +3，上限 10");
  assert.equal(posts.filter(x => x === "speech").length, 3);
  assert(!posts.includes("approve"));
  assert.equal(await label("increment"), "+1");
  assert.equal(await label("sequence"), "0 → 3 → 6 → 9 → 10 → 10");
  await click("approve");
  await p.waitForFunction(() => !document.querySelector("#commit").hidden ||
    document.querySelector("#title").textContent.includes("未完成"), null, {timeout: 80000, polling: 100});
  assert(await p.locator("#commit").isVisible(), await label("message"));
  assert.equal(posts.filter(x => x === "approve").length, 1);
  assert.match(await label("diff"), /return min\(/);
  assert.deepEqual(await p.locator("#diff span.meta").allTextContents().then(
    lines => lines.filter(line => /^(\+\+\+ |--- )/.test(line))), ["--- a/counter.py", "+++ b/counter.py"]);
  for (const n of [0, 3, 6, 9, 10, 10]) {
    if (n) await click("increment");
    assert.equal(await label("value"), String(n));
  }
  await click("zero");
  assert.equal(await label("value"), "0");
  console.log("Verified preview", await label("duration"), await label("usage"));
  await p.setViewportSize({width: 360, height: 740});
  assert(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert(!posts.includes("commit"));
  await click("commit");
  await visible("reset");
  assert.equal(posts.filter(x => x === "commit").length, 1);
  assert.deepEqual(problems, []);
  const [head, file] = (await label("bundle")).split(" · ");
  assert.match(head, /^[a-f0-9]{7,}$/);
  assert.equal(path.basename(file), "counter.bundle");
  if (!live) {
    await click("reset");
    await speak("每次加五，最多加到二十。", "每次 +5，上限 20");
    await click("approve");
    await click("stop");
    await visible("discard");
    assert(!await p.locator("#commit").isVisible());
    await click("discard");
    await visible("reset");
    assert.equal(posts.filter(x => x === "commit").length, 1);
    assert.deepEqual(problems, []);
    console.log("PASS stop and discard without another commit");
  }
  return {head, file};
}

async function run(root) {
  const server = spawn(live ? "./Spoken.command" : "python3",
    live ? ["--no-open"] : ["-B", "-c", mock, "--no-open", root],
    {cwd: __dirname, stdio: ["ignore", "pipe", "inherit"]});
  const exited = once(server, "exit");
  let browser, result;
  try {
    const [chunk] = await Promise.race([once(server.stdout, "data"), exited]);
    const url = String(chunk).match(/http:\/\/127\.0\.0\.1:\d+\//)?.[0];
    assert(url, "Spoken server did not start");
    browser = await chromium.launch({channel: "chrome", headless: true,
      args: ["--disable-background-networking", "--use-fake-device-for-media-stream"]});
    result = await check(url, browser, root);
  } finally {
    server.kill("SIGINT");
    await browser?.close();
    await exited;
  }
  const dst = path.join(root, "restored");
  const git = (...args) => execFileSync("/usr/bin/git", args, {encoding: "utf8"}).trim();
  git("clone", "-q", result.file, dst);
  assert(git("-C", dst, "rev-parse", "HEAD").startsWith(result.head));
  assert.equal(git("-C", dst, "rev-list", "--count", "HEAD"), "2");
  execFileSync("python3", ["-IB", "-c", `
import runpy
counter = runpy.run_path("counter.py")
n = counter["reset"]()
assert n == 0
for expected in [3, 6, 9, 10, 10]:
    n = counter["advance"](n)
    assert n == expected
assert counter["reset"]() == 0
`], {cwd: dst});
  console.log("PASS restored after shutdown", live ? result : "fixture");
}

const root = fs.mkdtempSync(path.join(os.tmpdir(), "charades-voice-"));
run(root).catch(e => { console.error(e); process.exitCode = 1; })
  .finally(() => fs.rmSync(root, {recursive: true, force: true}));
