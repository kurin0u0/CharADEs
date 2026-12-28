import assert from "node:assert/strict";
import {spawnSync} from "node:child_process";
import {once} from "node:events";
import {mkdirSync, mkdtempSync, realpathSync, rmSync, symlinkSync, writeFileSync} from "node:fs";
import {createServer, request} from "node:http";
import {tmpdir} from "node:os";
import {join} from "node:path";
import test from "node:test";
import {Worker} from "node:worker_threads";
import {editableApi, startApi} from "./stack_api.mjs";

function fixture(t, code) {
  const root = realpathSync(mkdtempSync(join(tmpdir(), "stack worker ")));
  t.after(() => rmSync(root, {recursive:true, force:true}));
  mkdirSync(join(root, "api"));
  mkdirSync(join(root, "node_modules"));
  mkdirSync(join(root, "src"));
  writeFileSync(join(root, "src/app.js"), "export default 12");
  writeFileSync(join(root, "api/index.mjs"), code);
  return root;
}

test("API preserves state, strips credentials, bounds JSON and denies foreign requests", async t => {
  const root = fixture(t, `
    console.log("private initialization log")
    let calls = 0
    export default { async fetch(req) {
      const {pathname, search} = new URL(req.url)
      if (pathname.endsWith("/error")) throw Error("private details")
      if (pathname.endsWith("/empty")) return new Response(null, {status:204})
      if (pathname.endsWith("/redirect")) return Response.redirect("http://localhost/private")
      if (pathname.endsWith("/text")) return new Response("private")
      if (pathname.endsWith("/invalid")) return new Response("bad", {headers:{"Content-Type":"application/json"}})
      if (pathname.endsWith("/large")) return Response.json("x".repeat(65535))
      if (pathname.endsWith("/limit")) return Response.json("x".repeat(65534))
      const body = req.method === "POST" ? (await req.json()).length : null
      return Response.json({calls:++calls, pathname, search, body, headers:[...req.headers]}, {
        status: req.method === "POST" ? 201 : 404,
        headers:{"Set-Cookie":"private=1", "Access-Control-Allow-Origin":"*", "X-Test":"private"}
      })
    }}
  `);
  const api = await startApi(root, join(root, "node_modules"));
  const server = createServer((req, res) => api.handle(req, res, req.url, origin));
  t.after(async () => {server.close(); await api.close();});
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  const host = "127.0.0.1:" + server.address().port;
  const origin = "http://" + host;
  const call = (path, headers = {}, body, method = body ? "POST" : "GET") => new Promise((resolve, reject) => {
    const req = request(origin, {path, method, headers, agent:false}, async res => {
      let text = "";
      for await (const chunk of res) text += chunk;
      assert(!text.includes("private"));
      for (const name of ["set-cookie", "access-control-allow-origin", "x-test"]) assert(!res.headers[name]);
      resolve({status:res.statusCode, data:JSON.parse(text)});
    });
    req.on("error", reject);
    req.end(body);
  });
  const post = {Origin:origin, "Content-Type":"application/json"};
  const invalid = [
    ["/api/x", {Host:"localhost"}],
    ["/api/x", ["Host",host, "Host",host]],
    ["/api/x", {Origin:"https://example.invalid"}],
    ["/api/x", {Origin:[origin, origin]}],
    ["/api/x", {"X-Lab-Token":"private"}],
    ["/api/x", {"X-Lab-Revision":"1"}],
    ["/api/x", {Origin:origin}, undefined, "DELETE"],
    ["/api/x", post, "{}", "PATCH"],
    ["/api/x", {"Content-Length":"1"}, "1", "GET"],
    ["/api/x", {"Content-Type":"application/json"}, "{}"],
    ["/api/x", {...post, "Transfer-Encoding":"chunked"}, "{}"],
    ["/api/x", {...post, "Content-Type":"text/plain"}, "{}"],
    ["/api/x", {...post, Origin:"null"}, "{}"],
    ["/api/x", post, "invalid"],
    ["/api/x", post, Buffer.from([34,255,34])],
    ["/api/x", post, JSON.stringify("a".repeat(65535))],
    ["/api/../action"], ["/api/%2e%2e/state"], ["/api//x"], ["/api/x%2Fy"], ["/api/x\\y"]
  ];
  for (const args of invalid) {
    const {status} = await call(...args);
    assert(status >= 400 && status < 500, args[0]);
  }
  for (const path of ["error","empty","redirect","text","invalid","large"]) {
    assert.equal((await call("/api/" + path)).status, 502);
  }
  assert.equal((await call("/api/limit")).data.length, 65534);
  const auth = {Cookie:"private=1", Authorization:"private", Referer:origin + "/private"};
  assert.deepEqual(await call("/api/cart?id=a%20b", auth), {
    status:404, data:{calls:1, pathname:"/api/cart", search:"?id=a%20b", body:null, headers:[]}
  });
  assert.deepEqual(await call("/api/cart", {...auth, ...post}, JSON.stringify("a".repeat(65534))), {
    status:201, data:{calls:2, pathname:"/api/cart", search:"", body:65534, headers:[["content-type","application/json"]]}
  });
});

test("bad modules never signal ready", async t => {
  for (const code of ["throw Error('private')", "export default 123", "process.exit(0)",
    "import '../src/app.js'; export default () => Response.json({})"]) {
    const root = fixture(t, code);
    await assert.rejects(startApi(root, join(root, "node_modules")), error => !error.message.includes("private"));
  }
});

test("a lost or stuck worker ends the preview", t => {
  for (const code of ["process.exit(0)", "await new Promise(() => {})"]) {
    const root = fixture(t, "export default async () => { " + code + " }");
    const result = spawnSync(process.execPath, ["--input-type=module", "-e", `
      import {createServer, get} from "node:http";
      import {startApi} from "${new URL("./stack_api.mjs", import.meta.url).href}";
      const api = await startApi(process.cwd(), process.cwd() + "/node_modules");
      const s = createServer((req, res) => api.handle(req, res, req.url, "http://" + req.headers.host));
      s.listen(0, "127.0.0.1", () => {
        get("http://127.0.0.1:" + s.address().port + "/api/x", () => process.exit(2));
        process.stdout.write("started");
      });
    `], {cwd:root, timeout:8000, encoding:"utf8"});
    assert.equal(result.stdout, "started");
    assert.equal(result.stderr, "");
    assert.equal(result.status, 1);
  }
});

async function editable(t) {
  const root = fixture(t, "throw Error('must not read from disk')");
  const deps = join(root, "node_modules");
  const entry = join(root, "api/index.mjs");
  const source = `
    let calls = 0
    export default async req => {
      if (req.method === "DELETE") return new Response(null, {status:204})
      if (req.method === "PATCH") return Response.json({method:req.method, value:await req.json()})
      return Response.json({calls:++calls})
    }
  `;
  const api = await editableApi(root, deps, {entry, source});
  const server = createServer((req, res) => api.handle(req, res, req.url, origin));
  t.after(async () => {server.close(); await api.close();});
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  const origin = "http://127.0.0.1:" + server.address().port;
  const call = async (method="GET", body, headers={}) => {
    const res = await fetch(origin + "/api/count", {method, headers, body});
    return [res.status, res.status === 204 ? await res.text() : await res.json()];
  };
  assert.equal((await call())[0], 503);
  writeFileSync(entry, source);
  await api.publish(false);
  return {root, entry, api, origin, call};
}

test("edit mode admits only same-origin JSON PATCH and bodyless DELETE", async t => {
  const {origin, call} = await editable(t);
  const headers = {Origin:origin, "Content-Type":"application/json"};
  assert.deepEqual(await call("PATCH", '{"x":7}', headers), [200, {method:"PATCH",value:{x:7}}]);
  assert.deepEqual(await call("DELETE", undefined, {Origin:origin}), [204,""]);
  for (const args of [
    ["DELETE"], ["DELETE","{}",headers], ["DELETE",undefined,{Origin:"https://example.invalid"}],
    ["PATCH","{}"], ["PATCH","{}",{Origin:origin}], ["PATCH","invalid",headers],
    ["PATCH","{}",{...headers, Origin:"null"}], ["PATCH",undefined,headers], ["PUT","{}",headers]
  ]) assert.equal((await call(...args))[0], 403);
});

test("failed, busy and aborted updates keep the original API without replay", async t => {
  const {root, entry, api, origin, call} = await editable(t);
  const next = 'export default () => Response.json({new:true})';
  assert.deepEqual(await call(), [200,{calls:1}]);
  writeFileSync(join(root, "api/other.mjs"), "export default 1");
  const deps = join(root, "node_modules");
  symlinkSync(join(root, "src/app.js"), join(deps, "link.js"));
  writeFileSync(join(deps, "bad.mjs"), "import '../src/app.js'");
  for (const bad of [
    "throw Error('broken')", "export default =", "export default {}",
    'import "./other.mjs";' + next, 'import "../src/app.js";' + next,
    'import "../node_modules/bad.mjs";' + next, 'import "../node_modules/link.js";' + next
  ]) assert.equal(await api.stage(bad), false);

  // A PATCH already uploading must finish on the old worker.
  const incoming = Promise.withResolvers();
  const req = request(origin + "/api/count", {
    method:"PATCH", headers:{Origin:origin, "Content-Type":"application/json","Content-Length":"2",
      Expect:"100-continue"}
  }, async response => {
    let s = "";
    for await (const chunk of response) s += chunk;
    incoming.resolve(JSON.parse(s));
  });
  await once(req, "continue");
  assert.equal(await api.stage(next), false);
  req.end("{}");
  assert.deepEqual(await incoming.promise, {method:"PATCH",value:{}});
  assert.equal(await api.stage(next), true);
  assert.equal((await call())[0], 503);
  await api.abort();
  await api.publish(false);
  assert.deepEqual(await call(), [200,{calls:2}]);
  assert.equal(await api.stage(next), true);
  await assert.rejects(api.publish(true), /mismatch/);
  writeFileSync(entry, next);
  await api.publish(true);
  assert.deepEqual(await call(), [200,{new:true}]);
});

test("workspace TypeScript entry uses its verified nested npm installation", async t => {
  const root = fixture(t, "");
  const deps = join(root, "node_modules");
  const nestedDeps = join(root, "server/node_modules");
  const entry = join(root, "src/index.ts");
  const source = 'import value from "example"; const count: number = value; export default () => Response.json(count)';
  writeFileSync(entry, source);
  for (const dir of [deps, nestedDeps]) {
    const pkg = join(dir,"example");
    mkdirSync(pkg, {recursive:true});
    writeFileSync(join(pkg,"package.json"), '{"name":"example","type":"module","main":"index.js"}');
    writeFileSync(join(pkg,"index.js"), dir === deps ? "throw Error('wrong dependency')" : "export default 1");
  }
  const api = await editableApi(root, deps, {entry, source, nestedDeps, workspace:true});
  t.after(() => api.close());
  await api.publish(false);
  assert.equal(await api.stage("import './app.js'; " + source), false);
});

test("unconfirmed retirement never exposes the staged worker", async t => {
  const {api, entry, call} = await editable(t);
  const next = 'export default () => Response.json({replacement:true})';
  assert.equal(await api.stage(next), true);
  writeFileSync(entry, next);
  const retirement = Promise.withResolvers();
  const terminate = t.mock.method(Worker.prototype, "terminate", () => retirement.promise);
  try {
    const publishing = api.publish(true);
    assert.equal(terminate.mock.callCount(), 1);
    assert.equal((await call())[0], 503);
    retirement.reject(Error("unconfirmed termination"));
    await assert.rejects(publishing, /unconfirmed termination/);
    assert.equal((await call())[0], 503);
  } finally {
    terminate.mock.restore();
  }
});
