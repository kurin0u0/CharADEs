// Exercise the actual loopback protocol and UI with a synthetic mic and local model doubles.
"use strict";
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const {once} = require("node:events");
const {chromium} = require("playwright-core");

const fixture = String.raw`
import signal
import threading
from project import ProjectLab
from project_server import ProjectServer
from test_vite_flow import APP, CARD, ViteFlowTests

f = ViteFlowTests()
try:
    f.setUp()
    f.query.side_effect = AssertionError("Unexpected Codex call")
    f.lab = ProjectLab(f.project, realtime="local")
    f.addCleanup(f.lab.close)
    f.act("select", file=APP)
    phrases = iter(["清空这条记录", "把按钮改成蓝色", "去掉标题", "现在什么进度",
                    "保留按钮文字", "改成绿色", "整理一下方案", "增加提示"])
    def model(*args, **kwargs):
        raise AssertionError("Unexpected dialogue")
    def draft(turns, previous, scope, turn):
        assert scope == APP and f.lab.task is None and not f.query.called
        if previous is None:
            assert list(turns) == ["把按钮改成蓝色", "保留按钮文字"]
            color = "蓝色"
        else:
            assert list(turns) == ["改成绿色"] and previous["behavior"] == "蓝色"
            color = "绿色"
        return dict(CARD, scope=scope, behavior=color), None
    model.draft = draft
    with ProjectServer(f.lab, lambda pcm: next(phrases), model,
                       captions=lambda: lambda pcm: "整理一下方案") as server:
        print(server.origin + "/", flush=True)
        # Raising KeyboardInterrupt while ThreadingMixIn starts a request
        # thread can strand the test process in server_close().
        done = threading.Event()
        signal.signal(signal.SIGINT, lambda *_: done.set())
        server.timeout = 0.2
        while not done.is_set():
            server.handle_request()
except KeyboardInterrupt:
    pass
finally:
    f.doCleanups()
`;

async function test(p, url) {
  const actions = [], turns = [], errors = [];
  let release;
  const hold = new Promise(resolve => { release = resolve; });
  let delayed, resume;
  const captured = new Promise(resolve => { delayed = resolve; });
  const pending = new Promise(resolve => { resume = resolve; });
  p.setDefaultTimeout(10000);
  p.on("pageerror", err => errors.push(err.message));
  await p.route("**/*", async route => {
    const req = route.request();
    if (!req.url().startsWith(url)) {
      errors.push("unexpected origin");
      return route.abort();
    }
    if (req.url() === url+"realtime/turn") {
      const h = req.headers();
      turns.push([h["x-lab-notes"], h["x-lab-width"], h["x-lab-height"]]);
      if (turns.length === 2) {
        const response = await route.fetch();
        delayed();
        await pending;
        return route.fulfill({response});
      }
    }
    if (req.url() === url+"action") {
      actions.push(req.postDataJSON());
      if (actions.at(-1).action !== "local_spec") return route.abort();
      if (actions.length === 1) await hold;
    }
    return route.continue();
  });
  await require("./speech_fixture.cjs")(p);
  await p.addInitScript(() => {
    window.AudioWorkletNode = class extends AudioWorkletNode {
      constructor(...args) {
        super(...args);
        window.input = this.port;
      }
    };
    Object.defineProperty(window, "speechSynthesis", {value:{getVoices:()=>[]}});
  });
  await p.goto(url);
  const field = id => p.locator("#"+id), click = id => field(id).click();
  const rows = p.locator('#rtNotes input[type="checkbox"]');
  const utter = async () => {
    // A little silence after each sound lets the VAD rearm after manual finish.
    await p.evaluate(() => {
      const data = new Float32Array(320*24);
      data.fill(.18,0,320*15);
      window.input.onmessage({data});
    });
    await field("rtCaption").filter({hasText:"整理一下方案"}).waitFor();
    await click("rtSubmit");
  };
  const say = async expected => {
    await utter();
    await p.locator('#rtPanel[data-status="ready"]').waitFor();
    if (expected !== undefined) assert.equal(await rows.count(),expected);
  };
  const open = async () => {
    await field("rtCollect").check();
    await field("rtPause").selectOption("0");
    await click("rtMic");
    await field("rtLevel").waitFor();
    assert.equal(await rows.count(),0);
  };
  await p.evaluate(() => { fixture.mode = "play"; });
  await open();
  await say(1);
  await click("rtClear");
  assert.equal(await rows.count(),0);
  await utter();
  try {
    await captured;
    await utter(); // The microphone stays live while the previous final is in flight.
    assert.equal(turns.length,2);
  } finally { resume(); }
  await rows.nth(1).waitFor();
  assert.equal(await rows.count(),2);
  await say(2); // Spoken status command.
  await say(3);
  assert.equal(await rows.evaluateAll(nodes => nodes.every(n => n.checked)),true);
  await rows.nth(1).uncheck();
  assert.deepEqual(actions,[]); // Caption text alone cannot trigger organize.
  const sending = p.waitForRequest(url+"action");
  await click("rtOrganize");
  try {
    await sending;
    assert.equal(await p.locator("#rtOrganize:enabled:visible").count(),0);
  } finally { release(); }
  await field("spec").filter({hasText:"蓝色"}).waitFor();
  assert.equal(actions.length,1);
  await say(1);
  await field("rtOrganize:enabled").waitFor();
  await say(); // Only this final, complete control phrase may organize.
  await field("spec").filter({hasText:"绿色"}).waitFor();
  assert.equal(await rows.count(),0);
  await say(1);
  await click("rtEnd");
  await field("rtMic:enabled").waitFor();
  assert.equal(await rows.count(),0);
  assert.doesNotMatch(await field("rtNotes").textContent(),/增加提示/);
  await open();
  await click("rtEnd");
  assert.deepEqual(turns,Array(8).fill(["1","0","0"]));
  assert.equal(actions.length,2);
  assert(Number.isInteger(actions[0].revision) && actions[1].revision > actions[0].revision);
  assert.deepEqual(actions,[
    {action:"local_spec",revision:actions[0].revision,notes:["把按钮改成蓝色","保留按钮文字"]},
    {action:"local_spec",revision:actions[1].revision,notes:["改成绿色"]},
  ]);
  assert.deepEqual(errors,[]);
  console.log("PASS local notes, exclusions, controls, single draft, spoken correction and session cleanup");
}

(async () => {
  const server = spawn("python3",["-B","-c",fixture],{cwd:__dirname,stdio:["ignore","pipe","inherit"]});
  const exited = once(server,"exit");
  let browser;
  try {
    const [data] = await Promise.race([once(server.stdout,"data"),exited]);
    const url = String(data).trim();
    assert.match(url,/^http:\/\/127\.0\.0\.1:\d+\/$/);
    browser = await chromium.launch({channel:"chrome",headless:true,args:["--mute-audio"]});
    await test(await browser.newPage(),url);
  } finally {
    server.kill("SIGINT");
    await browser?.close();
    const [code] = await exited;
    assert.equal(code, 0, "fixture failed during shutdown");
  }
})().catch(err => { console.error(err); process.exitCode=1; });
