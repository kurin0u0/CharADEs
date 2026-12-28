// Self-contained synthetic speech, customer-free data and a disposable local Git project.
"use strict";
const assert = require("node:assert/strict");
const {spawn, execFileSync} = require("node:child_process");
const {once} = require("node:events");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const {chromium} = require("playwright-core");

const fixture = String.raw`
import sys
from pathlib import Path
import project_model
from project_git import Project, git
from project import ProjectLab
from project_server import ProjectServer
from provider import Cancelled

root = Path(sys.argv[1]).resolve()
repo = root / "Catalog"
repo.mkdir()
git(repo, "init", "--template=", "-b", "main")
(repo / "labels.py").write_text('def label(items):\n    return str(len(items))\n')
git(repo, "add", "labels.py")
git(repo, "commit", "-m", "test: catalog labels-astra")
words = iter(["确认并提交", "显示条目数量", "数字后面加上条", "请把数字格式换一下", "将数量改成中文"])
cards = iter(["显示条目数", "数字后面加条", "换个格式", "中文数量"])
def query(prompt, schema, cancel):
    if "edits" in schema["properties"]:
        if "换个格式" in prompt:
            cancel.wait(12)
            raise Cancelled()
        return {"edits":[{"old":"str(len(items))","new":'str(len(items)) + "条"'}]}, None
    assert "def label" not in prompt
    return dict(goal="显示数量", behavior=next(cards), non_goals="保留现有顺序", acceptance="数字正确", question=""), dict(input_tokens=10,output_tokens=5)

project_model.query = query
lab = ProjectLab(Project(repo,root / "tasks"))
try:
    with ProjectServer(lab, lambda _: next(words)) as server:
        print(server.origin + "/",flush=True)
        server.serve_forever()
except KeyboardInterrupt:
    pass
finally:
    lab.close()
`;

async function check(p, url) {
  p.setDefaultTimeout(12000);
  const errors = [], posts = [];
  p.on("pageerror", e => errors.push(e.message));
  await p.route("**/*", async route => {
    const r = route.request();
    if (!r.url().startsWith(url)) {
      errors.push("External request");
      return route.abort();
    }
    if (r.method() === "POST") {
      const action = r.url() === url + "speech" ? "speech" : r.postDataJSON().action;
      posts.push(action);
      if (action === "commit") {
        await route.fetch();
        return route.abort();
      }
    }
    return route.continue();
  });
  await require("./speech_fixture.cjs")(p);
  const field = id => p.locator("#" + id);
  const visible = id => field(id).waitFor();
  const click = id => field(id).click();
  const ended = async () => {
    await p.waitForFunction(() => fixture.track.readyState === "ended", null, {polling: 40});
    await p.evaluate(() => fixture.ctx.close());
  };
  async function speak() {
    await click("listen");
    await visible("finish");
    assert(!await field("approve").isVisible());
    await p.evaluate(() => fixture.play(""));
    await click("finish");
    await visible("draft");
    await ended();
  }
  await p.goto(url);
  await visible("file");
  assert.equal(await p.evaluate(() => fixture.calls), 0);
  assert(!await field("listen").isVisible());
  await field("file").selectOption("labels.py");
  // A second queued event during the listen request must not cancel the first take.
  await p.waitForFunction(() => !document.querySelector("#listen").disabled);
  await p.evaluate(() => {
    const button = document.querySelector("#listen");
    button.click();
    button.dispatchEvent(new MouseEvent("click"));
  });
  await p.waitForFunction(() => fixture.calls ||
    document.querySelector("#listen:not([hidden]):enabled"));
  assert.equal(await p.evaluate(() => fixture.calls), 1);
  await visible("message");
  assert.match(await field("message").innerText(),/权限/);
  await p.evaluate(() => { fixture.mode = "hold"; });
  await click("listen");
  await p.waitForFunction(() => !!fixture.grant, null, {polling: 50});
  await click("cancel");
  await visible("listen");
  await p.evaluate(() => fixture.grant());
  await ended();
  await p.evaluate(() => { fixture.mode = "play"; });
  await speak();
  assert(!posts.includes("draft"));
  await click("draft");
  await visible("question");
  assert(!await field("approve").isVisible());
  await speak();
  await click("draft");
  await visible("approve");
  await speak();
  await click("draft");
  await visible("approve");
  assert.match(await field("spec").innerText(), /原来 · 显示条目数/);
  assert(!posts.includes("approve"));
  await field("approve").dblclick();
  await visible("commit");
  assert.equal(posts.filter(v => v === "approve").length, 1);
  assert.match(await field("diff").innerText(),/\+ "条"/);
  assert(!posts.includes("commit"));
  // Compare each visible timestamp and message against the actual server event in order.
  const events = await p.evaluate(async () => {
    const token = document.querySelector('meta[name="lab-token"]').content;
    const response = await fetch("/state", {headers: {"X-Lab-Token": token}});
    return (await response.json()).events;
  });
  assert(events.length > 1 && events.some(e => e.ms > 0));
  const rows = await p.locator("#events li").allTextContents();
  assert.equal(rows.length, events.length);
  for (const [i, {ms, message}] of events.entries()) {
    assert.match(rows[i], /^\d+\.\d秒 /);
    const [seconds, ...parts] = rows[i].split("秒 ");
    assert.equal(parts.join("秒 "), message);
    assert(Math.abs(Math.round(Number(seconds) * 1000) - ms) <= 50);
  }
  await p.setViewportSize({width: 360, height: 760});
  assert(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await click("commit");
  await visible("sha");
  assert.equal(posts.filter(v => v === "commit").length, 1);
  const head = await field("sha").innerText();
  const worktree = await field("worktree").innerText();
  await click("reset");
  await speak();
  await click("draft");
  await click("approve");
  await click("stop");
  await click("discard");
  await visible("reset");
  assert(!await field("commit").isVisible());
  await click("reset");
  await speak();
  await click("draft");
  await click("approve");
  await visible("commit");
  await click("discard");
  await visible("reset");
  assert.deepEqual(errors, []);
  return {head, worktree};
}

async function main() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "charades-project-test-"));
  const server = spawn("python3", ["-B", "-c", fixture, root], {
    cwd: __dirname, stdio: ["ignore","pipe","inherit"],
  });
  const exited = once(server, "exit");
  let browser, result;
  try {
    try {
      const [data] = await Promise.race([once(server.stdout, "data"), exited]);
      const url = String(data).trim();
      assert.match(url,/^http:\/\/127\.0\.0\.1:\d+\/$/);
      browser = await chromium.launch({channel:"chrome", headless:true, args:["--use-fake-device-for-media-stream"]});
      result = await check(await browser.newPage({locale:"zh-CN"}), url);
    } finally {
      server.kill("SIGINT");
      await browser?.close();
      await exited;
    }
    const git = (cwd,...args) => execFileSync("git", ["-C",cwd,...args], {encoding:"utf8"}).trim();
    const source = path.join(root, "Catalog");
    assert.equal(git(source,"status","--porcelain"), "");
    assert.equal(git(source,"branch","--list").split("\n").length, 2);
    assert.equal(git(result.worktree,"rev-parse","HEAD"),result.head);
    assert.equal(git(result.worktree,"rev-parse","HEAD^"),git(source,"rev-parse","HEAD"));
    assert.match(git(result.worktree,"show","HEAD:labels.py"),/条/);
    console.log("PASS permissions, revision, exact approval, preview, receipt loss, stop, discard and commit");
  } finally {
    fs.rmSync(root, {recursive:true, force:true});
  }
}

main().catch(e => { console.error(e); process.exitCode = 1; });
