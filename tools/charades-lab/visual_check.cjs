// Real controller + Chrome. Only test canvases, no desktop capture, microphone or model.
"use strict";
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const {once} = require("node:events");
const {chromium} = require("playwright-core");

const fixture = `
from types import SimpleNamespace
from project import ProjectLab
from project_server import ProjectServer
import project_model

def query(prompt, schema, cancel, *, image=None):
    assert image and len(image[2]) == image[0]*image[1]*3
    return dict(goal="更新按钮", behavior="按钮变绿", non_goals="不改布局", acceptance="绿色按钮", question=""), None

project_model.query = query
lab = ProjectLab(SimpleNamespace(root="test", base="abcdef01", files=["a.js"], vite=".", stack=True), visual=True)
lab.action(dict(action="select", revision=1, file="a.js"))
lab.action(dict(action="listen", revision=2))
lab.recognize(3, b"00", lambda _: "把这个改成绿色")
try:
    with ProjectServer(lab, None) as server:
        print(server.origin + "/", flush=True)
        server.serve_forever()
except KeyboardInterrupt:
    pass
finally:
    lab.close()
`;

function synthetic() {
  const f = window.testDisplay = {calls: 0};
  Object.defineProperty(navigator, "mediaDevices", {value: {
    async getDisplayMedia(opts) {
      f.calls++;
      f.options = opts;
      if (f.mode === "denied") throw new DOMException("Denied", "NotAllowedError");
      const c = document.createElement("canvas");
      c.width = 2000;
      c.height = 800;
      const stream = c.captureStream();
      const t = f.track = stream.getVideoTracks()[0];
      t.getSettings = () => ({displaySurface: f.mode === "unknown" ? undefined : f.mode});
      const ctx = c.getContext("2d");
      ctx.fillStyle = "#fc0044";
      ctx.fillRect(0, 0, 2000, 800);
      ctx.fillStyle = "#008866";
      ctx.fillRect(300, 80, 1400, 640);
      if (f.mode === "hold") await new Promise(resolve => { f.release = resolve; });
      return stream;
    }
  }});
}

async function check(page, url) {
  const errors = [], posts = [];
  page.setDefaultTimeout(9000);
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(synthetic);
  await page.route("**/*", async route => {
    const r = route.request();
    if (!r.url().startsWith(url)) {
      errors.push("external request");
      return route.abort();
    }
    if (r.method() !== "POST") return route.continue();
    posts.push(r);
    if (r.url() !== url + "visual-draft") return route.abort();
    await route.fetch();
    return route.abort(); // lose receipt after server acceptance
  });
  const field = id => page.locator("#" + id);
  const click = id => field(id).click();
  const closed = async () => {
    await page.waitForFunction(() => !document.querySelector("#visualDialog").open &&
      !document.querySelector("#visualCrop").width && !document.querySelector("#visualFrame").width);
  };
  const begin = async mode => {
    const before = await page.evaluate(m => {
      testDisplay.mode = m;
      return testDisplay.calls;
    }, mode);
    await click("capture");
    await page.waitForFunction(n => testDisplay.calls === n + 1, before);
  };
  const ended = () => page.waitForFunction(() => testDisplay.track.readyState === "ended");
  const select = async () => {
    await field("visualFrame").waitFor();
    await ended();
    await field("visualFrame").scrollIntoViewIfNeeded();
    const {x,y,width:w,height:h} = await field("visualFrame").boundingBox();
    await page.mouse.move(x + w * .8, y + h * .75);
    await page.mouse.down();
    await page.mouse.move(x + w * .2, y + h * .25, {steps: 5});
    await page.mouse.up();
    await field("visualCrop").waitFor();
    assert.ok(await field("sendVisual").isDisabled());
    assert.match(await field("visualWords").innerText(), /这个改成绿色/);
    assert.match(await field("visualFiles").innerText(), /a\.js/);
    assert.equal(await page.evaluate(() => testDisplay.options.audio), false);
  };
  await page.goto(url);
  await field("capture").waitFor();
  assert.equal(await page.evaluate(() => testDisplay.calls), 0);
  assert.match(await field("site").getAttribute("allow"), /display-capture 'none'/);
  await field("vite").waitFor();
  await begin("denied");
  await closed();
  for (const mode of ["monitor", "unknown"]) {
    await begin(mode);
    await ended();
    await closed();
  }
  await begin("hold");
  await click("capture");
  await page.evaluate(() => testDisplay.release());
  await ended();
  await closed();
  await page.reload();
  await field("capture").waitFor();
  await begin("window");
  await select();
  await click("reselectVisual");
  assert.ok(!await field("sendVisual").isVisible());
  await select();
  await click("cancelVisual");
  await closed();
  await begin("browser");
  await select();
  await page.evaluate(() => window.dispatchEvent(new Event("pagehide")));
  await closed();
  await begin("browser");
  await select();
  await page.evaluate(() => window.dispatchEvent(new Event("offline")));
  await closed();
  await begin("browser");
  await select();
  await page.evaluate(() => { const now = Date.now(); Date.now = () => now + 121000; });
  await closed();
  await page.reload();
  await begin("browser");
  await select();
  // Simulate a competing text action in another tab. A revision change invalidates both canvases.
  await page.route(url + "state", async route => {
    const res = await route.fetch();
    const json = await res.json();
    json.revision++;
    await route.fulfill({response: res, json});
  }, {times:1});
  await closed();
  assert.deepEqual(posts, []);
  await page.reload();
  await begin("browser");
  await select();
  const crop = await field("visualCrop").evaluate(c => {
    const ctx = c.getContext("2d"), {width, height} = c;
    const data = ctx.getImageData(0,0,width,height).data;
    const rgb = data.filter((_,i) => i % 4 !== 3);
    return {width,height,bytes:btoa(Array.from(rgb, v => String.fromCharCode(v)).join(""))};
  });
  assert.equal(crop.width, 960);
  assert.ok(crop.height > 300 && crop.height < 340);
  const expected = Buffer.from(crop.bytes, "base64");
  assert.ok(expected.every((v,i) => Math.abs(v - [0,136,102][i%3]) < 10));
  assert.equal(posts.length, 0);
  await click("sendVisual");
  await closed();
  await field("approve").waitFor();
  assert.equal(posts.length, 1);
  assert.equal(posts[0].headers()["x-lab-width"], String(crop.width));
  assert.equal(posts[0].headers()["x-lab-height"], String(crop.height));
  assert.ok(posts[0].postDataBuffer().equals(expected));
  assert.deepEqual(errors, []);
  console.log("PASS opt-in, synthetic surfaces, track cleanup, reverse crop, byte parity, receipt loss");
}

async function main() {
  const server = spawn("python3", ["-B","-c",fixture], {cwd: __dirname, stdio:["ignore","pipe","inherit"]});
  const done = once(server,"exit");
  let browser;
  try {
    const [line] = await Promise.race([once(server.stdout,"data"),done]);
    const url = String(line).trim();
    assert.match(url, /^http:\/\/127\.0\.0\.1:\d+\/$/);
    browser = await chromium.launch({channel:"chrome",headless:true});
    await check(await browser.newPage({locale:"zh-CN"}),url);
  } finally {
    server.kill("SIGINT");
    await browser?.close();
    await done;
  }
}
main().catch(e => { console.error(e); process.exitCode = 1; });
