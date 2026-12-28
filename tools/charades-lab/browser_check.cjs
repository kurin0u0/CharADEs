// Run against a fresh disposable server and Chrome profile. No real devices or screenshots.
"use strict";
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const {once} = require("node:events");
const {chromium} = require("playwright-core");

async function browserChecks(url, browser) {
  const p = await browser.newPage({viewport: {width: 1330, height: 850}, locale:"zh-CN"});
  p.setDefaultTimeout(6500);
  const problems = [], posts = [];
  p.on("pageerror", err => problems.push(String(err)));
  await p.route("**/*", async route => {
    const req = route.request();
    if (!req.url().startsWith(url)) {
      problems.push("Nonlocal request");
      return route.abort();
    }
    if (req.method() === "POST") posts.push(req.postDataJSON());
    await route.continue();
  });
  await p.addInitScript(() => {
    const calls = window.fixture = {
      mic: 0, camera: 0, display: 0, said: [], cancels: 0, transcript: "每次加十。",
    };
    // Stub every device entry before navigation. Audio is routed to a MediaStream, not speakers.
    Object.defineProperty(navigator, "mediaDevices", {value: {
      async getDisplayMedia(options) {
        calls.display++;
        calls.displayAudio = options.audio;
        throw new DOMException("Simulated refusal", "NotAllowedError");
      },
      async getUserMedia(options) {
        if (options.video) {
          calls.camera++;
          return new Promise(resolve => {
            calls.grant = () => {
              const canvas = document.createElement("canvas");
              const s = canvas.captureStream(5);
              calls.track = s.getVideoTracks()[0];
              resolve(s);
            };
          });
        }
        calls.mic++;
        const ctx = new AudioContext();
        const tone = ctx.createOscillator();
        const dest = ctx.createMediaStreamDestination();
        tone.connect(dest);
        tone.start();
        calls.audioTrack = dest.stream.getAudioTracks()[0];
        calls.stopOscillator = () => { tone.stop(); ctx.close(); };
        return dest.stream;
      }
    }});
    class LocalRecognition {
      static async available(options) { return options.processLocally ? "available" : "unavailable"; }
      start() {
        if (this.processLocally !== true) throw Error("cloud recognition requested");
        queueMicrotask(() => this.onresult({results:[{isFinal:true, 0:{transcript:calls.transcript}}]}));
      }
      abort() {}
    }
    LocalRecognition.prototype.processLocally = false;
    window.SpeechRecognition = LocalRecognition;
    window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
    Object.defineProperty(window, "speechSynthesis", {value: {
      speaking:false,
      getVoices: () => [{localService:false,lang:"zh-CN"},{localService:true,lang:"zh-CN"}],
      speak(line) {
        if (!line.voice.localService) throw Error("remote voice");
        calls.said.push(line.text);
        this.speaking = true;
      },
      cancel() { this.speaking = this.pending = false; calls.cancels++; }
    }});
  });

  // Audio and canvas signals are updated by timers, independently of display refresh.
  const waitForSignal = predicate => p.waitForFunction(predicate, undefined, {polling: 60});
  const locator = css => p.locator(css);
  const click = css => locator(css).click();
  const action = name => locator('[data-action="' + name + '"]');
  const fit = async () => assert.equal(await p.evaluate(() => document.documentElement.scrollWidth), p.viewportSize().width);
  await p.goto(url);
  await action("approve").waitFor();
  await fit();
  await click("#increment");
  assert.equal(await locator("#value").textContent(), "1");
  await click("#zero");
  assert.equal(posts.length, 0);
  await click("#media-open");
  await click("#media-synthetic");
  await waitForSignal(() => Number(document.querySelector("#media-keyframes").textContent) >= 2 &&
    document.querySelector("#media-level").value > 0);
  assert.deepEqual(await p.evaluate(() => [fixture.mic, fixture.camera, fixture.display]), [0,0,0]);
  await p.evaluate(() => { fixture.videoTrack = document.getElementById("media-video").srcObject.getTracks()[0]; });
  await click("#media-stop");
  assert.equal(await p.evaluate(() => fixture.videoTrack.readyState), "ended");
  assert.equal(await locator("#media-keyframes").textContent(), "0");
  await click("#media-screen");
  await locator("#media-visual-status[data-error]").waitFor();
  assert.equal(await p.evaluate(() => fixture.displayAudio), false);
  await click("#media-camera");
  await click("#media-close");
  await p.evaluate(() => fixture.grant());
  await waitForSignal(() => fixture.track.readyState === "ended");
  assert.equal(await p.evaluate(() => document.querySelector("#media-video").srcObject), null);
  assert.equal(posts.length, 0);
  console.log("PASS synthetic signal, display denial, late camera grant and track cleanup");

  await locator("#speak").check();
  await locator("#barge").check();
  await waitForSignal(() => document.querySelector("#audio-note").innerText.includes("已打断"));
  assert.equal(await p.evaluate(() => window.speechSynthesis.speaking), false);
  // Keep talking across a second announcement, including time in the speech queue.
  await p.evaluate(() => {
    fixture.cancelsBefore = fixture.cancels;
    window.localProgress.say("下一条进度");
    window.speechSynthesis.speaking = false;
    window.speechSynthesis.pending = true;
  });
  await waitForSignal(() => fixture.cancels > fixture.cancelsBefore && !window.speechSynthesis.pending);
  await p.evaluate(() => window.localProgress.say("仍在插话"));
  await waitForSignal(() => !window.speechSynthesis.speaking);
  await locator("#barge").uncheck();
  assert.equal(await p.evaluate(() => fixture.audioTrack.readyState), "ended");
  await p.evaluate(() => fixture.stopOscillator());
  assert.equal(posts.length, 0);
  await locator("#request").fill("不要加五");
  await locator("#request").press("Enter");
  await locator("#suggestion").waitFor();
  assert(await action("approve").isDisabled());
  await click("#voice");
  await waitForSignal(() => document.querySelector("#target").textContent === "+10");
  assert.deepEqual(posts.map(post => post.action), ["revise"]);
  console.log("PASS mocked local speech, interruption, negative phrase and no implicit approval");

  // Losing the approval response must not send a second approval.
  await p.route("**/action", async route => {
    const body = route.request().postDataJSON();
    if (body.action !== "approve") return route.fallback();
    posts.push(body);
    await route.fetch();
    await route.abort();
  }, {times: 1});
  await action("approve").click();
  await action("commit").waitFor();
  assert.equal(posts.filter(post => post.action === "approve").length, 1);
  await click("#increment");
  await click("#increment");
  assert.equal(await locator("#value").textContent(), "20");
  assert.match(await locator("#diff").innerText(), /\+STEP = 10/);
  assert.match(await locator("#usage").innerText(), /20.*10/);
  assert(await p.evaluate(() => fixture.said.some(line => line.includes("测试均通过"))));
  await fit();
  await action("commit").click();
  await action("reset").waitFor();
  assert.match(await locator("#commit").innerText(), /^[0-9a-f]{7,}$/);
  await action("reset").click();
  await action("approve").waitFor();
  console.log("PASS lost approval receipt, progress, +10 twice, diff and branch commit");

  await p.setViewportSize({width:375, height:812});
  await fit();
  await click('[data-step="2"]');
  await waitForSignal(() => document.querySelector("#target").textContent === "+2");
  await locator("#slow").check();
  await action("approve").click();
  await locator('[data-event="file_changed"]').waitFor();
  await click("#increment");
  assert.equal(await locator("#value").textContent(), "1");
  await action("stop").click();
  await action("discard").waitFor();
  assert.match(await locator("#title").innerText(), /任务已停止/);
  assert.equal(await action("commit").isVisible(), false);
  assert.match(await locator("#diff").innerText(), /\+STEP = 2/);
  await fit();
  await action("discard").click();
  await action("reset").waitFor();
  assert.match(await locator("#title").innerText(), /已丢弃/);
  await action("reset").click();
  await action("approve").click();
  await action("commit").waitFor();
  await action("discard").click();
  await action("reset").waitFor();
  for (const post of posts) {
    for (const key of Object.keys(post)) assert(["action", "revision", "step", "slow"].includes(key));
  }
  assert.deepEqual(problems, []);
  console.log("PASS mobile, responsive while running, stop with diff, discard twice, no external requests");
}

async function main() {
  const server = spawn("python3", ["-B", "serve.py", "--no-open"], {cwd: __dirname, stdio:["ignore","pipe","inherit"]});
  const exited = once(server, "exit");
  let browser;
  try {
    const first = await Promise.race([once(server.stdout, "data"), exited]);
    const url = String(first[0]).match(/http:\/\/127\.0\.0\.1:\d+\//)?.[0];
    assert(url, "Local experiment did not start");
    browser = await chromium.launch({channel:"chrome", headless:true, args:["--disable-background-networking"]});
    await browserChecks(url, browser);
  } finally {
    server.kill("SIGINT");
    await browser?.close();
    await exited;
  }
}

main().catch(err => {console.error(err); process.exitCode=1;});
