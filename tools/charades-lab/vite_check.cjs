// Local integration test. Only the fixed Vite toolchain and Chrome are required.
"use strict";
const assert = require("node:assert/strict");
const {spawn, spawnSync} = require("node:child_process");
const {once} = require("node:events");
const fs = require("node:fs");
const http = require("node:http");
const os = require("node:os");
const path = require("node:path");
const {createInterface} = require("node:readline");
const {chromium} = require("playwright-core");

const runner = path.join(__dirname, "vite/runner.mjs");
const example = path.resolve(__dirname, "../../examples/checklist");
const app = "src/App.jsx", css = "src/style.css";
const files = ["index.html", "src/main.jsx", app, css];
const line = obj => JSON.stringify(obj) + "\n";

async function deadline(promise, label) {
  let timer;
  try {
    return await Promise.race([promise, new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error("Timed out: " + label)), 10000);
    })]);
  } finally { clearTimeout(timer); }
}

function get(url, headers = {}) {
  return new Promise((resolve, reject) => {
    const req = http.get(url, {headers, agent:false, timeout:3000}, res => {
      let body = "";
      res.setEncoding("utf8").on("data", chunk => { body += chunk; });
      res.on("end", () => resolve({status:res.statusCode, headers:res.headers, body}));
    });
    req.on("timeout", () => req.destroy(new Error("HTTP timeout"))).on("error", reject);
  });
}

async function isolation(url, origin) {
  const {headers, status} = await get(url);
  assert.equal(status, 200);
  assert.equal(headers["access-control-allow-origin"], undefined);
  const policy = headers["content-security-policy"].split(";").map(rule => rule.trim());
  assert(policy.includes("default-src 'none'"));
  assert(policy.includes("frame-ancestors " + origin));
  assert.match(policy.find(rule => rule.startsWith("script-src ")), /^script-src 'self' 'nonce-[^']+'$/);
  assert(policy.includes("connect-src 'self' ws://" + new URL(url).host));
  for (const [file, headers] of [
    ["/"], ["", {Host:new URL(origin).host}], ["", {Origin:origin}],
    ["@fs/" + runner], ["package.json"], [".env"], ["state"], ["action"], ["speech"],
  ]) {
    const response = await get(new URL(file, url), headers);
    assert(response.status >= 400 && response.status < 500, "expected rejection for " + file);
  }
}

async function exercise(browser, url, origin, write, publish, changes) {
  const page = await browser.newPage({viewport:{width:900, height:780}});
  page.setDefaultTimeout(8000);
  const errors = [], updates = [];
  await page.route("**/*", route => {
    if ([origin, new URL(url).origin].includes(new URL(route.request().url()).origin)) return route.continue();
    errors.push("nonlocal request");
    return route.abort();
  });
  page.on("pageerror", error => errors.push(error.message));
  const connected = page.waitForEvent("websocket");
  await page.goto(origin);
  const socket = await connected;
  assert(socket.url().split("?")[0] === url.replace("http:", "ws:"));
  socket.on("framereceived", ({payload}) => {
    const message = JSON.parse(payload);
    if (message.type === "update") updates.push(...message.updates.map(u => u.path));
  });
  const frame = page.frame({url});
  await frame.locator("main[data-first=ready] input[type=checkbox]").first().check();
  assert.equal(await frame.locator("main").getAttribute("data-portals"), "function");
  await frame.getByRole("button", {name:"已完成", exact:true}).click();
  await frame.evaluate(() => { window.samePage = true; });
  // Replay the real HMR URL from the control origin. Only the preview may connect.
  const rejected = page.evaluate(ws => new Promise(resolve => {
    const other = new WebSocket(ws, "vite-hmr");
    other.onerror = () => resolve(true);
    other.onopen = () => { other.close(); resolve(false); };
  }), socket.url());
  assert(await deadline(rejected, "foreign WebSocket"));
  assert.equal(await frame.locator("body").getAttribute("data-env"), "off");
  write(changes);
  const pending = await get(url + app + "?t=" + Date.now());
  assert.equal(pending.status, 200);
  assert(pending.body.includes("data-first") && !pending.body.includes("clear-test"), "unpublished source");
  await publish(changes);
  await frame.waitForFunction(() => document.querySelector("#clear-test") &&
    getComputedStyle(document.querySelector("h1")).color === "rgb(30, 58, 138)");
  assert(await frame.evaluate(() => window.samePage));
  assert.equal(frame.url(), url);
  for (const file of [app, css]) assert(updates.includes("/" + file), "missing HMR for " + file);
  assert.equal(await frame.locator("nav [aria-pressed=true]").innerText(), "已完成");
  assert.equal(await frame.locator("input:checked").count(), 1);
  await frame.locator("#clear-test").click();
  assert.equal(await frame.locator("output b").innerText(), "0");
  assert.deepEqual(errors, []);
}

async function main() {
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "charades-vite-")));
  const cwd = path.join(root, "work tree");
  const read = file => fs.readFileSync(path.join(cwd, file), "utf8");
  const write = changes => {
    for (const [file, text] of Object.entries(changes)) fs.writeFileSync(path.join(cwd, file), text);
  };
  const options = () => ({cwd, env:{HOME:fs.mkdtempSync(path.join(root, "cache-"))}});
  let url, child, exited, browser;
  const host = http.createServer((req, res) => {
    res.writeHead(200, {"Content-Type":"text/html"});
    res.end('<iframe width="800" height="700" sandbox="allow-scripts allow-same-origin" src="' + url + '"></iframe>');
  });
  try {
    fs.mkdirSync(path.join(cwd, "src"), {recursive:true});
    for (const file of files) fs.copyFileSync(path.join(example, file), path.join(cwd, file));
    const fail = 'throw Error("project config was loaded")';
    write({
      "vite.config.mjs":fail, "postcss.config.cjs":fail, ".env":"VITE_PROBE=on\n",
      "package.json":'{"private":true,"scripts":{"dev":"exit 1"}}',
      "src/main.jsx":read("src/main.jsx") + '\ndocument.body.dataset.env = import.meta.env.VITE_PROBE || "off"\n',
      "src/unused.jsx":"export default 1",
      "src/secret.css":"h1 { color: red }",
    });
    const inventory = () => fs.readdirSync(cwd, {recursive:true}).sort();
    const before = inventory();
    host.listen(0, "127.0.0.1");
    await once(host, "listening");
    const origin = "http://127.0.0.1:" + host.address().port;
    const request = changes => line({origin, files:[...files, "src/unused.jsx"], changes});
    const check = (changes, ok) => {
      const run = spawnSync(process.execPath, [runner, "check"], {
        ...options(), input:request(changes), encoding:"utf8", timeout:8000,
      });
      assert.ifError(run.error);
      assert.equal(run.signal, null);
      assert.equal(run.status === 0, ok, run.stderr);
      if (ok) assert.equal(run.stdout, "ok\n");
    };
    check({[app]:"export default <"}, false);
    check({[app]:'import "./missing.jsx"\n' + read(app)}, false);
    check({"src/unused.jsx":"export default 2"}, false);
    check({[css]:'@import "./secret.css";\n' + read(css)}, false);
    check({[css]:'body { background: url("./other.png") }'}, false);
    check({[app]:'import {renderToString} from "react-dom/server"\nconsole.log(renderToString)\n' + read(app)}, false);
    check({[css]:'h1 { background: image-set("asset.png" 1x) }'}, false);
    check({[app]:"import.meta.glob('./*.jsx')\n" + read(app)}, false);
    check({[app]:"new URL('./asset.svg', import.meta.url)\n" + read(app)}, false);
    const html = read("index.html");
    for (const extra of ['<style>@import "./src/secret.css"</style>', '<img src="icon.png">']) {
      write({"index.html":html.replace("</head>", extra + "</head>")});
      check({[app]:read(app)}, false);
    }
    write({"index.html":html});
    files.push("src/test.module.css");
    write({"src/test.module.css":"h1 { color: purple }"});
    check({[app]:read(app)}, false);
    fs.unlinkSync(path.join(cwd, files.pop()));
    const first = {[app]:'import {createPortal} from "react-dom"\n' + read(app).replace("<main", '<main data-first="ready" data-portals={typeof createPortal}')};
    const second = {
      [app]:first[app].replace("</main>", '<button id="clear-test" onClick={() => setDone([])}>清空</button></main>'),
      [css]:read(css) + "\nh1 { color: #1e3a8a }\n",
    };
    check(first, true);
    check(second, true);
    child = spawn(process.execPath, [runner, "serve"], {...options(), stdio:["pipe", "pipe", "inherit"]});
    exited = once(child, "exit");
    const lines = createInterface({input:child.stdout})[Symbol.asyncIterator]();
    const next = async () => (await deadline(lines.next(), "runner reply")).value;
    const publish = async changes => {
      child.stdin.write(line({changes}));
      assert.equal(await next(), "ok");
    };
    child.stdin.write(request(first));
    url = await next();
    assert.match(url, /^http:\/\/127\.0\.0\.1:\d+\/[a-f0-9]{32}\/$/);
    assert(!read(app).includes("data-first"));
    const initial = await get(url + app);
    assert.equal(initial.status, 200);
    assert(!initial.body.includes("data-first"));
    write(first);
    await publish(first);
    await isolation(url, origin);
    browser = await chromium.launch({channel:"chrome", headless:true});
    await exercise(browser, url, origin, write, publish, second);
    child.stdin.end();
    assert.deepEqual(await deadline(exited, "EOF"), [0, null]);
    await assert.rejects(get(url), {code:"ECONNREFUSED"});
    assert.deepEqual(inventory(), before);
    console.log("PASS Vite build gate, loopback isolation, React state, JSX/CSS HMR, EOF cleanup");
  } finally {
    if (child && child.exitCode === null && child.signalCode === null) child.kill("SIGKILL");
    if (exited) await exited;
    await browser?.close();
    host.close();
    fs.rmSync(root, {recursive:true, force:true});
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
