// Real Chrome, ProjectServer, Vite, API and Git. Only media, ASR and models are fixtures.
"use strict";
const assert = require("node:assert/strict");
const {execFileSync, spawn} = require("node:child_process");
const {once} = require("node:events");
const fs = require("node:fs");
const path = require("node:path");
const {chromium} = require("playwright-core");
const discover = process.argv.includes("--discover");

const fixture = String.raw`
import signal
import threading
import json, os, shutil, sys, tempfile
from pathlib import Path

import project_model
from project import ProjectLab
from project_git import Project, git
from project_server import ProjectServer
from test_project_stack import StackTests

os.defpath = str(Path(shutil.which("node")).parent) + ":" + os.defpath
discovery = "--discover" in sys.argv

def setup_root(f):
    # One root package with a real npm lock layout. Never run its dev script.
    root = Path(f.enterContext(tempfile.TemporaryDirectory())).resolve()
    f.repo = f.app = root / "shop"
    f.tasks = root / "tasks"
    f.src, f.api = "src/view.jsx", "api/index.mjs"
    for folder in ("src", "api", "node_modules/hono"):
        (f.app / folder).mkdir(parents=True)
    (f.app / ".gitignore").write_text("node_modules/\n")
    (f.app / "index.html").write_text('<script type="module" src="/src/view.jsx"></script>')
    (f.app / "dev.mjs").write_text("throw Error('do not run the project script')")
    dependencies = {"hono": "5.0.6"}
    f.manifest = {"name": "shop", "scripts": {"dev": "node dev.mjs"}, "dependencies": dependencies}
    packages = {"": f.manifest, "node_modules/hono": {"version": dependencies["hono"]}}
    f.lock = {"lockfileVersion": 3, "packages": packages}
    locked = json.loads(Path("vite/package-lock.json").read_text())["packages"]
    for name in ("react", "react-dom", "vite"):
        key = "node_modules/" + name
        packages[key] = locked[key]
        dependencies[name] = locked[key]["version"]
        shutil.copytree(Path("vite") / key, f.app / key)
    # Minimal test double for Hono. The API still executes in the real worker.
    module = f.app / "node_modules/hono"
    (module / "package.json").write_text(json.dumps({
        "name": "hono", "version": dependencies["hono"], "type": "module", "exports": "./index.js",
    }))
    (module / "index.js").write_text("""
      export class Hono {
        handlers = new Map()
        get(path, handler) { this.handlers.set("GET " + path, handler) }
        post(path, handler) { this.handlers.set("POST " + path, handler) }
        fetch(request) {
          const handler = this.handlers.get(request.method + " " + new URL(request.url).pathname)
          return handler({json: data => Response.json(data)})
        }
      }
    """)
    (f.app / f.api).write_text("""
      import {Hono} from "hono"
      const app = new Hono()
      app.get("/api/limit", c => c.json({limit:1}))
      app.post("/api/limit", c => c.json({ok:true}))
      export default app
    """)
    git(f.repo, "init", "--template=", "-b", "main")

f = StackTests()
try:
    if discovery:
        setup_root(f)
    else:
        f.setUp()
        (f.repo / f.api).write_text("export default () => Response.json({limit:1})")
    (f.app / "vite.config.mjs").write_text("export default {}")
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
    if discovery:
        from stack_discovery import discover
        project = Project(f.repo, f.tasks, web=True, dynamic=True)
        discover(project)
    else:
        project = f.project(joint=True)
    lab = ProjectLab(project, realtime="local")
    f.addCleanup(lab.close)
    lab.hands_free = True

    def model(*args, **kwargs):
        raise AssertionError("unexpected manual draft or dialogue")

    def clarify(notes, previous, scope, turn):
        assert set(scope.splitlines()) == {f.src, f.api}
        if discovery and notes == ["改成十四个字符"]:
            assert previous["behavior"] == "最多十二个字符" and lab.iteration == 1
            return dict(previous, behavior="最多十四个字符"), "已订正上限。", None
        assert not f.tasks.exists()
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
        assert not data["spec"]["question"]
        if discovery and lab.iteration == 1:
            assert data["spec"]["behavior"] == "最多十四个字符"
            old, new = "12", "14"
        else:
            assert data["spec"]["behavior"] == "最多十二个字符"
            old, new = "1", "12"
        return dict(changes=[
            dict(file=f.src, edits=[dict(old="maxLength={" + old + "}", new="maxLength={" + new + "}")]),
            dict(file=f.api, edits=[dict(old="limit:" + old, new="limit:" + new)]),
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
  let preview = "", dropped = false, receipt = null;
  // Sample transient states while Playwright is holding each request.
  const step = req => p.evaluate(method => {
    const panel = document.getElementById("delivery");
    return [method, panel.hidden ? "hidden" : panel.dataset.state];
  }, req.method());
  p.on("pageerror", error => errors.push(error.message));
  await p.route("**/*", async route => {
    const req = route.request();
    if (req.url().startsWith(url)) {
      if (receipt && req.url() === url + "state") {
        // Fail the first reconciliation read too. The operator must be able
        // to recheck the same task without producing a second write.
        receipt.push(await step(req));
        if (receipt.length === 2 && dropped) return route.abort();
      }
      if (req.url() === url + "action") actions.push(req.postDataJSON().action);
      if (req.url() === url + "realtime/confirm") {
        const {action} = req.postDataJSON();
        confirmations.push(action);
        if (action === "commit") receipt = [await step(req)];
        if (discover && action === "commit") {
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
    window.spoken = [];
    Object.defineProperty(window, "speechSynthesis", {value:{
      getVoices: () => [{lang:"zh-CN",localService:true}],
      speak(line) {
        window.readWithMicPaused = !fixture.track.enabled;
        window.spoken.push([line.text,window.readWithMicPaused]);
        line.onstart();
        if (window.hangNext) { window.hangNext = false; return; }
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
  const delivery = status => p.locator('#delivery[data-state="' + status + '"]').waitFor();
  async function jump(button, target, keyboard) {
    if (keyboard) await el(button).press("Enter");
    else await el(button).click();
    await p.waitForFunction(id => {
      const node = document.getElementById(id);
      const {left,width,top} = node.getBoundingClientRect();
      return document.activeElement === node && top >= 0 && top+12 < innerHeight &&
        node.contains(document.elementFromPoint(left + width/2, top+12));
    }, target);
  }
  const state = () => p.evaluate(async () => (await fetch("/state", {
    headers:{"X-Lab-Token":document.querySelector('meta[name="lab-token"]').content},
  })).json());
  const say = async (text, notes = true) => {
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
    assert.equal(headers["x-lab-notes"], notes ? "1" : undefined);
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
    const count = await p.evaluate(() => spoken.length);
    const {headers,events} = await say(text);
    assert.equal(headers["x-lab-voice"], "1");
    assert.equal(events.length, 1);
    assert.equal(events[0].control, "challenge");
    assert.equal(events[0].action, action);
    assert(!("heard" in events[0]));
    await see("rtChallenge",text);
    const [digits] = (await el("rtChallenge").innerText()).match(/\d{4}/);
    assert(digits === events[0].code);
    if (discover && await el("rtRead").isChecked()) {
      assert.deepEqual(await p.evaluate(() => spoken.at(-1)),["请看屏幕，稍后复述。",true]);
      await p.waitForFunction(() => fixture.track.enabled);
      await see("rtVoiceAction","下一句复述完整口令");
      assert(!await el("rtReplay").isVisible());
      assert((await el("rtChallenge").innerText()).includes(digits));
    } else assert.equal(await p.evaluate(() => spoken.length),count);
    return digits;
  };
  async function authorize(action, text, duringChallenge) {
    const before = await state();
    const digits = await challenge(action, text);
    if (duringChallenge) await duringChallenge();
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
    if (discover && action === "commit") {
      assert(!res && dropped);
    } else {
      assert.equal(res.status(), 200);
      const snapshot = await res.json();
      assert(!JSON.stringify(snapshot).includes(data.proof));
      if (action === "commit") assert.equal(snapshot.phase,"COMMITTED");
      if (discover) {
        const expected = action === "approve" ? "已开始编码。" : "正在准备预览。";
        await p.waitForFunction(s => spoken.at(-1)[0] === s,expected);
        assert.deepEqual(await p.evaluate(() => spoken.at(-1)),[expected,true]);
        await p.waitForFunction(() => fixture.track.enabled);
      }
    }
  }

  await el("rtHandsFree").waitFor();
  assert.equal(await el("rtHandsFree").isChecked(),false);
  const start = await state();
  assert.equal(start.phase,"IDLE");
  assert.equal(await el("delivery").count(),1,"missing persistent delivery status");
  assert(!await el("previewJump").isVisible());
  assert.deepEqual(start.selected,[]);
  const files = ["api/index.mjs","src/view.jsx"].map(file => discover ? file : "apps/shop/" + file);
  const routeRow = method => p.locator("#routeList li").filter({hasText:method + " /api/limit"});
  let getIndex;
  if (discover) {
    assert.equal(start.vite,".");
    assert.equal(start.api_entry,files[0]);
    await see("discovery","api/index.mjs");
    const {routes,startup,observed} = start.discovery;
    assert(startup.length);
    assert.deepEqual(observed,[]);
    assert.equal(routes.length,2);
    getIndex = routes.findIndex(r => r.method === "GET" && r.path === "/api/limit");
    assert(getIndex >= 0);
    assert.deepEqual(routes[getIndex].callers,[{file:files[1],page:"/"}]);
    assert.deepEqual(routes.find(r => r.method === "POST" && r.path === "/api/limit").callers,[]);
    await routeRow("GET").filter({hasText:files[1]}).waitFor();
    await routeRow("POST").filter({hasText:"未观测"}).waitFor();
  } else {
    assert(!("discovery" in start));
    assert(!await el("discovery").isVisible());
  }
  const git = (...args) => execFileSync("git", ["--no-optional-locks","-C",start.repo,...args], {encoding:"utf8"}).trim();
  await el("rtHandsFree").check();
  if (discover) await el("rtSpeaker").check();
  await el("rtMic").click();
  await el("rtLevel").waitFor();
  await say("给创建订单加个长度限制");
  await see("question","订单最多几个字符");
  await see("location","view.jsx");
  const pending = await state();
  assert.deepEqual(pending.selected.sort(),files);
  assert.equal(pending.voice_scope,start.voice_scope);
  assert(!pending.actions.includes("approve"));
  if (discover) {
    assert.equal(await p.evaluate(() => window.readWithMicPaused),true);
    await p.waitForFunction(() => fixture.track.enabled);
    await el("rtSpeaker").uncheck();
    assert.deepEqual(confirmations,[]);
    assert.equal((await state()).revision,pending.revision);
  }
  await see("rtVoiceAction","请先回答追问");
  await ignored("核对");
  await see("rtReply","追问");
  await ignored("确认编码");
  await see("rtReply","追问");
  assert.equal((await state()).revision,pending.revision);
  await say("十二个字符");
  await see("spec","最多十二个字符");
  await p.waitForFunction(() => window.reading);
  assert.equal(await p.evaluate(() => window.readWithMicPaused),false);
  const overlap = await ignored("确认编码");
  assert.equal(overlap["x-lab-voice"], undefined);
  if (discover) {
    const reviewed = await state();
    await el("rtEnd").click();
    await el("rtMic:enabled").waitFor();
    assert(!await el("rtHandsFree").isChecked());
    await see("rtMic","无语音确认");
    await see("rtConsent","上次语音授权不会沿用");
    await el("rtMic").click();
    await see("rtVoiceAction","普通对话");
    assert.equal(await el("rtApproval").evaluate(node => getComputedStyle(node).position),"static");
    await see("rtModel","未开启语音确认");
    await p.evaluate(() => { window.readWithMicPaused = null; });
    const chat = await say("确认编码", false);
    assert.equal(chat.headers["x-lab-voice"], undefined);
    assert.deepEqual(chat.events,[{control:"ignored"}]);
    await see("rtReply","本次允许语音确认");
    await ready();
    assert.equal(await p.evaluate(() => window.readWithMicPaused),null);
    assert(!await el("rtReplay").isVisible());
    assert(!await el("rtChallenge").isVisible());
    assert.equal((await state()).revision,reviewed.revision);
    assert.deepEqual((await state()).spec,reviewed.spec);
    assert.deepEqual(confirmations,[]);
    await el("rtEnd").click();
    await el("rtMic:enabled").waitFor();
    await el("rtHandsFree").check();
    await see("rtMic","允许语音确认");
    await el("rtMic").click();
    await see("rtVoiceAction","语音确认 · rev");
    assert.equal(await el("rtApproval").evaluate(node => getComputedStyle(node).position),"sticky");
    await see("rtModel","语音确认已开启");
    await el("rtSpeaker").check();
    await el("rtRead").uncheck();
  }
  await see("rtVoiceAction","确认编码");
  for (const word of ["核对了","确认确认","喝对了","对了"]) {
    await ignored(word);
    await see("rtReply","确认编码");
    assert.equal((await state()).revision,pending.revision+2);
  }
  const code = await challenge("approve","确认编码");
  const wrong = await ignored("确认编码" + ((Number(code[0])+1)%10) + code.slice(1));
  assert.equal(wrong["x-lab-voice"],"1");
  assert.doesNotMatch(await el("rtReply").innerText(),/复述/);
  await ignored("确认编码" + code); // A wrong response has already spent this challenge.
  assert.deepEqual(confirmations,[]);
  const before = await state();
  assert.equal(before.revision,pending.revision + 2);
  assert.equal(before.worktree,"");
  assert.equal(git("branch","--format=%(refname:short)"),"main");

  if (discover) {
    await el("rtRead").check();
    await p.evaluate(() => { window.hangNext = true; });
  }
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
  const live = p.frameLocator("#live");
  let frame;
  async function runAndInteract(limit) {
    assert(!await el("previewJump").isVisible());
    await el("rtEnd").focus();
    await Promise.all([
      authorize("run","确认运行"),
      p.waitForFunction(() => document.getElementById("delivery").dataset.state === "preparing" &&
        !document.getElementById("previewJump").getClientRects().length),
    ]);
    await delivery("ready");
    await live.locator('input[maxlength="' + limit + '"]').waitFor();
    const initial = await state();
    assert.equal(initial.dev_url,preview);
    assert.equal(initial.phase,"PREVIEW_ALIGN");
    assert.equal(await p.evaluate(() => document.activeElement.id),"rtEnd");
    await see("previewJump",new RegExp("查看第\\s*" + initial.iteration + "\\s*版"));
    frame ??= await el("live").elementHandle();
    await jump("previewJump","outcome",initial.iteration === 1);
    assert(await frame.evaluate(node => node === document.getElementById("live")));
    if (discover) {
      assert.deepEqual(initial.discovery.observed,[]);
      await routeRow("GET").filter({hasText:"未观测"}).waitFor();
    }
    const [response] = await Promise.all([
      p.waitForResponse(preview + "api/limit"),
      live.getByRole("button",{name:"创建订单"}).click(),
    ]);
    assert.equal(response.status(),200);
    assert.equal(response.request().method(),"GET");
    assert.deepEqual(await response.json(),{limit});
    await live.locator("output").filter({hasText:String(limit)}).waitFor();
    if (discover) {
      await routeRow("GET").filter({hasText:"HTTP 200"}).waitFor();
      await routeRow("POST").filter({hasText:"未观测"}).waitFor();
      const result = await state();
      assert.deepEqual(result.discovery.observed,[{route:getIndex,status:200}]);
      assert.equal(result.revision,initial.revision);
    }
    return initial;
  }
  if (discover) await p.setViewportSize({width:390,height:844});
  let running = await runAndInteract(12);
  if (discover) {
    await say("改成十四个字符");
    await see("spec","最多十四个字符");
    assert(!(await state()).actions.includes("commit"));
    await authorize("approve","确认编码");
    await see("apiSource","limit:14");
    await see("candidateDiff","maxLength={14}");
    const waiting = await state();
    assert.equal(waiting.phase,"AWAITING_RUN");
    assert.equal(await live.getByRole("textbox").getAttribute("maxlength"),"12");
    const updated = await runAndInteract(14);
    assert.equal(updated.iteration,2);
    assert.equal(updated.worktree,running.worktree);
    assert.equal(updated.branch,running.branch);
    running = updated;
  }
  assert.equal(git("rev-parse",running.branch),start.base);
  async function rootFetch() {
    // A root-relative request must stay inside the preview prefix. It must
    // neither leak its query into discovery nor invalidate a pending challenge.
    const before = (await state()).discovery;
    const resource = "/api/limit?unused=private";
    const [response, body] = await Promise.all([
      p.waitForResponse(preview + resource.slice(1)),
      live.locator("body").evaluate(async (_, path) => (await fetch(path)).json(), resource),
    ]);
    assert.equal(response.request().method(),"GET");
    assert.equal(response.status(),200);
    assert.deepEqual(body,{limit:14});
    assert.deepEqual((await state()).discovery,before);
  }
  await authorize("commit","确认提交", discover ? rootFetch : undefined);
  const expected = [["POST","sending"],["GET","checking"]];
  if (discover) {
    await delivery("unknown");
    assert.deepEqual(receipt,expected);
    assert(!await el("sha").isVisible());
    assert(!await el("commit").isVisible() || await el("commit").isDisabled());
    assert(!await el("previewJump").isVisible());
    assert(!(await el("delivery").innerText()).includes("已提交到本地任务分支"));
    assert.equal(await p.evaluate(() => fixture.track.readyState),"ended");
    expected.push(["GET","checking"]);
    await el("receiptCheck").click();
  }
  await delivery("committed");
  assert.deepEqual(receipt,expected);
  receipt = null;
  const final = await state();
  assert.equal(final.phase,"COMMITTED");
  assert.equal(git("rev-parse",running.branch),final.commit);
  assert.equal(git("show","-s","--format=%P",final.commit), start.base);
  assert.equal(git("diff","--name-only",start.base,final.commit),files.join("\n"));
  assert.equal(git("diff",start.base,final.commit),running.diff.trimEnd());
  assert.equal(git("rev-parse","HEAD"),start.base);
  assert.equal(git("status","--porcelain"),"");
  if (discover) assert.deepEqual(final.discovery.observed,[]);
  async function checkResult() {
    await delivery("committed");
    const status = await el("delivery").innerText();
    for (const label of ["已提交到本地任务分支",final.branch,final.commit.slice(0,10),"预览与收音已结束"]) {
      assert(status.includes(label),label);
    }
    assert(!status.includes(running.worktree));
    assert.equal(await el("sha").innerText(),final.commit);
    assert.equal(await el("live").count(),0);
    assert(!await el("previewJump").isVisible());
    assert(!await el("commit").isVisible());
  }
  await checkResult();
  await jump("diffJump","changes",discover);
  if (discover) {
    const cues = await p.evaluate(() => spoken.map(([text]) => text));
    assert.equal(cues.filter(line => line === "请看屏幕，稍后复述。").length,5);
    assert(!cues.some(line => /确认|提交|[0-9]/.test(line)));
    assert.equal(cues.at(-1),"请看屏幕，稍后复述。");
  }
  assert.equal(await p.evaluate(() => fixture.track.readyState),"ended");
  await p.reload();
  await checkResult();
  assert.deepEqual(await p.evaluate(() => [fixture.calls,spoken.length]),[0,0]);
  assert.deepEqual(actions,discover ? ["locate","clarify","clarify"] : ["locate","clarify"]);
  assert.deepEqual(confirmations,discover ? ["approve","run","approve","run","commit"] : ["approve","run","commit"]);
  assert.deepEqual(errors,[]);
}

(async () => {
  const args = ["-B","-c",fixture];
  if (discover) args.push("--discover");
  const server = spawn("python3",args,{cwd:__dirname,stdio:["pipe","pipe","inherit"]});
  const exited = once(server,"exit");
  let browser;
  try {
    const [data] = await Promise.race([once(server.stdout,"data"),exited]);
    const url = String(data).trim();
    assert.match(url,/^http:\/\/127\.0\.0\.1:\d+\/$/);
    browser = await chromium.launch({channel:"chrome",headless:true,args:["--mute-audio"]});
    await check(await browser.newPage(),url,server.stdin);
    if (discover) console.log("PASS discovered project, GET/POST evidence, voice revision and observation reset");
    console.log("PASS hands-free location, clarification, echo and wrong-code rejection, candidate, API, preview and Diff navigation");
    console.log("PASS voice commit, read-only verification and reload" + (discover ? " after lost receipt and failed GET" : ""));
  } finally {
    server.stdin.end();
    server.kill("SIGINT");
    await browser?.close();
    const [code] = await exited;
    assert.equal(code, 0, "fixture failed during shutdown");
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
