// Real loopback, fake audio and models. No permission prompts or paid calls.
"use strict";
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const {once} = require("node:events");
const {chromium} = require("playwright-core");

const fixture = String.raw`
from project import ProjectLab
from project_server import ProjectServer
from test_vite_flow import APP, ViteFlowTests

f = ViteFlowTests()
try:
    f.setUp()
    f.lab = ProjectLab(f.project, realtime="local")
    f.addCleanup(f.lab.close)
    f.act("select", file=APP)
    def create():
        pieces = iter(["先停下", "先停下这几个字"])
        return lambda pcm: next(pieces, "先停下这几个字只是示例")
    def model(turn, **data):
        assert data["image"] is None
        yield "只作讨论"
    with ProjectServer(f.lab, lambda pcm: "不要停止任务", model, captions=create) as server:
        print(server.origin + "/", flush=True)
        server.serve_forever()
except KeyboardInterrupt:
    pass
finally:
    f.doCleanups()
`;

async function test(p, url) {
  const posts = [], errors = [];
  let broken = false;
  p.setDefaultTimeout(10000);
  p.on("pageerror", err => errors.push(err.message));
  await p.route("**/*", route => {
    const req = route.request();
    if (!req.url().startsWith(url)) {
      errors.push("unexpected origin");
      return route.abort();
    }
    if (req.method() === "POST") {
      const op = req.url().split("/").pop();
      posts.push(op);
      if (op === "caption" && broken) return route.abort();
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
  const see = (id, hasText) => field(id).filter({hasText}).waitFor();
  const play = count => p.evaluate(n => {
    window.input.onmessage({data:new Float32Array(320*n).fill(.18)});
  },count);
  await p.evaluate(() => { fixture.mode="play"; });
  await field("rtPause").selectOption("0");
  await click("rtMic");
  await field("rtLevel").waitFor();
  await play(15);
  await see("rtCaption","先停下");
  await play(15);
  await see("rtCaption","这几个字");
  assert(!posts.some(op => ["turn","action"].includes(op)));
  await click("rtSubmit");
  await see("rtReply","只作讨论");
  assert.equal(await field("rtHeard").textContent(),"不要停止任务");
  assert.equal(await field("rtCaption").textContent(),"");
  assert.equal(posts.filter(x=>x==="turn").length,1);
  await click("rtRetry");
  broken = true;
  await play(20);
  await see("rtCaptionLabel","暂停");
  await click("rtSubmit");
  await see("rtReply","只作讨论");
  assert.equal(posts.filter(x=>x==="turn").length,2);
  await click("rtRetry");
  broken = false;
  await play(15);
  await see("rtCaption","先停下");
  await click("rtRetry");
  assert.equal(await field("rtCaption").textContent(),"");
  await click("rtEnd");
  await field("rtMic:enabled").waitFor();
  assert(!posts.includes("action"));
  assert.deepEqual(errors,[]);
  console.log("PASS incremental captions, manual finish, no partial control, ASR recovery, retry");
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
    await exited;
  }
})().catch(err => { console.error(err); process.exitCode=1; });
