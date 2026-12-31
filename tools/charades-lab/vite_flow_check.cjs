// Real Git, ProjectServer, Vite and Chrome. Synthetic audio, ASR and model replies.
"use strict";
const assert = require("node:assert/strict");
const {spawn, execFileSync} = require("node:child_process");
const {once} = require("node:events");
const fs = require("node:fs");
const net = require("node:net");
const os = require("node:os");
const path = require("node:path");
const {chromium} = require("playwright-core");

const joint = process.argv.includes("--joint");
const stack = joint || process.argv.includes("--stack");
const api = "api/index.mjs";
const fixture = String.raw`
import json, os, shutil, sys
from pathlib import Path
import project_model
from project import ProjectLab
from project_git import Project, git
from project_server import ProjectServer
from project_vite import configure

# Include the test runner's setup-node location in this disposable process only.
os.defpath = str(Path(shutil.which("node")).parent) + ":" + os.defpath
root = Path(sys.argv[1]).resolve()
repo = root / "Checklist"
app, css = "src/App.jsx", "src/style.css"
(repo / "src").mkdir(parents=True)
for name in ["index.html", "src/main.jsx", app, css]:
    shutil.copyfile(Path("../../examples/checklist") / name, repo / name)
joint = sys.argv[2] == "--joint"
stack = joint or sys.argv[2] == "--stack"
api = "api/index.mjs"
selected = [app, css, api] if joint else [app, css]
if stack:
    # Reuse a real locked npm package from the toolchain. No network or install in the fixture.
    key = "node_modules/nanoid"
    package = json.loads(Path("vite/package-lock.json").read_text())["packages"][key]
    manifest = {"name":"local-shop", "private":True, "dependencies":{"nanoid":package["version"]}}
    lock = {"name":"local-shop", "lockfileVersion":3, "packages":{"":manifest, key:package}}
    (repo / "package.json").write_text(json.dumps(manifest))
    (repo / "package-lock.json").write_text(json.dumps(lock))
    (repo / ".gitignore").write_text("node_modules/\n")
    shutil.copytree(Path("vite") / key, repo / key)
    (repo / "vite.config.mjs").write_text("""
      import {resolve} from "node:path"
      export default {
        resolve: {alias: {"@": resolve(import.meta.dirname, "src")}},
        define: {__SHOP__: JSON.stringify("北店")},
        optimizeDeps: {include: ["nanoid"]}
      }
    """)
    (repo / "api").mkdir()
    (repo / "api/index.mjs").write_text("""
      import {nanoid} from "nanoid"
      let receipt = null
      export default async request => {
        if (new URL(request.url).pathname !== "/api/orders") return Response.json({}, {status:404})
        if (request.method === "POST") {
          const {order} = await request.json()
          receipt = {order, ticket:nanoid(6), proof:"server-only"}
        }
        return Response.json(receipt)
      }
    """)
    (repo / "src/Shop.jsx").write_text("""
      import React, {useState} from "react"
      import {nanoid} from "nanoid"
      export default function Shop() {
        const [ticket, setTicket] = useState("")
        async function buy(event) {
          event.preventDefault()
          const order = nanoid(10)
          const result = await fetch(import.meta.env.BASE_URL + "api/orders", {
            method:"POST", credentials:"omit", headers:{"Content-Type":"application/json"},
            body:JSON.stringify({order})
          })
          const receipt = await result.json()
          if (result.ok && receipt.order === order) setTicket(order + "/" + receipt.ticket)
        }
        return <aside><form onSubmit={buy}><button type="submit">{__SHOP__}下单</button></form><span id="receipt">{ticket}</span></aside>
      }
    """)
    main = repo / "src/main.jsx"
    main.write_text('import Shop from "@/Shop.jsx"\n' + main.read_text().replace("<App />", "<><App /><Shop /></>"))
git(repo, "init", "--template=", "-b", "main")
git(repo, "add", ".")
git(repo, "commit", "-m", "test: seed checklist-astra")
project = Project(repo, root / "tasks", dynamic=True)
if joint:
    configure(project, ".", stack=True, api_entry=api)
elif stack:
    configure(project, ".", stack=True)
else:
    configure(project, ".")
first, second = "把标题改成今日清单，颜色改成浅绿色", "标题加上复核二字，换成浅蓝色"
third = "只调整前端标题，保留后端数据"
if joint:
    first += "，订单返回第一版标记"
    second += "，订单返回第二版标记"
words = iter([first, second, third])

def edit(file, old, new):
    return dict(file=file, edits=[dict(old=old, new=new)])

def query(prompt, schema, cancel):
    data = json.loads(prompt.split("\n")[-1])
    assert all(value not in prompt for value in ("127.0.0.1", "dev_url", "__SHOP__"))
    assert joint or "server-only" not in prompt
    if schema == project_model.SPEC_SCHEMA:
        text = data["transcript"]
        assert data["files"] == selected and "source" not in data
        if text == second:
            prior = data["feedback"]
            assert prior["iteration"] == 1 and prior["entry"] == ""
            assert prior["spec"]["behavior"] == first
            assert "今日清单" in prior["diff"] and "lightgreen" in prior["diff"]
        elif text == third:
            assert joint and data["feedback"]["iteration"] == 2
        else:
            assert text == first and "feedback" not in data and "server-only" not in prompt
        return dict(goal="调整标题", behavior=text, non_goals="保留交互", acceptance="检查标题与样式", question=""), None
    assert schema == project_model.CHANGES_SCHEMA
    assert set(data["source"]) == set(selected)
    text = data["spec"]["behavior"]
    if text == first:
        changes = [edit(app, "试用清单", "今日清单"), edit(css, "h1 {", "h1 { color: lightgreen;")]
        if joint:
            changes.append(edit(api, "server-only", "<b>v1</b>"))
    elif text == second:
        changes = [edit(app, "今日清单", "今日清单 · 复核"), edit(css, "lightgreen", "lightblue")]
        if joint:
            changes.append(edit(api, "<b>v1</b>", "<b>v2</b>"))
    else:
        assert joint and text == third
        changes = [edit(app, "今日清单 · 复核", "最终清单")]
    return dict(changes=changes), None

project_model.query = query
lab = ProjectLab(project)
try:
    with ProjectServer(lab, lambda _: next(words)) as server:
        print(server.origin + "/", flush=True)
        server.serve_forever()
except KeyboardInterrupt:
    pass
finally:
    lab.close()
`;

// Exercise recovery in a separate page. No request here may mutate the live task.
async function checkReceipts(browser, url, preview) {
  const page = await browser.newPage({locale:"zh-CN"});
  const start = {...preview, dev_url:"", actions:["commit"]};
  const done = {...start, revision:start.revision+1, phase:"COMMITTED", commit:"a".repeat(40), actions:["reset"]};
  const failures = [], posts = [];
  let next = start, after, hang = false, reads = 0, holdRead;
  page.on("pageerror", e => failures.push(e.message));
  await page.route(url + "state", route => {
    reads++;
    if (holdRead) {
      holdRead(route);
      holdRead = null;
      return;
    }
    if (next === null) return; // client must end the wait
    return route.fulfill({json:next});
  });
  await page.route(url + "action", route => {
    posts.push(route.request().postDataJSON().action);
    next = after;
    if (!hang) return route.fulfill({json:done}); // even a plausible POST is not final
  });
  const status = name => page.locator('#delivery[data-state="' + name + '"]').waitFor({timeout:22000});
  try {
    await page.goto(url);
    await page.locator("#commit").waitFor();
    assert.equal(await page.locator("#delivery").count(),1,"missing receipt and recovery controls");
    for (const [result,expected] of [
      [start,"unknown"],
      [{...done, commit:""},"unknown"],
      [{...done, branch:"other-task"},"unknown"],
      [{...done, revision:start.revision},"unknown"],
      [{...done, phase:"FAILED", commit:"", actions:[], error:"提交结果不确定"},"failed"],
      [null,"unknown"],
    ]) {
      next = start;
      after = result;
      hang = result === null;
      await page.reload();
      const count = posts.length;
      await page.locator("#commit").click();
      await status(expected);
      assert.equal(posts.length,count+1);
      assert.equal(await page.locator("#sha").isVisible(),false);
      assert.doesNotMatch(await page.locator("#title").innerText(),/已提交/);
      assert.equal(await page.locator("#commit").isEnabled() && await page.locator("#commit").isVisible(),false);
      if (expected === "unknown") {
        const previous = reads;
        next = done;
        await page.locator("#receiptCheck").click();
        await status("committed");
        assert.equal(reads,previous+1);
        assert.equal(posts.length,count+1);
        assert.match(await page.locator("#delivery").innerText(),/aaaaaaaaaa/);
      }
    }
    // A poll started before the write must not replace the verified result.
    // An invalid address triggers polling but must not offer a jump.
    next = {...start, dev_url:"invalid"};
    after = done;
    hang = false;
    await page.reload();
    await page.locator("#commit").waitFor();
    assert(!await page.locator("#previewJump").isVisible());
    const old = await new Promise((resolve, reject) => {
      const limit = setTimeout(() => reject(Error("no preview poll")), 6000);
      holdRead = route => { clearTimeout(limit); resolve(route); };
    });
    await page.locator("#commit").click();
    await status("committed");
    const consumed = page.waitForEvent("requestfinished", req => req === old.request());
    await old.fulfill({json:start});
    await consumed;
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    assert.equal(await page.locator("#delivery").getAttribute("data-state"),"committed");
    assert.deepEqual(posts,Array(7).fill("commit"));
    assert.deepEqual(failures,[]);
  } finally {
    await page.close();
  }
}

// Lose a Stop receipt and the first read. A later task on the same server
// must not supply the missing outcome, even with a higher revision.
async function checkLostStop(browser, url, preview) {
  const page = await browser.newPage();
  const start = {...preview, iteration:2, phase:"RUNNING_PREVIEW", actions:["stop"]};
  const stopping = {...start, phase:"STOPPING", actions:[], revision:start.revision+1};
  const done = {...start, revision:start.revision+2, phase:"CANCELLED", actions:["resume","discard"]};
  const restored = {...preview, revision:start.revision+1};
  const posts = [];
  let next = start, after = null;
  await page.route(preview.dev_url, route => route.fulfill({contentType:"text/html", body:"old"}));
  await page.route(url + "state", route => next ? route.fulfill({json:next}) : route.abort());
  await page.route(url + "action", route => {
    posts.push(route.request().postDataJSON());
    next = after;
    return route.abort();
  });
  try {
    await page.goto(url);
    await page.locator("#stop").click();
    const refresh = page.locator("#refresh");
    await refresh.waitFor();
    assert(await page.locator("#stop").isDisabled());
    next = {...done, branch:"other-task"};
    await Promise.all([page.waitForResponse(url + "state"), refresh.click()]);
    await page.locator("#message").filter({hasText:"停止结果待核对"}).waitFor();
    assert(!await page.locator("#resume").isVisible());
    assert.doesNotMatch(await page.locator("#title").innerText(), /已停止执行/);
    next = stopping;
    await refresh.click();
    await page.locator("#revision").filter({hasText:"rev " + next.revision}).waitFor();
    next = done;
    await page.locator("#resume").waitFor();
    assert.equal(await page.locator("#revision").innerText(), "rev " + done.revision);
    // First GET confirms acceptance. Every subsequent read, including a
    // manual recheck, must still belong to the same task and operation.
    const invalid = [
      {...done, worktree:"other"}, {...done, voice_scope:"other"},
      {...done, revision:start.revision}, {...done, revision:done.revision+1},
      {...done, revision:stopping.revision}, restored, {...done, actions:["commit"]},
    ];
    for (const stale of invalid) {
      next = start;
      after = stopping;
      await page.reload();
      await page.locator("#stop").click();
      await page.locator("#revision").filter({hasText:"rev " + stopping.revision}).waitFor();
      next = stale;
      await refresh.waitFor({timeout:5000});
      assert.equal(await page.locator("#revision").innerText(), "rev " + stopping.revision);
      assert(!await page.locator("#resume").isVisible());
      assert(!await page.locator("#commit").isVisible());
      next = done;
      await refresh.click();
      await page.locator("#resume").waitFor();
    }
    // No launch or milestone on this page. Either adjacent version is possible.
    for (const result of [restored, {...restored, iteration:3}, done]) {
      next = start;
      after = result;
      await page.reload();
      await page.locator("#stop").click();
      await page.locator(result === done ? "#resume" : "#commit").waitFor();
    }
    next = start;
    after = {...stopping, dev_url:"", dev_pending:true};
    await page.reload();
    await page.locator("#stop").click();
    await page.locator("#revision").filter({hasText:"rev " + stopping.revision}).waitFor();
    assert.equal(await page.locator("#live").count(),0);
    next = {...done, phase:"FAILED", dev_url:"", actions:["discard"]};
    await page.locator("#discard").waitFor();
    assert(!await page.locator("#resume").isVisible());
    assert.deepEqual(posts, Array(5 + invalid.length).fill({action:"stop", revision:start.revision}));
  } finally {
    await page.close();
  }
}

// Inject contradictory GET results after losing Stop. Both loopback
// addresses are intercepted here, so a bad snapshot cannot load another app.
async function checkStopEvidence(browser, url, preview) {
  const page = await browser.newPage();
  page.setDefaultTimeout(6000);
  const old = preview.dev_url;
  const changed = old.replace(/([a-f0-9])\/$/, (_, c) => (c === "0" ? "1" : "0") + "/");
  const start = {...preview, iteration:2, phase:"RUNNING_PREVIEW", actions:["stop"], realtime:"local"};
  const failed = {...start, revision:start.revision+1, phase:"FAILED", actions:["resume","discard"]};
  const cancelled = {...failed, revision:start.revision+2, phase:"CANCELLED"};
  const posts = [], failures = [];
  let next, running, after, loads = 0, conflict = false;
  await page.route(old, route => route.fulfill({contentType:"text/html", body:"old"}));
  await page.route(changed, route => { loads++; return route.abort(); });
  await page.route(url + "state", route => route.fulfill({json:next}));
  await page.route(url + "action", route => {
    const body = route.request().postDataJSON();
    posts.push(body);
    next = body.action === "stop" ? after : running;
    if (body.action === "stop" && conflict) return route.fulfill({status:409,json:{error:"conflict"}});
    return body.action === "stop" ? route.abort() : route.fulfill({json:next});
  });
  async function probe(bad, good, launch) {
    posts.length = 0;
    next = running;
    if (launch) {
      next = {...running, revision:start.revision-1, actions:[launch],
        phase:launch === "run" ? "AWAITING_RUN" : "PREVIEW_ALIGN",
        candidate:{source:"fixture",diff:"",api_changed:true}};
    }
    after = bad;
    await page.goto(url);
    if (launch) {
      await page.locator("#" + launch).click();
      if (launch === "undo") await page.locator("#rtConfirm").click();
      // Keep the action context through a poll at the same revision.
      await page.waitForResponse(url + "state");
    }
    await page.locator("#stop").click();
    await page.waitForFunction(() => !document.querySelector("#refresh").hidden || document.querySelector("#stop").hidden);
    const refresh = page.locator("#refresh");
    if (!await refresh.isVisible()) {
      failures.push([launch || running.milestone, running.iteration, bad.phase, bad.iteration, bad.actions, conflict]);
    } else {
      assert.equal(await page.locator("#live").getAttribute("src"), old);
      assert(await page.locator("#stop").isDisabled());
      assert.equal(await page.locator("#resume, #commit, #discard, #undo").filter({visible:true}).count(),0);
      next = good;
      await refresh.click();
      await page.locator("#revision").filter({hasText:"rev " + good.revision}).waitFor();
      if (good.dev_url) {
        await page.locator(good.phase === "PREVIEW_ALIGN" ? "#commit" : "#resume").waitFor();
        assert.equal(await page.locator("#undo").isVisible(),good.actions.includes("undo"));
      } else {
        assert.equal(await page.locator("#live").count(),0);
        assert.equal(await page.locator("#discard").isVisible(),good.actions.includes("discard"));
        assert(!await page.locator("#resume").isVisible());
      }
    }
    const expected = launch ? [{action:launch, revision:start.revision-1}] : [];
    assert.deepEqual(posts, [...expected, {action:"stop", revision:start.revision}]);
  }
  try {
    for (const [action, milestone, step] of [["run","preview",1],["undo","restoring",-1]]) {
      running = {...start, milestone};
      const published = {...preview, realtime:"local", revision:start.revision+1, iteration:2+step,
        actions:step === 1 ? [...preview.actions,"undo"] : preview.actions};
      for (const result of [failed,cancelled,published]) {
        for (const dev_url of [changed,""]) await probe({...result,dev_url},result);
      }
      const reverse = {...published, iteration:2-step, actions:preview.actions};
      await probe(reverse,{...failed,dev_url:"",actions:[]});
      running = start; // No milestone. Use only this page's confirmed action.
      await probe(reverse,{...failed,dev_url:"",actions:["discard"]},action);
    }
    // A successful rollback has spent its one snapshot, even at V3 -> V2.
    for (const iteration of [2,3]) {
      running = {...start, iteration, milestone:"restoring"};
      const restored = {...preview, realtime:"local", milestone:"restored", revision:start.revision+1, iteration:iteration-1};
      for (conflict of [false,true]) await probe({...restored,actions:[...restored.actions,"undo"]},restored);
    }
    assert.deepEqual(failures,[]);
    assert.equal(loads,0);
    console.log("PASS Stop checks preview address, direction, spent rollback snapshot and safe failures");
  } finally {
    await page.close();
  }
}

async function check(page, url, repo) {
  page.setDefaultTimeout(20000);
  const git = (...args) => execFileSync("git", ["-C", repo, ...args], {encoding:"utf8"}).trim();
  const base = git("rev-parse", "HEAD");
  const errors = [], updates = [];
  page.on("pageerror", error => errors.push(error.message));
  page.on("websocket", socket => socket.on("framereceived", ({payload}) => {
    const msg = JSON.parse(payload);
    if (msg.type === "update") updates.push(...msg.updates.map(update => update.path));
  }));
  let preview = "", orders = 0;
  page.on("request", req => {
    if (req.method() === "POST" && req.url() === preview + "api/orders") orders++;
  });
  await page.context().route("**/*", route => {
    const request = route.request();
    if (request.url().startsWith(url)) return route.continue();
    if (!preview && request.isNavigationRequest() && /^http:\/\/127\.0\.0\.1:\d+\/[a-f0-9]{32}\/$/.test(request.url())) {
      preview = request.url();
    }
    if (preview && request.url().startsWith(preview) && !request.headers()["x-lab-token"]) return route.continue();
    errors.push("unexpected request outside control or preview origin");
    return route.abort();
  });
  await require("./speech_fixture.cjs")(page);
  await page.goto(url);
  await page.evaluate(() => { fixture.mode = "play"; });
  const field = id => page.locator("#" + id);
  const click = id => field(id).click();
  const read = () => page.evaluate(async () => {
    const token = document.querySelector('meta[name="lab-token"]').content;
    return (await fetch("/state", {headers:{"X-Lab-Token":token}})).json();
  });
  async function draft() {
    await click("listen");
    await field("finish").waitFor();
    await page.evaluate(() => fixture.play(""));
    await click("finish");
    await field("draft").waitFor();
    await page.evaluate(() => fixture.ctx.close());
    await click("draft");
    await field("approve").waitFor();
    assert(!await field("commit").isVisible());
  }
  const client = ["src/App.jsx", "src/style.css"];
  const selection = joint ? [...client, api] : client;
  const contents = root => selection.map(name => fs.readFileSync(path.join(root, name), "utf8"));
  const originals = contents(repo);
  for (const [i, name] of selection.entries()) {
    await field("file").selectOption(name);
    await page.locator("#selection li").nth(i).waitFor();
    if (joint && name !== api) assert(!await field("listen").isVisible());
  }
  await draft();
  const pending = await read();
  assert.equal(pending.vite, ".");
  assert.equal(pending.stack, stack ? true : undefined);
  if (joint) {
    assert.equal(pending.api_entry, api);
    assert.match(await field("approve").innerText(), /生成候选/);
    assert.match(await field("trust").innerText(), /Node API/);
  } else if (stack) {
    assert.equal(pending.api_entry, undefined);
    assert.match(await field("trust").innerText(), /Node API/);
    assert.match(await field("note").innerText(), /当前用户权限/);
    assert.match(await field("approve").innerText(), /API/);
  }
  assert(!fs.existsSync(path.join(path.dirname(repo), "tasks")));
  assert.equal(pending.dev_url, "");
  assert.equal(await field("live").count(), 0);
  assert.equal(git("branch", "--format=%(refname:short)"), "main");
  async function publish(before, previous, version, apiChanged = true) {
    await click("approve");
    let source;
    if (joint) {
      await field("run").waitFor();
      const waiting = await read();
      const card = waiting.candidate;
      assert.equal(waiting.phase, "AWAITING_RUN");
      assert.equal(waiting.diff, previous?.diff || "");
      assert.equal(waiting.dev_url, previous?.dev_url || "");
      assert.deepEqual(contents(waiting.worktree), before);
      assert.equal(await field("diff").textContent(), waiting.diff);
      assert(await field("reject").isVisible());
      assert(!await field("commit").isVisible());
      assert.match(await field("note").innerText(), /当前用户权限/);
      assert.equal(card.api_changed, apiChanged);
      assert.match(await field("impact").innerText(), apiChanged ? /重置/ : /保留/);
      assert.equal(await field("candidateDiff").textContent(), card.diff);
      assert.equal(card.diff.includes(api), apiChanged);
      assert.equal(await field("apiSource").textContent(), card.source);
      assert.equal(await field("apiSource").locator("b").count(), 0);
      source = originals.at(-1).replace("server-only", "<b>v" + version + "</b>");
      assert.equal(card.source, source);
      if (!previous) assert.equal(await field("live").count(), 0);
      else assert.equal(orders, previous.iteration);
      await click("run");
    }
    await field("commit").waitFor();
    const result = await read();
    if (joint) {
      assert(!await field("candidate").isVisible());
      assert.equal(await field("apiSource").textContent(), "");
      assert.equal(contents(result.worktree).at(-1), source);
      assert.deepEqual(contents(repo), originals);
    }
    return result;
  }
  const first = await publish(originals, null, 1);
  if (joint) {
    await checkLostStop(page.context().browser(), url, first);
    await checkStopEvidence(page.context().browser(), url, first);
    await checkReceipts(page.context().browser(), url, first);
  }
  assert.equal(first.iteration, 1);
  assert.equal(first.preview, "");
  assert.match(first.dev_url, /^http:\/\/127\.0\.0\.1:\d+\/[a-f0-9]{32}\/$/);
  assert.notEqual(new URL(first.dev_url).origin, new URL(url).origin);
  assert.equal(git("rev-parse", first.branch), base);
  assert(!await field("site").isVisible());
  assert.equal(await field("live").getAttribute("sandbox"), "allow-scripts allow-same-origin" + (stack ? " allow-forms" : ""));
  assert.equal(await field("live").getAttribute("referrerpolicy"), "no-referrer");
  const permissions = await field("live").getAttribute("allow");
  for (const feature of ["microphone", "camera", "display-capture"]) assert(permissions.includes(feature + " 'none'"));
  const live = page.frameLocator("#live");
  const heading = live.locator("h1");
  await heading.waitFor();
  assert.equal(preview, first.dev_url);
  const frame = page.frame({url:first.dev_url});
  assert.equal(await heading.innerText(), "今日清单");
  assert.equal(await heading.evaluate(el => getComputedStyle(el).color), "rgb(144, 238, 144)");
  async function order(proof) {
    const ordered = page.waitForResponse(r =>
      r.url() === preview + "api/orders" && r.request().method() === "POST", {timeout:4000});
    await live.getByRole("button", {name:"北店下单"}).click();
    const response = await ordered;
    assert.equal(response.status(), 200);
    const receipt = await response.json();
    assert.match(receipt.order, /^[\w-]{10}$/);
    assert.match(receipt.ticket, /^[\w-]{6}$/);
    assert.equal(receipt.proof, proof);
    await live.locator("#receipt").filter({hasText:receipt.ticket}).waitFor();
    return receipt;
  }
  const stored = () => frame.evaluate(async () => {
    const result = await fetch("./api/orders", {credentials:"omit"});
    return result.ok && result.json();
  });
  let receipt;
  if (stack) {
    assert(!fs.existsSync(path.join(first.worktree, "node_modules")));
    assert.equal(fs.realpathSync(path.join(first.worktree, "..", "node_modules")),
      fs.realpathSync(path.join(repo, "node_modules")));
    const directive = await frame.evaluate(() => new Promise(resolve => {
      document.addEventListener("securitypolicyviolation", event => resolve(event.effectiveDirective), {once:true});
      const probe = document.createElement("form");
      probe.action = "./api/orders";
      document.body.append(probe);
      probe.submit();
      probe.remove();
      setTimeout(() => resolve("missing violation"), 1500);
    }));
    assert.equal(directive, "form-action");
    receipt = await order(joint ? "<b>v1</b>" : "server-only");
    assert.equal(orders, 1);
  }
  await frame.evaluate(() => { window.keepPage = true; });
  await live.getByRole("checkbox").first().check();
  await live.getByRole("button", {name:"已完成", exact:true}).click();
  await click("narrow");
  assert((await field("live").boundingBox()).width <= 390);
  assert.equal(await field("narrow").getAttribute("aria-pressed"), "true");
  const files = () => contents(first.worktree);
  const before = files();
  await draft();
  assert.deepEqual(files(), before);
  assert.equal(await heading.innerText(), "今日清单");
  assert.equal((await read()).dev_url, first.dev_url);
  const second = await publish(before, first, 2);
  assert.equal(second.iteration, 2);
  for (const key of ["dev_url", "branch", "worktree"]) assert.equal(second[key], first[key]);
  assert.equal(git("rev-parse", second.branch), base);
  await frame.waitForFunction(() => {
    const el = document.querySelector("h1");
    return el?.innerText === "今日清单 · 复核" && getComputedStyle(el).color === "rgb(173, 216, 230)";
  });
  assert(await frame.evaluate(() => window.keepPage));
  if (stack) {
    assert.equal(await live.locator("#receipt").innerText(), receipt.order + "/" + receipt.ticket);
    assert.equal(orders, 1);
    if (joint) {
      assert.equal(await stored(), null);
      receipt = await order("<b>v2</b>");
      const current = files();
      await draft();
      const third = await publish(current, second, 2, false);
      assert.equal(third.iteration, 3);
      assert.equal(third.dev_url, first.dev_url);
      await frame.waitForFunction(() => document.querySelector("h1")?.innerText === "最终清单");
      assert(await frame.evaluate(() => window.keepPage));
      assert(!updates.includes("/" + api));
    }
    assert.deepEqual(await stored(), receipt);
    assert.equal(orders, joint ? 2 : 1);
  }
  assert.equal(await field("narrow").getAttribute("aria-pressed"), "true");
  for (const name of client) assert(updates.includes("/" + name), "missing HMR for " + name);
  assert.equal(await live.locator("nav [aria-pressed=true]").innerText(), "已完成");
  assert.equal(await live.getByRole("checkbox").count(), 1);
  assert(await live.getByRole("checkbox").isChecked());
  await live.getByRole("checkbox").click();
  await live.getByRole("checkbox").waitFor({state:"detached"});
  // The approved example operates on the full list, even with zero visible items.
  const bulk = live.getByRole("button", {name:"全部完成", exact:true});
  const reset = live.getByRole("button", {name:"全部重置", exact:true});
  const count = live.locator("output b");
  assert.equal(await bulk.count(), 1);
  assert.equal(await bulk.evaluate(el => getComputedStyle(el).backgroundColor), "rgb(30, 58, 138)");
  await bulk.click();
  assert.equal(await count.innerText(), "4");
  assert.equal(await live.locator("input:checked").count(), 4);
  assert(await frame.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await reset.click();
  assert.equal(await count.innerText(), "0");
  assert.equal(await live.getByRole("checkbox").count(), 0);
  assert.equal(await live.locator("nav [aria-pressed=true]").innerText(), "已完成");
  assert(await bulk.isVisible());
  await live.getByRole("button", {name:"全部", exact:true}).click();
  assert.equal(await live.getByRole("checkbox").count(), 4);
  assert.equal(await live.locator("input:checked").count(), 0);
  const diff = (await field("diff").textContent()).trimEnd();
  await click("commit");
  await field("sha").waitFor();
  const head = await field("sha").innerText();
  assert.match(await field("delivery").innerText(), /已提交到本地任务分支/);
  assert((await field("delivery").innerText()).includes(head.slice(0,10)));
  await click("diffJump");
  assert.equal(await page.evaluate(() => document.activeElement.id),"changes");
  assert.equal((await read()).dev_url, "");
  assert.equal(await field("live").count(), 0);
  assert.equal(git("rev-parse", first.branch), head);
  assert.equal(git("show", "-s", "--format=%P", head), base);
  assert.equal(git("diff", base, head), diff);
  assert.equal(git("diff", "--name-only", base, head), [...selection].sort().join("\n"));
  assert.equal(git("rev-parse", "HEAD"), base);
  assert.equal(git("status", "--porcelain"), "");
  assert.deepEqual(fs.readdirSync(path.dirname(first.worktree)), [path.basename(first.worktree)]);
  await click("reset");
  await field("sha").waitFor({state:"hidden"});
  assert(!await field("delivery").isVisible());
  assert(!(await field("delivery").textContent()).includes(head.slice(0,10)));
  const socket = net.connect(Number(new URL(first.dev_url).port), "127.0.0.1");
  try { await assert.rejects(once(socket, "connect"), {code:"ECONNREFUSED"}); }
  finally { socket.destroy(); }
  assert.deepEqual(errors, []);
}

async function main() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "charades-vite-flow-"));
  const server = spawn("python3", ["-B", "-c", fixture, root, joint ? "--joint" : stack ? "--stack" : "--vite"], {
    cwd: __dirname, stdio:["ignore","pipe","inherit"],
  });
  const exited = once(server, "exit");
  let browser;
  try {
    const [data] = await Promise.race([once(server.stdout, "data"), exited]);
    const url = String(data).trim();
    assert.match(url, /^http:\/\/127\.0\.0\.1:\d+\/$/);
    browser = await chromium.launch({channel:"chrome", args:["--use-fake-device-for-media-stream"]});
    await check(await browser.newPage({locale:"zh-CN"}), url, path.join(root, "Checklist"));
    if (joint) {
      console.log("PASS three candidate reviews, joint HMR, switched API, unchanged API retains data, one commit, port closed");
      return;
    }
    if (stack) console.log("PASS npm package, config, alias, API POST/GET, preserved order and dependency cleanup");
    console.log("PASS Vite project flow, two approvals, preserved React state, complete/reset across filters, one commit, port closed");
  } finally {
    server.kill("SIGINT");
    await browser?.close();
    await exited;
    fs.rmSync(root, {recursive:true, force:true});
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
