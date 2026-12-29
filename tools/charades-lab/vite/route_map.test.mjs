import assert from "node:assert/strict";
import test from "node:test";
import { routeMap } from "./route_map.mjs";

function scan(source, files = {}, vite = ".") {
  const api = "backend/src/serve.ts";
  return routeMap({files:{...files, [api]:source}, api, vite});
}
const server = `import { Hono as Router } from "hono";
  import type { Context } from "./types";
  const app = new Router<{Env:Context}>()
    .use("*", cors())
    .get("/api/jobs", list)
    .post("/api/jobs", create)
    .patch("/api/jobs/:id", update)
    .delete("/api/jobs/:id", remove);
  export default app;`;

test("typed Hono client over relative imports, parameter segments and method-specific edges", () => {
  const routes = scan(server, {
    "web/src/api.ts":`
      import { hc as make } from "hono/client";
      const base = import.meta.env.VITE_API_URL ?? "";
      export const client = make<AppType>(base);`,
    "web/src/App.tsx":`
      import { client as rpc } from "./api.ts";
      rpc.api.jobs.$get();
      rpc.api.jobs.$post({});
      rpc.api.jobs[":id"].$patch({});
      rpc.api.jobs[":id"].$delete({});
      export default () => <div>Tasks</div>;`
  }, "web");
  const callers = [{page:"/",file:"web/src/App.tsx"}];
  assert.deepEqual(routes, [
    {method:"GET",path:"/api/jobs",callers},
    {method:"POST",path:"/api/jobs",callers},
    {method:"PATCH",path:"/api/jobs/:id",callers},
    {method:"DELETE",path:"/api/jobs/:id",callers}
  ]);
});

test("single package, fetch methods, no request values; only the exported app", () => {
  const result = scan(`
    import {Hono} from "hono";
    const other = new Hono();
    other.post("/api/inactive", handler);
    const app = new Hono();
    app.get("/api/stock", list);
    // app.delete("/api/stock", remove);
    app.post("/api/stock", change);
    export default async function handle(request) { return app.fetch(request); }`, {
    "src/main.jsx":`import App from "@/App.jsx"; render(<App/>);`,
    "src/App.jsx":`
      fetch(import.meta.env.BASE_URL + 'api/stock?lookup=ignored', {credentials:"omit"});
      fetch(import.meta.env.BASE_URL + 'api/stock', {method:'POST',body:raw});
      fetch('/api/stock');`
  });
  const callers = [{page:"/",file:"src/App.jsx"}];
  assert.deepEqual(result, [
    {method:"GET",path:"/api/stock",callers},
    {method:"POST",path:"/api/stock",callers}
  ]);
});

test("named fetch wrapper includes only the API namespace, never diagnostic or UI paths", () => {
  const result = scan(`
    import {Hono} from 'hono';
    const app = new Hono().get('/', home).get('/status', ok).post('/api/test', data);
    async function handle(req) { return app.fetch(req); }
    export default handle;`);
  assert.deepEqual(result, [{method:"POST",path:"/api/test",callers:[]}]);
});

test("React Router elements propagate page paths to the correct imported modules", () => {
  const routes = scan(server, {
    "src/main.jsx":`import { Route as Page } from "react-router-dom";
      import Jobs from "./pages/Jobs";
      import Detail from "./Details";
      render(<><Page path="/jobs" element={<Jobs/>}/><Page path="/jobs/:id" Component={Detail}/></>);`,
    "src/pages/Jobs.jsx":`import {get} from "../service"; export default () => get();`,
    "src/service.ts":`export function get() { return fetch("/api/jobs") }`,
    "src/Details.jsx":"export default () => fetch(`/api/jobs/${id}`, {method:'PATCH'})"
  });
  assert.deepEqual(routes[0].callers, [{page:"/jobs",file:"src/service.ts"}]);
  assert.deepEqual(routes[2].callers, [{page:"/jobs/:id",file:"src/Details.jsx"}]);
});

test("comments, strings, unrelated clients, remote hosts, shadowed bindings and opaque methods are not edges", () => {
  const routes = scan(server, {
    "src/api.ts":`import {hc} from "hono/client"; export const rpc = hc("");`,
    "src/App.tsx":`import {rpc} from "./api";
      // fetch('/api/jobs')
      const message = "rpc.api.jobs.$get()";
      function other(rpc,fetch) { rpc.api.jobs.$get(); fetch('/api/jobs'); }
      obj.api.jobs.$get(); fetch("https://example.org/api/jobs");
      fetch("/api/jobs", options); fetch("/api/jobs", {method:getMethod()});
      fetch("/api/jobs", {method:"POST", ...options});
      fetch('/api/jobs', {method:"PUT"});`
  });
  assert(routes.every(route => route.callers.length === 0));
});

test("overlapping route patterns have no unique caller, unknown paths are ignored", () => {
  const routes = scan(`import {Hono} from "hono";
    export default new Hono().get('/api/stock/:id', a).get('/api/stock/search', b);`, {
    "src/main.js":`fetch('/api/stock/search'); fetch('/api/missing');`
  });
  assert.equal(routes.length,2);
  assert(routes.every(route => !route.callers.length));
});

test("unsupported exports, local runtime imports, syntax errors and overfull maps fail closed", () => {
  for (const source of [
    server.replace("export default app", "export default new Map()"),
    server.replace("from \"hono\"", "from \"other\""),
    server.replace("import type", "import"),
    server + 'import "./unrelated";',
    server + 'import("./unrelated");',
    server + 'const invalid = ;',
    server + Array.from({length:61}, (_, i) => `app.get("/api/row${i}", f);`).join("")
  ]) assert.throws(() => scan(source));
});

test("limits caller evidence and excludes stale entry files, type-only imports and ambiguous templates", () => {
  const routes = scan(server, {
    "src/main.tsx":`import App from './App'; import {type T} from './types'; render(<App />);`,
    "src/App.tsx":`export default () => fetch("/api/jobs")`,
    "src/old.ts":`fetch("/api/jobs")`,
    "src/types.ts":`export type T = string; fetch("/api/jobs")`
  });
  assert.deepEqual(routes[0].callers, [{page:"/",file:"src/App.tsx"}]);
  assert.throws(() => scan(server, Object.fromEntries(Array.from({length:17},
    (_,i) => ["src/page"+i+".js", "fetch('/api/jobs')"]))));
  const overlapping = scan(`import {Hono} from "hono";
    export default new Hono().get('/api/stock/:id', a).get('/api/stock/search', b);`, {
    "src/main.js":"fetch(`/api/stock/${id}`)"
  });
  assert(overlapping.every(route => !route.callers.length));
});

test("a declared entry and a static src alias exclude obsolete screens without loading project config", () => {
  const api="worker/src/api.ts", entry="src/start.jsx";
  const files={
    [api]:server,
    [entry]:"import Page from '@/Queue'; render(<Page/>);",
    "src/Queue.tsx":"fetch('/api/jobs')",
    "src/main.jsx":"fetch('/api/jobs', {method:'POST'})",
  };
  const config="import {resolve} from 'node:path'; throw Error('never evaluate');" +
    "export default {resolve:{alias:{'@':resolve(import.meta.dirname,'src')}}}";
  const result = routeMap({files, entry, api, vite:".", config});
  assert.deepEqual(result[0].callers,[{file:"src/Queue.tsx", page:"/"}]);
  assert.deepEqual(result[1].callers,[]);
  assert(routeMap({files,entry,api,vite:"."}).every(route => !route.callers.length));
});
