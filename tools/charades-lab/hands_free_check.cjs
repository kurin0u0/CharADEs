// Real Chrome, ProjectServer, Vite, API and Git. Only media, ASR and models are fixtures.
"use strict";
const assert = require("node:assert/strict");
const {execFileSync, spawn} = require("node:child_process");
const {once} = require("node:events");
const fs = require("node:fs");
const path = require("node:path");
const {chromium} = require("playwright-core");

const fixture = String.raw`
import signal
import threading
import json, os, shutil, sys
from pathlib import Path

import project_model
from project import ProjectLab
from project_server import ProjectServer
from test_project_stack import StackTests

os.defpath = str(Path(shutil.which("node")).parent) + ":" + os.defpath
f = StackTests()
try:
    f.setUp()
    (f.app / "vite.config.mjs").write_text("export default {}")
    (f.repo / f.api).write_text("export default () => Response.json({limit:1})")
    (f.app / "src/archive.jsx").write_text("export default function Archive(){return <p>归档</p>}")
    (f.repo / f.src).write_text("""
      import React, {useState} from "react"
      import {createRoot} from "react-dom/client"
      function Order() {
        const [limit,setLimit] = useState(null)
        async function check() {
          const r = await fetch(import.meta.env.BASE_URL + "api/limit", {credentials:"omit"})
          setLimit((await r.json()).limit)
        }
        return <><input maxLength={1}/><button onClick={check}>创建订单</button><output>{limit}</output></>
      }
      createRoot(document.body).render(<Order />)
    """)
    f.seed()
    lab = ProjectLab(f.project(joint=True), realtime="local")
    f.addCleanup(lab.close)
    lab.hands_free = True

    def model(*args, **kwargs):
        raise AssertionError("unexpected manual draft or dialogue")

    def clarify(notes, previous, scope, turn):
        assert set(scope.splitlines()) == {f.src, f.api} and not f.tasks.exists()
        question = "订单最多几个字符？"
        if not previous:
            assert notes == ["给创建订单加个长度限制"]
            card = dict(scope=scope, goal=notes[0], behavior="", non_goals="不改布局",
                        acceptance="", question=question)
            return card, question, None
        assert previous["question"] == question and notes == ["十二个字符"]
        return dict(previous, behavior="最多十二个字符", acceptance="显示上限", question=""), "上限已更新。", None

    def query(prompt, schema, cancel):
        assert schema == project_model.CHANGES_SCHEMA
        data = json.loads(prompt.splitlines()[-1])
        assert set(data["source"]) == {f.src, f.api}
        assert data["spec"]["behavior"] == "最多十二个字符" and not data["spec"]["question"]
        return dict(changes=[
            dict(file=f.src, edits=[dict(old="maxLength={1}", new="maxLength={12}")]),
            dict(file=f.api, edits=[dict(old="limit:1", new="limit:12")]),
        ]), None

    model.draft = model
    model.clarify = clarify
    project_model.query = query
    # Only the simulated decoder reads this private pipe. The browser must
    # send PCM and read a fresh random challenge from the page for each gate.
    with ProjectServer(lab, lambda pcm: sys.stdin.readline().strip(), model,
                       captions=lambda: lambda pcm: "确认提交") as server:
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

async function check(p, url, decoder) {
  p.setDefaultTimeout(15000);
  const actions = [], confirmations = [], errors = [];
  let preview = "", dropped = false;
  p.on("pageerror", error => errors.push(error.message));
  await p.route("**/*", async route => {
    const req = route.request();
    if (req.url().startsWith(url)) {
      if (req.url() === url + "action") actions.push(req.postDataJSON().action);
      if (req.url() === url + "realtime/confirm") {
        const {action} = req.postDataJSON();
        confirmations.push(action);
        if (action === "commit") {
          // Lose the receipt after Git succeeds. Recovery must read /state,
          // never repeat the action or fall back to the button endpoint.
          const res = await route.fetch({maxRedirects:0});
          dropped = res.ok() && (await res.json()).phase === "COMMITTED";
          await res.dispose();
          return route.abort();
        }
      }
      return route.continue();
    }
    if (!preview && req.isNavigationRequest() && /^http:\/\/127\.0\.0\.1:\d+\/[a-f0-9]{32}\/$/.test(req.url())) {
      preview = req.url();
    }
    if (preview && req.url().startsWith(preview) && !req.headers()["x-lab-token"]) return route.continue();
    errors.push("unexpected request outside controller or preview");
    return route.abort();
  });
  await require("./speech_fixture.cjs")(p);
  await p.addInitScript(() => {
    window.AudioWorkletNode = class extends AudioWorkletNode {
      constructor(...args) { super(...args); window.input = this.port; }
    };
    window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
    Object.defineProperty(window, "speechSynthesis", {value:{
      getVoices: () => [{lang:"zh-CN",localService:true}],
      speak(line) {
        line.onstart();
        // The completed card is still being read when the first command arrives.
        if (line.text === "上限已更新。") window.reading = true;
        else line.onend();
      },
      cancel() { window.reading = false; },
    }});
  });
  await p.goto(url);
  await p.evaluate(() => { fixture.mode = "play"; });
  const el = id => p.locator("#" + id);
  const see = (id, hasText) => el(id).filter({hasText}).waitFor();
  const state = () => p.evaluate(async () => (await fetch("/state", {
    headers:{"X-Lab-Token":document.querySelector('meta[name="lab-token"]').content},
  })).json());
  const say = async text => {
    const count = confirmations.length;
    decoder.write(text + "\n");
    await p.evaluate(() => window.input.onmessage({data:new Float32Array(320*17).fill(.18)}));
    await see("rtCaption","确认提交");
    assert.equal(confirmations.length, count);
    const [res] = await Promise.all([
      p.waitForResponse(url + "realtime/turn"),
      p.evaluate(() => window.input.onmessage({data:new Float32Array(320*125)})),
    ]);
    assert.equal(res.status(), 200);
    const headers = res.request().headers();
    assert.equal(headers["x-lab-notes"], "1");
    return {headers, events:(await res.text()).trim().split("\n").map(line => JSON.parse(line))};
  };
  const ready = () => p.locator('#rtPanel[data-status="ready"]').waitFor();
  async function ignored(text) {
    const {events,headers} = await say(text);
    assert.equal(events.length,1);
    assert.equal(events[0].control,"ignored");
    assert(!("heard" in events[0] || "proof" in events[0] || "code" in events[0]));
    await ready();
    assert(!await el("rtChallenge").isVisible());
    return headers;
  }
  const challenge = async (action, text) => {
    await see("rtVoiceAction", text);
    const {headers,events} = await say(text);
    assert.equal(headers["x-lab-voice"], "1");
    assert.equal(events.length, 1);
    assert.equal(events[0].control, "challenge");
    assert.equal(events[0].action, action);
    assert(!("heard" in events[0]));
    await see("rtChallenge",text);
    const [digits] = (await el("rtChallenge").innerText()).match(/\d{4}/);
    assert(digits === events[0].code);
    return digits;
  };
  async function authorize(action, text) {
    const before = await state();
    const digits = await challenge(action, text);
    assert.equal((await state()).revision, before.revision);
    const [req,{headers,events}] = await Promise.all([
      p.waitForRequest(url + "realtime/confirm"),
      say(text + digits.replace(/\d/g, d => "零一二三四五六七八九"[d])),
    ]);
    assert.equal(headers["x-lab-voice"],"1");
    assert.equal(events.length, 1);
    assert.equal(events[0].control, "confirmed");
    assert.equal(events[0].action,action);
    assert(!("heard" in events[0]));
    const data = req.postDataJSON();
    assert.equal(data.action, action);
    assert.equal(data.turn, Number(headers["x-lab-turn"]));
    assert.equal(data.revision, before.revision);
    assert(data.proof && data.proof === events[0].proof);
    const res = await req.response();
    if (action === "commit") {
      assert(!res && dropped);
    } else {
      assert.equal(res.status(), 200);
      assert(!JSON.stringify(await res.json()).includes(data.proof));
    }
  }

  await el("rtHandsFree").waitFor();
  assert.equal(await el("rtHandsFree").isChecked(),false);
  const start = await state();
  assert.equal(start.phase,"IDLE");
  assert.deepEqual(start.selected,[]);
  const git = (...args) => execFileSync("git", ["--no-optional-locks","-C",start.repo,...args], {encoding:"utf8"}).trim();
  await el("rtHandsFree").check();
  await el("rtMic").click();
  await el("rtLevel").waitFor();
  await say("给创建订单加个长度限制");
  await see("question","订单最多几个字符");
  await see("location","view.jsx");
  const pending = await state();
  const files = ["apps/shop/api/index.mjs","apps/shop/src/view.jsx"];
  assert.deepEqual(pending.selected.sort(),files);
  assert.equal(pending.voice_scope,start.voice_scope);
  assert(!pending.actions.includes("approve"));
  await say("十二个字符");
  await see("spec","最多十二个字符");
  await p.waitForFunction(() => window.reading);
  const overlap = await ignored("确认编码");
  assert.equal(overlap["x-lab-voice"], undefined);
  const code = await challenge("approve","确认编码");
  const wrong = await ignored("确认编码" + ((Number(code[0])+1)%10) + code.slice(1));
  assert.equal(wrong["x-lab-voice"],"1");
  await ignored("确认编码" + code); // A wrong response has already spent this challenge.
  assert.deepEqual(confirmations,[]);
  const before = await state();
  assert.equal(before.revision,pending.revision + 2);
  assert.equal(before.worktree,"");
  assert.equal(git("branch","--format=%(refname:short)"),"main");

  await authorize("approve","确认编码");
  await see("apiSource","limit:12");
  await see("candidateDiff","maxLength={12}");
  const candidate = await state();
  assert.equal(candidate.phase,"AWAITING_RUN");
  assert.equal(candidate.dev_url,"");
  assert.equal(await el("apiSource").textContent(),candidate.candidate.source);
  for (const file of files) {
    assert(fs.readFileSync(path.join(candidate.worktree,file)).equals(fs.readFileSync(path.join(start.repo,file))));
  }
  await authorize("run","确认运行");
  const live = p.frameLocator("#live");
  await live.getByRole("button",{name:"创建订单"}).click();
  await live.locator("output").filter({hasText:"12"}).waitFor();
  assert.equal(await live.getByRole("textbox").getAttribute("maxlength"),"12");
  const running = await state();
  assert.equal(running.dev_url,preview);
  assert.equal(running.phase,"PREVIEW_ALIGN");
  assert.equal(git("rev-parse",running.branch),start.base);
  await authorize("commit","确认提交");
  await el("sha").waitFor();
  const final = await state();
  assert.equal(final.phase,"COMMITTED");
  assert.equal(git("rev-parse",running.branch),final.commit);
  assert.equal(git("show","-s","--format=%P",final.commit), start.base);
  assert.equal(git("diff","--name-only",start.base,final.commit),files.join("\n"));
  assert.equal(git("diff",start.base,final.commit),running.diff.trimEnd());
  assert.equal(git("rev-parse","HEAD"),start.base);
  assert.equal(git("status","--porcelain"),"");
  assert.deepEqual(actions,["locate","clarify"]);
  assert.deepEqual(confirmations,["approve","run","commit"]);
  assert.deepEqual(errors,[]);
  assert.equal(await p.evaluate(() => fixture.track.readyState),"ended");
}

(async () => {
  const server = spawn("python3",["-B","-c",fixture],{cwd:__dirname,stdio:["pipe","pipe","inherit"]});
  const exited = once(server,"exit");
  let browser;
  try {
    const [data] = await Promise.race([once(server.stdout,"data"),exited]);
    const url = String(data).trim();
    assert.match(url,/^http:\/\/127\.0\.0\.1:\d+\/$/);
    browser = await chromium.launch({channel:"chrome",headless:true,args:["--mute-audio"]});
    await check(await browser.newPage(),url,server.stdin);
    console.log("PASS hands-free location, clarification, echo and wrong-code rejection, candidate, API and lost commit receipt");
  } finally {
    server.stdin.end();
    server.kill("SIGINT");
    await browser?.close();
    const [code] = await exited;
    assert.equal(code, 0, "fixture failed during shutdown");
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
