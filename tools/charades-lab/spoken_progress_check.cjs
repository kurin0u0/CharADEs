// Chrome + ProjectServer + real Git. All media, synthesis and model calls are test doubles.
"use strict";
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const {once} = require("node:events");
const {chromium} = require("playwright-core");

const fixture = String.raw`
import json
from project import ProjectLab
from project_model import SPEC_SCHEMA
from project_server import ProjectServer
from provider import Cancelled, LabError
from test_vite_flow import APP, CARD, ViteFlowTests

f = ViteFlowTests()
words = iter(["把按钮改成完成", "还有什么建议", "先停下", "本轮验证失败",
              "测试开关", "开", "现在什么进度", "", "先停下", "现在什么进度"])

def model(turn, *, text, phase, iteration, history, image, audio):
    assert image is None and any(audio) and not iteration
    if text in ("测试开关", "开"):
        yield "开"
        return
    if phase == "IDLE":
        assert not history and text in ("把按钮改成完成", "本轮验证失败")
        yield "可以先核对文案。"
    else:
        assert phase == "EXECUTING" and text == "还有什么建议"
        assert history == [("把按钮改成完成", "可以先核对文案。")]
        yield "也可以保留原来的颜色。"

def query(prompt, schema, cancel):
    data = json.loads(prompt.splitlines()[-1])
    if schema == SPEC_SCHEMA:
        if data["transcript"] == "本轮验证失败":
            raise LabError("private-diagnostic")
        assert data["transcript"] == "把按钮改成完成"
        return CARD | {"behavior":data["transcript"]}, None
    assert data["spec"]["behavior"] == "把按钮改成完成"
    assert cancel.wait(25)
    raise Cancelled()

try:
    f.setUp()
    f.lab = ProjectLab(f.project, realtime="local")
    f.addCleanup(f.lab.close)
    f.act("select", file=APP)
    f.query.side_effect = query
    with ProjectServer(f.lab, lambda pcm: next(words), model) as server:
        print(server.origin + "/", flush=True)
        server.serve_forever()
except KeyboardInterrupt:
    pass
finally:
    f.doCleanups()
`;

function synthetic(controlClock = false) {
  const f = window.fixture;
  f.mode = "play";
  f.screens = f.peak = 0;
  f.spoken = [];
  // Feed a minute of synthetic samples without spending a minute of CI time.
  window.AudioWorkletNode = class extends AudioWorkletNode {
    constructor(...args) {
      super(...args);
      // Keep wall-clock silence from resetting a candidate during a GET.
      if (controlClock) Object.defineProperty(this.port, "onmessage", {writable:true});
      f.input = this.port;
    }
  };
  f.cancelled = [];
  navigator.mediaDevices.enumerateDevices = async () => [
    {kind:"audioinput", deviceId:"local-only", label:"USB Mic"},
    {kind:"videoinput", deviceId:"never", label:"Camera"},
  ];
  const capture = navigator.mediaDevices.getUserMedia;
  navigator.mediaDevices.getUserMedia = opts => {
    f.device = opts.audio.deviceId?.exact;
    return capture(opts);
  };
  navigator.mediaDevices.getDisplayMedia = async () => {
    f.screens++;
    throw Error("Audio-only requested a screen");
  };
  const create = AudioContext.prototype.createBuffer;
  AudioContext.prototype.createBuffer = function(...args) {
    const buffer = create.apply(this,args);
    if (this === f.ctx) buffer.getChannelData(0).fill(0.2);
    return buffer;
  };
  window.addEventListener("DOMContentLoaded", () => {
    const meter = document.getElementById("rtLevel");
    new MutationObserver(() => { f.peak = Math.max(f.peak,meter.value); })
      .observe(meter,{attributes:true,attributeFilter:["value"]});
  });
  window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
  Object.defineProperty(window, "speechSynthesis", {value:{
    getVoices: () => [{lang:"zh-CN",localService:true}],
    // Keep the utterance active until interrupted. A late end must not restart playback.
    speak(line) {
      f.spoken.push(line.text);
      f.line = line;
      line.onstart();
    },
    cancel() {
      const line = f.line;
      f.line = null;
      f.cancelled.push(line.text);
      queueMicrotask(() => line.onend());
    },
  }});
}

async function check(page,url) {
  const errors = [], posts = [];
  page.setDefaultTimeout(12000);
  page.on("pageerror", err => errors.push(err.message));
  await page.route("**/*", route => {
    const r = route.request();
    if (!r.url().startsWith(url)) {
      errors.push("unexpected request");
      return route.abort();
    }
    if (r.method() === "POST") {
      const op = new URL(r.url()).pathname.split("/").pop();
      if (op === "open" && !r.postDataJSON().audio_only) errors.push("unexpected grant");
      if (op === "turn" && (r.headers()["x-lab-width"] !== "0" ||
          r.headers()["x-lab-height"] !== "0")) errors.push("unexpected frame");
      posts.push(op === "action" ? r.postDataJSON().action : op);
    }
    return route.continue();
  });
  await require("./speech_fixture.cjs")({addInitScript: f =>
    page.addInitScript("(" + f + ")();(" + synthetic + ")();")});
  const read = () => page.evaluate(async () => (await fetch("/state", {
    headers:{"X-Lab-Token":document.querySelector('meta[name="lab-token"]').content},
  })).json());
  const field = id => page.locator("#"+id);
  const click = id => field(id).click();
  const play = () => page.evaluate(() => fixture.play(""));
  const said = text => page.waitForFunction(t => fixture.spoken.includes(t),text);
  await page.goto(url);
  await field("rtMic").waitFor();
  const initial = await read();
  assert.equal(initial.phase,"IDLE");
  assert(!await field("rtStart").isVisible());
  assert(!await field("voiceProgress").isChecked());
  assert.equal(await page.evaluate(() => fixture.calls),0);
  await click("rtProbe");
  await field("rtSource").filter({hasText:"网站已获授权"}).waitFor();
  assert(!await field("rtMic").isVisible());
  await play();
  await field("rtStatus").filter({hasText:"收到声音"}).waitFor();
  assert.equal(await page.evaluate(() => fixture.track.readyState),"ended");
  assert.equal(await field("rtDevice").locator("option").count(),2);
  await field("rtDevice").selectOption("local-only");
  await click("rtTest");
  await said("这是本机语音。");
  assert.deepEqual(posts,[]);
  assert.equal(await page.evaluate(() => fixture.calls),1);
  await click("rtMic");
  await field("rtLevel").waitFor();
  assert.equal(await page.evaluate(() => fixture.device),"local-only");
  assert(!await field("rtTest").isVisible());
  assert(await page.evaluate(() => fixture.cancelled.includes("这是本机语音。")));
  await field("rtHint").filter({hasText:"输入全为零"}).waitFor();
  assert.match(await field("rtDb").innerText(),/dBFS/);
  assert(!await field("rtSubmit").isVisible());
  assert(!await field("listen").isVisible());
  const speaking = play();
  await click("rtSubmit");
  await speaking;
  await said("可以先核对文案。");
  assert(await page.evaluate(() => fixture.peak > 0));
  assert.equal(await field("rtHeard").innerText(),"把按钮改成完成");
  assert.equal(await field("rtReply").innerText(),"可以先核对文案。");
  assert.equal((await read()).revision,initial.revision);
  assert.deepEqual(posts,["open","turn"]);

  await click("rtNote");
  await field("draft:enabled").waitFor();
  assert.equal((await read()).phase,"TRANSCRIBED");
  assert.deepEqual(posts,["open","turn","note"]);
  await field("voiceProgress").check();
  await click("draft");
  await said("需求已整理，请核对。");
  const spec = await read();
  assert.equal(spec.phase,"AWAITING_APPROVAL");
  assert.equal(spec.spec.behavior,"把按钮改成完成");
  assert.equal(spec.branch,"");
  await click("approve");
  await said("正在生成代码。");
  const working = await read();
  assert.equal(working.phase,"EXECUTING");
  assert(working.worktree);
  assert.equal(working.voice_scope,initial.voice_scope);
  assert(await field("rtStop").isVisible());

  await play();
  await said("也可以保留原来的颜色。");
  assert(await page.evaluate(() => fixture.cancelled.includes("正在生成代码。")));
  assert.equal((await read()).phase,"EXECUTING");
  await play();
  await said("任务已取消。");
  assert(await page.evaluate(() => fixture.cancelled.includes("也可以保留原来的颜色。")));
  const stopped = await read();
  assert.equal(stopped.phase,"CANCELLED");
  assert.equal(stopped.worktree,working.worktree);
  assert.equal(stopped.commit,"");
  assert.equal(posts.filter(p => p === "stop").length,1);
  assert.equal(await page.evaluate(() => fixture.spoken.filter(t => t === "正在生成代码。").length),1);

  const closed = page.waitForResponse(r => r.url() === url+"realtime/close");
  await page.evaluate(() => fixture.track.dispatchEvent(new Event("ended")));
  assert.equal((await closed).status(),200);
  await field("rtMic:enabled").waitFor();
  assert(!await field("voiceProgress").isChecked());
  assert(!await field("rtLevel").isVisible());
  assert.equal(await field("rtLevel").evaluate(el => el.value),0);
  assert.equal(await field("rtHint").textContent(),"");
  assert.equal(await field("rtDb").textContent(),"");
  assert.equal(await field("rtHeard").textContent(),"");
  assert.equal(await field("rtReply").textContent(),"");
  assert.deepEqual(await page.evaluate(() => [fixture.track.readyState,fixture.calls,
    fixture.screens,fixture.line]),["ended",2,0,null]);
  // Losing the first task closes the mic, not the independent progress preference.
  await click("discard");
  await click("reset");
  await click("rtMic");
  await field("rtLevel").waitFor();
  await play();
  await field("rtNote:enabled").waitFor();
  await click("rtNote");
  await field("draft:enabled").waitFor();
  await field("voiceProgress").check();
  const failedClose = page.waitForResponse(r => r.url() === url+"realtime/close");
  await click("draft");
  assert.equal((await failedClose).status(),200);
  assert.equal((await read()).phase,"FAILED");
  assert.equal(await page.evaluate(() => fixture.track.readyState),"ended");
  assert(await field("voiceProgress").isChecked());
  await said("本轮未完成，请检查状态。");
  assert.equal(await page.evaluate(() => fixture.spoken.filter(t => t.includes("未完成")).length),1);
  assert(!await page.evaluate(() => fixture.spoken.join("").includes("private-diagnostic")));
  await field("voiceProgress").uncheck();
  assert.equal(await page.evaluate(() => fixture.line),null);
  await click("reset");
  await page.evaluate(() => { fixture.mode = "deny"; });
  await click("rtMic");
  await field("rtStatus").filter({hasText:"未获授权"}).waitFor();
  await field("rtMic:enabled").waitFor();
  assert.deepEqual(posts.slice(-2),["open","close"]);

  // Simulate a long echo and a fresh question in the same session. A speech
  // transition must never rebuild the surrounding project panel or navigate.
  await page.evaluate(() => { fixture.mode = "play"; });
  const navigations = [];
  page.on("framenavigated", frame => navigations.push(frame.url()));
  const count = posts.length;
  await click("rtMic");
  await field("rtLevel").waitFor();
  await page.evaluate(() => { fixture.journal = document.querySelector("#events").firstChild; });
  await play();
  await said("开");
  await play();
  await field("rtVoice").filter({hasText:"回声"}).waitFor();
  assert(!await field("rtRead").isChecked());
  assert.equal(await page.evaluate(() => fixture.spoken.filter(t => t==="开").length),1);
  await click("rtRetry");
  await field("rtReply").filter({hasText:"请重新说"}).waitFor();
  await play();
  await field("rtHeard").filter({hasText:"现在什么进度"}).waitFor();
  assert.deepEqual(posts.slice(count),["open","turn","turn","turn"]);
  assert(await page.evaluate(() => fixture.journal === document.querySelector("#events").firstChild));
  assert.deepEqual(navigations,[]);
  await field("rtRead").check();
  await play();
  await field("rtReply").filter({hasText:"没有听清"}).waitFor();
  assert(!await page.evaluate(() => fixture.spoken.some(s => s.includes("没有听清"))));
  const spoken = await page.evaluate(() => fixture.spoken.length);
  await page.evaluate(() => {
    fixture.input.onmessage({data:new Float32Array(320*3001).fill(0.2)});
    fixture.input.onmessage({data:new Float32Array(320*26)});
  });
  await field("rtReply").filter({hasText:"仅保留前 60 秒"}).waitFor();
  assert.equal(await field("rtHeard").innerText(),"先停下");
  assert(!await field("rtNote").isVisible());
  assert.equal(await page.evaluate(() => fixture.spoken.length),spoken);
  await play();
  await field("rtHeard").filter({hasText:"现在什么进度"}).waitFor();
  await click("rtEnd");
  await field("rtMic:enabled").waitFor();
  assert.deepEqual(posts.slice(count),["open","turn","turn","turn","turn","turn","turn","close"]);
  assert.deepEqual(errors,[]);
  console.log("PASS microphone-only before preview, meter, gated note, spoken progress, barge-in, stop and track loss");
}

// Run the real local VAD. Only the input clock, recognition and task
// snapshots are controlled. Three loud windows start a candidate, not a turn.
async function checkStopOnset(page, url, phase) {
  page.setDefaultTimeout(8000);
  await require("./speech_fixture.cjs")({addInitScript: f =>
    page.addInitScript("(" + f + ")();(" + synthetic + ")(true);")});
  const stops = [];
  let state, turns = 0;
  await page.route(url + "state", async route => {
    if (!state) {
      const initial = await (await route.fetch()).json();
      state = {...initial, phase, iteration:phase === "EXECUTING" ? 0 : 2, actions:["stop"],
        milestone:phase === "EXECUTING" ? "preparing" : "preview",
        events:[{ms:1, message:"已批准，正在创建独立工作区。"}]};
    }
    return route.fulfill({json:state});
  });
  await page.route(url + "realtime/open", route => route.fulfill({json:{session:"fixture"}}));
  await page.route(url + "realtime/cancel", route => route.fulfill({json:{}}));
  await page.route(url + "realtime/close", route => route.fulfill({json:{}}));
  await page.route(url + "realtime/turn", route => {
    turns++;
    const events = turns === 2 ? [{heard:"还能怎么改"},{delta:"可以调整标题。"},{done:true}] : [{control:"stop"}];
    return route.fulfill({contentType:"application/x-ndjson", body:events.map(e => JSON.stringify(e)+"\n").join("")});
  });
  await page.route(url + "action", route => {
    stops.push(route.request().postDataJSON());
    state = {...state, phase:"STOPPING", revision:state.revision+1, actions:[], milestone:"stopping",
      events:[...state.events, {ms:2, message:"正在停止，等待确认进程退出。"}]};
    return route.fulfill({json:state});
  });
  await page.goto(url);
  await page.locator("#rtMic").click();
  await page.locator("#rtLevel").waitFor();
  await page.locator("#rtRead").uncheck();
  const feed = (loud, quiet = 0) => page.evaluate(([n, q]) => {
    const data = new Float32Array(320*(n+q));
    data.fill(.2, 0, 320*n);
    fixture.input.onmessage({data});
  }, [loud, quiet]);
  const advance = async () => {
    state = {...state, revision:state.revision+2};
    await page.locator("#revision").filter({hasText:"rev " + state.revision}).waitFor();
  };
  await feed(3);
  await advance();
  await feed(9, 26);
  await page.locator("#rtReply").filter({hasText:/原任务已变化|已请求停止/}).waitFor();
  assert.match(await page.locator("#rtReply").innerText(), /原任务已变化/);
  assert.equal(turns,1);
  assert.deepEqual(stops,[]);
  // Ordinary audio-only discussion can span revisions.
  await feed(6);
  await advance();
  await feed(6, 26);
  await page.locator("#rtReply").filter({hasText:"可以调整标题。"}).waitFor();
  assert.equal(await page.locator("#rtHeard").innerText(),"还能怎么改");
  // Discard a false start, then accept a fresh command on the new revision.
  await feed(3);
  await advance();
  await feed(0, 26);
  const revision = state.revision;
  await feed(12, 26);
  await page.locator("#revision").filter({hasText:"rev " + (revision+1)}).waitFor();
  assert.equal(turns,3);
  assert.deepEqual(stops,[{action:"stop",revision}]);
  await page.close();
}

async function main() {
  const server = spawn("python3",["-B","-c",fixture],{cwd:__dirname,stdio:["ignore","pipe","inherit"]});
  const exited = once(server,"exit");
  let browser;
  try {
    const [data] = await Promise.race([once(server.stdout,"data"),exited]);
    const url = String(data).trim();
    assert.match(url,/^http:\/\/127\.0\.0\.1:\d+\/$/);
    browser = await chromium.launch({channel:"chrome",headless:true,args:["--mute-audio"]});
    for (const phase of ["RUNNING_PREVIEW", "EXECUTING"]) {
      await checkStopOnset(await browser.newPage(),url,phase);
    }
    await check(await browser.newPage(),url);
  } finally {
    server.kill("SIGINT");
    await browser?.close();
    await exited;
  }
}
main().catch(error => { console.error(error); process.exitCode=1; });
