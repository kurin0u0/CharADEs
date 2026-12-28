// Real Chrome, local HTTP and disposable Git. Audio, ASR and model responses are synthetic.
"use strict";
const assert = require("node:assert/strict");
const {spawn, execFileSync} = require("node:child_process");
const {once} = require("node:events");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {chromium} = require("playwright-core");

const fixture = String.raw`
import json, sys
from pathlib import Path
import project_model
from project import ProjectLab
from project_git import Project, git
from project_server import ProjectServer

root = Path(sys.argv[1]).resolve()
repo = root / "Journal"
repo.mkdir()
git(repo, "init", "--template=", "-b", "main")
(repo / "home.html").write_text("""<!doctype html>
<meta http-equiv="refresh" content="0;url=https://outside.invalid/">
<link rel="stylesheet" href="theme.css"><link rel="stylesheet" href="unselected.css">
<script>document.body.textContent = "unexpected"</script>
<iframe src="https://outside.invalid/frame">No <iframe> support</iframe>
<h1 onclick="alert(1)">日程</h1><details><summary>查看清单</summary>
<p>下午三点 · 设计评审</p></details><a href="https://outside.invalid/">链接</a>
<form action="/action"><input></form>
""")
(repo / "theme.css").write_text("""@import "https://outside.invalid/font.css";
body { padding: 1rem; background-image: url(https://outside.invalid/picture.png) }
h1 { color: black }
/* </style><img src="/unexpected"> */
""")
(repo / "unselected.css").write_text("h1 { display: none !important }\n")
git(repo, "add", ".")
git(repo, "commit", "-m", "test: seed journal-astra")
first, second = "标题改成今日计划，文字改为绿色", "保持标题不变，只把颜色改成深蓝"
words = iter([first, "这次反馈作废", second])

def change(file, old, new):
    return dict(file=file, edits=[dict(old=old, new=new)])

def query(prompt, schema, cancel):
    data = json.loads(prompt.split("\n")[-1])
    if schema == project_model.SPEC_SCHEMA:
        text = data["transcript"]
        assert text in (first, second) and "source" not in data
        if text == second:
            current = data["feedback"]
            assert current["iteration"] == 1 and current["entry"] == "home.html"
            assert current["spec"]["behavior"] == first
            assert "今日计划" in current["diff"] and "green" in current["diff"]
        else:
            assert "feedback" not in data
        return dict(goal="更新日程", behavior=text, non_goals="保留清单", acceptance="标题和颜色一致", question=""), None
    assert schema == project_model.CHANGES_SCHEMA
    source = data["source"]
    assert set(source) == {"home.html", "theme.css"}
    if data["spec"]["behavior"] == first:
        return dict(changes=[change("home.html", "日程", "今日计划"), change("theme.css", "black", "green")]), None
    assert "今日计划" in source["home.html"] and "green" in source["theme.css"]
    return dict(changes=[change("theme.css", "green", "navy")]), None

project_model.query = query
lab = ProjectLab(Project(repo, root / "tasks", web=True))
try:
    with ProjectServer(lab, lambda _: next(words)) as server:
        print(server.origin + "/", flush=True)
        server.serve_forever()
except KeyboardInterrupt:
    pass
finally:
    lab.close()
`;

async function check(p, url, repo) {
  p.setDefaultTimeout(15000);
  const errors = [];
  p.on("pageerror", e => errors.push(e.message));
  p.on("dialog", async dialog => { errors.push(dialog.message()); await dialog.dismiss(); });
  await p.context().route("**/*", route => {
    const r = route.request();
    if (r.url().startsWith(url) && !r.url().endsWith("/unexpected")) return route.continue();
    errors.push(r.url());
    return route.abort();
  });
  await require("./speech_fixture.cjs")(p);
  const git = (...args) => execFileSync("git", ["-C", repo, ...args], {encoding:"utf8"}).trim();
  const base = git("rev-parse", "HEAD");
  const field = id => p.locator("#" + id);
  const click = id => field(id).click();
  async function speak() {
    await click("listen");
    await field("finish").waitFor();
    assert(!await field("commit").isVisible());
    await p.evaluate(() => fixture.play(""));
    await click("finish");
    await field("draft").waitFor();
    await p.evaluate(() => fixture.ctx.close());
  }
  async function preview(version, color) {
    await field("commit").waitFor();
    assert.match(await field("iteration").innerText(), new RegExp("第\\s*" + version + "\\s*版"));
    assert.equal(git("rev-parse", await field("branch").innerText()), base);
    assert.equal(await field("site").getAttribute("sandbox"), "");
    const frame = p.frameLocator("#site");
    await frame.locator("h1").waitFor();
    assert.equal(await frame.locator("h1").innerText(), "今日计划");
    assert.equal(await frame.locator("h1").evaluate(el => getComputedStyle(el).color), color);
    assert.equal(await frame.locator("script,iframe,form,input,img,[href],[onclick]").count(), 0);
    await frame.locator("summary").click();
    assert(await frame.locator("p").isVisible());
    assert.equal(await frame.locator("body").evaluate(() => location.href), "about:srcdoc");
  }

  await p.goto(url);
  // Check the actual project page with both its shared and page-specific CSS.
  const badge = p.locator("header .edition").getByText("项目预览", {exact:true});
  assert(await badge.isVisible(), "missing 项目预览 in the project header");
  const appearance = await badge.evaluate(el => {
    const css = getComputedStyle(el);
    return [css.color, css.backgroundColor, css.fontWeight, css.borderRadius, css.padding];
  });
  assert.deepEqual(appearance, ["rgb(30, 58, 138)", "rgb(219, 234, 254)", "700", "6px", "4px 10px"]);

  await p.evaluate(() => { fixture.mode = "play"; });
  for (const [i, file] of ["home.html", "theme.css"].entries()) {
    await field("file").selectOption(file);
    await p.locator("#selection li").nth(i).waitFor();
  }
  await speak();
  await click("draft");
  await field("approve").waitFor();
  assert.equal(git("branch", "--format=%(refname:short)"), "main");
  await click("approve");
  await preview(1, "rgb(0, 128, 0)");
  const branch = await field("branch").innerText();
  const worktree = await field("worktree").innerText();
  const original = await field("diff").textContent();
  await speak();
  assert(!await field("commit").isVisible());
  await click("resume");
  await field("commit").waitFor();
  assert.equal(await field("diff").textContent(), original);
  assert(await p.frameLocator("#site").locator("p").isVisible());
  await speak();
  await click("draft");
  await field("approve").waitFor();
  assert(!await field("commit").isVisible());
  assert.match(await field("spec").innerText(), /只把颜色改成深蓝/);
  await click("approve");
  await preview(2, "rgb(0, 0, 128)");
  assert.equal(await field("branch").innerText(), branch);
  assert.equal(await field("worktree").innerText(), worktree);
  await p.setViewportSize({width: 360, height: 760});
  assert(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  const diff = await field("diff").textContent();
  await click("commit");
  await field("sha").waitFor();
  const head = await field("sha").innerText();
  assert.equal(git("rev-parse", branch), head);
  assert.equal(git("show", "-s", "--format=%P", head), base);
  assert.equal(git("diff", base, head), diff.trimEnd());
  assert.equal(git("diff", "--name-only", base, head), "home.html\ntheme.css");
  assert.equal(git("rev-parse", "HEAD"), base);
  assert.equal(git("branch", "--list").split("\n").length, 2);
  assert.equal(git("status", "--porcelain"), "");
  assert.equal(p.url(), url);
  assert.equal(p.context().pages().length, 1);
  assert.deepEqual(errors, []);
}

async function main() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "charades-iteration-"));
  const server = spawn("python3", ["-B", "-c", fixture, root], {
    cwd: __dirname, stdio: ["ignore","pipe","inherit"],
  });
  const exited = once(server, "exit");
  let browser;
  try {
    const [data] = await Promise.race([once(server.stdout, "data"), exited]);
    const url = String(data).trim();
    assert.match(url, /^http:\/\/127\.0\.0\.1:\d+\/$/);
    browser = await chromium.launch({channel:"chrome", headless:true, args:["--use-fake-device-for-media-stream"]});
    await check(await browser.newPage({locale:"zh-CN"}), url, path.join(root, "Journal"));
    console.log("PASS isolated HTML/CSS preview, resumed feedback, two edits in one worktree, one commit");
  } finally {
    server.kill("SIGINT");
    await browser?.close();
    await exited;
    fs.rmSync(root, {recursive:true, force:true});
  }
}

main().catch(e => { console.error(e); process.exitCode = 1; });
