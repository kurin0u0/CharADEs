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

const stack = process.argv.includes("--stack");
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
stack = sys.argv[2] == "--stack"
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
if stack:
    configure(project, ".", stack=True)
else:
    configure(project, ".")
first, second = "把标题改成今日清单，颜色改成浅绿色", "标题加上复核二字，换成浅蓝色"
words = iter([first, second])

def edit(file, old, new):
    return dict(file=file, edits=[dict(old=old, new=new)])

def query(prompt, schema, cancel):
    data = json.loads(prompt.split("\n")[-1])
    assert all(value not in prompt for value in ("127.0.0.1", "dev_url", "server-only", "__SHOP__"))
    if schema == project_model.SPEC_SCHEMA:
        text = data["transcript"]
        assert data["files"] == [app, css] and "source" not in data
        if text == second:
            prior = data["feedback"]
            assert prior["iteration"] == 1 and prior["entry"] == ""
            assert prior["spec"]["behavior"] == first
            assert "今日清单" in prior["diff"] and "lightgreen" in prior["diff"]
        else:
            assert text == first and "feedback" not in data
        return dict(goal="调整标题", behavior=text, non_goals="保留交互", acceptance="检查标题与样式", question=""), None
    assert schema == project_model.CHANGES_SCHEMA
    assert set(data["source"]) == {app, css}
    if data["spec"]["behavior"] == first:
        return dict(changes=[edit(app, "试用清单", "今日清单"), edit(css, "h1 {", "h1 { color: lightgreen;")]), None
    assert data["spec"]["behavior"] == second
    return dict(changes=[edit(app, "今日清单", "今日清单 · 复核"), edit(css, "lightgreen", "lightblue")]), None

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
  let preview = "";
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
  for (const [i, name] of ["src/App.jsx", "src/style.css"].entries()) {
    await field("file").selectOption(name);
    await page.locator("#selection li").nth(i).waitFor();
  }
  await draft();
  const pending = await read();
  assert.equal(pending.vite, ".");
  assert.equal(pending.stack, stack ? true : undefined);
  if (stack) {
    assert.match(await field("trust").innerText(), /Node API/);
    assert.match(await field("note").innerText(), /当前用户权限/);
    assert.match(await field("approve").innerText(), /API/);
  }
  assert(!fs.existsSync(path.join(path.dirname(repo), "tasks")));
  assert.equal(pending.dev_url, "");
  assert.equal(await field("live").count(), 0);
  assert.equal(git("branch", "--format=%(refname:short)"), "main");
  await click("approve");
  await field("commit").waitFor();
  const first = await read();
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
    const ordered = page.waitForResponse(r => r.url() === preview + "api/orders" && r.request().method() === "POST", {timeout:4000});
    await live.getByRole("button", {name:"北店下单"}).click();
    const response = await ordered;
    assert.equal(response.status(), 200);
    receipt = await response.json();
    assert.match(receipt.order, /^[\w-]{10}$/);
    assert.match(receipt.ticket, /^[\w-]{6}$/);
    assert.equal(receipt.proof, "server-only");
    await live.locator("#receipt").filter({hasText:receipt.ticket}).waitFor();
  }
  await frame.evaluate(() => { window.keepPage = true; });
  await live.getByRole("checkbox").first().check();
  await live.getByRole("button", {name:"已完成", exact:true}).click();
  await click("narrow");
  assert((await field("live").boundingBox()).width <= 390);
  assert.equal(await field("narrow").getAttribute("aria-pressed"), "true");
  const files = () => first.selected.map(name => fs.readFileSync(path.join(first.worktree, name), "utf8"));
  const before = files();
  await draft();
  assert.deepEqual(files(), before);
  assert.equal(await heading.innerText(), "今日清单");
  assert.equal((await read()).dev_url, first.dev_url);
  await click("approve");
  await field("commit").waitFor();
  const second = await read();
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
    const stored = await frame.evaluate(async () => {
      const result = await fetch("./api/orders", {credentials:"omit"});
      return result.ok && result.json();
    });
    assert.deepEqual(stored, receipt);
  }
  assert.equal(await field("narrow").getAttribute("aria-pressed"), "true");
  for (const name of first.selected) assert(updates.includes("/" + name), "missing HMR for " + name);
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
  assert.equal((await read()).dev_url, "");
  assert.equal(await field("live").count(), 0);
  assert.equal(git("rev-parse", first.branch), head);
  assert.equal(git("show", "-s", "--format=%P", head), base);
  assert.equal(git("diff", base, head), diff);
  assert.equal(git("diff", "--name-only", base, head), "src/App.jsx\nsrc/style.css");
  assert.equal(git("rev-parse", "HEAD"), base);
  assert.equal(git("status", "--porcelain"), "");
  assert.deepEqual(fs.readdirSync(path.dirname(first.worktree)), [path.basename(first.worktree)]);
  const socket = net.connect(Number(new URL(first.dev_url).port), "127.0.0.1");
  try { await assert.rejects(once(socket, "connect"), {code:"ECONNREFUSED"}); }
  finally { socket.destroy(); }
  assert.deepEqual(errors, []);
}

async function main() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "charades-vite-flow-"));
  const server = spawn("python3", ["-B", "-c", fixture, root, stack ? "--stack" : "--vite"], {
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
