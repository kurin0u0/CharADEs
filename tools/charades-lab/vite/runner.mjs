// Invoked by project_vite.py, never by the target's package scripts.
import { randomBytes } from "node:crypto";
import { readFileSync, realpathSync } from "node:fs";
import { createRequire } from "node:module";
import { join, resolve } from "node:path";
import { createInterface } from "node:readline";
import react from "@vitejs/plugin-react";
import { build, createServer } from "vite";
import { dialogueBridge } from "./dialogue.mjs";
import { observe } from "./route_observer.mjs";

const root = process.cwd();
const deps = join(import.meta.dirname, "node_modules");
const cacheDir = join(realpathSync(process.env.HOME), "vite");
const base = "/" + randomBytes(16).toString("hex") + "/";
const nonce = randomBytes(20).toString("base64");
// Use exactly the same public entry points in the in-memory build and in dev.
const packages = ["react", "react/jsx-runtime", "react/jsx-dev-runtime", "react-dom", "react-dom/client"];
const require = createRequire(import.meta.url);
const alias = packages.map(name => ({find: new RegExp("^" + name + "$"), replacement: require.resolve(name)}));
let stack;
const input = createInterface({ input: process.stdin, crlfDelay: Infinity });
const lines = input[Symbol.asyncIterator]();
const receive = async () => JSON.parse((await lines.next()).value);
const send = value => process.stdout.write(value + "\n");

function check(ok) {
  if (!ok) throw new Error("Invalid preview input");
}

function source(name) {
  check(name === "index.html" ||
    /^src\/(?:[\w][\w.-]*\/)*[\w][\w.-]*\.(?:css|[jt]sx?)$/.test(name));
  const file = resolve(root, name);
  check(realpathSync(file) === file);
  return file;
}

function validateResources(files) {
  // Vite can read @import, CSS Modules and asset references outside the load hook.
  // Support self-contained CSS imported by JS. Check the initial and every candidate snapshot.
  for (const [file, text] of files) {
    if (file.endsWith(".html")) {
      // This adapter accepts local module entries, without separate HTML assets.
      check(!/<(?:link|img|source|video|audio|object|image|embed|iframe|style)\b|\b(?:href|poster|srcset)\s*=/i.test(text));
      const entries = [...text.matchAll(/\bsrc\s*=\s*["'](?:\.\/|\/)?(src\/[\w.\/-]+)["']/gi)];
      check(entries.length > 0 && entries.length === (text.match(/\bsrc\s*=/gi) || []).length);
      for (const [, name] of entries) check(files.has(source(name)));
    }
    if (file.endsWith(".css") || file.endsWith(".html")) {
      check(!file.endsWith(".module.css") && !/@import|(?:url|image-set)\s*\(/i.test(text));
    }
    // Vite can expand these before normal module resolution, including in HTML scripts.
    check(!/\bnew\s+URL\s*\(|\bimport\s*\.\s*meta\s*\.\s*glob\b/.test(text));
  }
}

function overlay(current, changes, fromDisk) {
  const next = new Map(current);
  for (const [name, text] of Object.entries(changes)) {
    const file = source(name);
    check(name !== "index.html" && current.has(file) && typeof text === "string");
    if (fromDisk) check(readFileSync(file, "utf8") === text);
    next.set(file, text);
  }
  validateResources(next);
  return next;
}

// Serve only the last published version. The worktree may be between renames.
function snapshots(getFiles, seen) {
  return {
    name: "charades-snapshot",
    enforce: "pre",
    resolveId(id, importer) {
      if (stack && getFiles().has(importer)) {
        // Bare imports must be explicit. Never treat the API or config as client modules.
        if (id.startsWith(".")) {
          const path = resolve(importer, "..", id);
          check(path.startsWith(join(root, "src/")));
        } else if (id.startsWith("/")) {
          check(id.startsWith("/src/") || id.startsWith(join(root, "src/")) ||
            id === "/@react-refresh" || id === "/@vite/client" || alias.some(a => id === a.replacement) ||
            ["client", "env"].some(n => id === "/@fs" + deps + "/vite/dist/client/" + n + ".mjs"));
        } else {
          check(packages.includes(id) || stack.include.includes(id) || id === "vite/modulepreload-polyfill" ||
            id === "index.html");
        }
      }
      if (getFiles().has(importer) && /^(react|react-dom)(\/|$)/.test(id)) check(packages.includes(id));
    },
    load(id) {
      if (getFiles().has(id)) {
        seen?.add(id);
        return getFiles().get(id);
      }
      if (id.startsWith("/") && !id.startsWith(cacheDir + "/") &&
          !id.startsWith(deps + "/") && !(stack && id.startsWith(stack.deps + "/")) && !id.startsWith("/@")) {
        throw new Error("Unsupported module");
      }
    }
  };
}

const common = {
  root, configFile: false, envDir: false, publicDir: false, devtools: false,
  logLevel: "silent", clearScreen: false, resolve: { alias },
  css: { postcss: { plugins: [] } }
};

async function compile(files, changes) {
  const candidate = overlay(files, changes, false);
  const seen = new Set();
  await build({
    ...common,
    cacheDir: join(process.env.HOME, "check"),
    plugins: [snapshots(() => candidate, seen), react()],
    build: { write: false, minify: false, reportCompressedSize: false }
  });
  for (const name of Object.keys(changes)) check(seen.has(source(name)));
  send("ok");
}

function routes(origin, getFiles, api) {
  const internals = new Set(["@vite/client", "@react-refresh", "@fs" + deps + "/vite/dist/client/env.mjs"]);
  const optimized = "@fs" + cacheDir + "/deps/";
  return {
    name: "charades-loopback",
    enforce: "pre",
    configureServer(server) {
      const host = () => "127.0.0.1:" + server.httpServer.address().port;
      const local = req => req.headers.host === host() && req.headers.origin === "http://" + host();
      server.httpServer.prependListener("upgrade", (req, socket) => {
        if (!local(req) || req.url.split("?")[0] !== base) socket.destroy();
      });
      server.middlewares.use(async (req, res, next) => {
        const deny = () => { res.statusCode = 403; res.end(); };
        if (req.headers.host !== host() ||
            (req.headers.origin !== undefined && !local(req)) || !req.url.startsWith(base)) return deny();
        try {
          const path = req.url.slice(base.length);
          const isApi = api && path.startsWith("api/");
          if (!isApi && req.method !== "GET") return deny();
          const [raw, ...rest] = req.url.slice(base.length).split("?");
          const name = decodeURIComponent(raw);
          if (!isApi && rest.length && (rest.length > 1 || !/^(t=\d+|v=[\w-]+)$/.test(rest[0]))) return deny();
          res.setHeader("Content-Security-Policy", [
            "default-src 'none'", "base-uri 'none'", "form-action 'none'", "worker-src 'none'",
            "frame-ancestors " + origin, "script-src 'self' 'nonce-" + nonce + "'",
            "style-src 'self' 'unsafe-inline'", "img-src 'self' data:", "connect-src 'self' ws://" + host()
          ].join("; "));
          res.setHeader("Referrer-Policy", "no-referrer");
          res.setHeader("X-Content-Type-Options", "nosniff");
          res.setHeader("Cache-Control", "no-store");
          if (isApi) return await api.handle(req, res, "/" + path, "http://" + host());
          if (!name || name === "index.html") {
            const html = getFiles().get(join(root, "index.html"));
            const body = await server.transformIndexHtml("/index.html", html);
            res.setHeader("Content-Type", "text/html; charset=utf-8");
            return res.end(body);
          }
          // Only Vite's own client and optimized React chunks go through its normal middleware.
          if (internals.has(name) ||
              (name.startsWith(optimized) && /^[\w.-]+\.js$/.test(name.slice(optimized.length)))) {
            return next();
          }
          if (name !== raw || !name.startsWith("src/") || !getFiles().has(source(name))) return deny();
          const result = await server.transformRequest("/" + req.url.slice(base.length));
          if (!result) return deny();
          res.setHeader("Content-Type", "text/javascript; charset=utf-8");
          res.end(result.code);
        } catch {
          deny();
        }
      });
    }
  };
}

// Existing apps often use fetch("/api/items") with a Vite proxy. Keep those
// calls inside the random preview path. Never expose /api directly on the port.
function installApiBase(prefix) {
  const send = window.fetch.bind(window);
  window.fetch = (input, init) => {
    if (typeof input === "string" && input.startsWith("/api/")) {
      const path = input.split(/[?#]/, 1)[0];
      if (/^\/api\/[\w./-]+$/.test(path) && new URL(input, location.origin).pathname === path) {
        input = prefix + input.slice(1);
      }
    }
    return send(input, init);
  };
}

function apiBase() {
  return {
    name: "charades-local-api",
    transformIndexHtml() {
      return [{tag:"script", attrs:{nonce}, injectTo:"head-prepend",
        children:"(" + installApiBase.toString() + ")(" + JSON.stringify(base) + ");"}];
    }
  };
}

async function serve(files, origin, dialogue, sink) {
  check(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin));
  const current = () => files;
  let api;
  let version = 0;
  const routeApi = stack ? {async handle(req, res, route, host) {
    const atStart = version;
    const status = await api.handle(req, res, route, host);
    if (sink && atStart && atStart === version) observe(sink, version, req.method, route, status);
  }} : null;
  const server = await createServer({
    ...common, cacheDir, base, html: { cspNonce: nonce },
    plugins: [routes(origin, current, routeApi), snapshots(current), react(),
      sink && apiBase(),
      dialogue && dialogueBridge(origin, nonce)],
    optimizeDeps: { noDiscovery: true, include: packages.concat(stack?.include ?? []) },
    server: {
      host: "127.0.0.1", port: 0, strictPort: true, cors: false, watch: null, open: false,
      fs: { strict: "extended", allow: [...files.keys(), cacheDir] }
    }
  });
  try {
    if (stack) {
      const {startApi, editableApi} = await import("./stack_api.mjs");
      api = stack.edit ? await editableApi(root, stack.deps, stack.edit) : await startApi(root, stack.deps);
    }
    await server.listen();
    send("http://127.0.0.1:" + server.httpServer.address().port + base);
    for (;;) {
      const { value, done } = await lines.next();
      if (done) break;
      const message = JSON.parse(value);
      if ("stageApi" in message) {
        check(stack?.edit && Object.keys(message).length === 1);
        send(await api.stage(message.stageApi) ? "staged" : "rejected");
        continue;
      }
      if ("abortApi" in message) {
        check(stack?.edit && message.abortApi === true && Object.keys(message).length === 1);
        await api.abort();
        send("ok");
        continue;
      }
      const {changes, publishApi} = message;
      check(publishApi === undefined || (publishApi === true && stack?.edit));
      const next = overlay(files, changes, true);
      if (stack?.edit) await api.publish(publishApi === true);
      version++;
      files = next;
      for (const name of Object.keys(changes)) server.watcher.emit("change", source(name));
      send("ok");
    }
  } finally {
    await api?.close();
    await server.close();
  }
}

try {
  const payload = await receive();
  const { files, changes, origin } = payload;
  stack = payload.stack;
  if (stack) {
    common.define = stack.edit?.workspace ?
      {...stack.define, "import.meta.env.VITE_API_URL": JSON.stringify(base)} : stack.define;
    common.resolve.alias = [...alias, ...stack.alias];
  }
  const initial = new Map(files.map(source).map(file => [file, readFileSync(file, "utf8")]));
  check(initial.has(join(root, "index.html")));
  validateResources(initial);
  if (process.argv[2] === "check") await compile(initial, changes);
  else if (process.argv[2] === "serve") await serve(initial, origin, payload.dialogue === true, payload.observe);
  else check(false);
} catch {
  process.exitCode = 1;
} finally {
  input.close();
}
