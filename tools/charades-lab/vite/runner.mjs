// Invoked by project_vite.py, never by the target's package scripts.
import { randomBytes } from "node:crypto";
import { readFileSync, realpathSync } from "node:fs";
import { createRequire } from "node:module";
import { join, resolve } from "node:path";
import { createInterface } from "node:readline";
import react from "@vitejs/plugin-react";
import { build, createServer } from "vite";

const root = process.cwd();
const deps = join(import.meta.dirname, "node_modules");
const cacheDir = join(realpathSync(process.env.HOME), "vite");
const base = "/" + randomBytes(16).toString("hex") + "/";
const nonce = randomBytes(20).toString("base64");
// Use exactly the same public entry points in the in-memory build and in dev.
const packages = ["react", "react/jsx-runtime", "react/jsx-dev-runtime", "react-dom", "react-dom/client"];
const require = createRequire(import.meta.url);
const alias = packages.map(name => ({find: new RegExp("^" + name + "$"), replacement: require.resolve(name)}));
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
      if (getFiles().has(importer) && /^(react|react-dom)(\/|$)/.test(id)) check(packages.includes(id));
    },
    load(id) {
      if (getFiles().has(id)) {
        seen?.add(id);
        return getFiles().get(id);
      }
      if (id.startsWith("/") && !id.startsWith(cacheDir + "/") &&
          !id.startsWith(deps + "/") && !id.startsWith("/@")) {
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

function routes(origin, getFiles) {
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
        if (req.method !== "GET" || req.headers.host !== host() ||
            (req.headers.origin !== undefined && !local(req)) || !req.url.startsWith(base)) return deny();
        try {
          const [raw, ...rest] = req.url.slice(base.length).split("?");
          const name = decodeURIComponent(raw);
          if (rest.length && (rest.length > 1 || !/^(t=\d+|v=[\w-]+)$/.test(rest[0]))) return deny();
          res.setHeader("Content-Security-Policy", [
            "default-src 'none'", "base-uri 'none'", "form-action 'none'", "worker-src 'none'",
            "frame-ancestors " + origin, "script-src 'self' 'nonce-" + nonce + "'",
            "style-src 'self' 'unsafe-inline'", "img-src 'self' data:", "connect-src 'self' ws://" + host()
          ].join("; "));
          res.setHeader("Referrer-Policy", "no-referrer");
          res.setHeader("X-Content-Type-Options", "nosniff");
          res.setHeader("Cache-Control", "no-store");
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

async function serve(files, origin) {
  check(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin));
  const current = () => files;
  const server = await createServer({
    ...common, cacheDir, base, html: { cspNonce: nonce },
    plugins: [routes(origin, current), snapshots(current), react()],
    optimizeDeps: { noDiscovery: true, include: packages },
    server: {
      host: "127.0.0.1", port: 0, strictPort: true, cors: false, watch: null, open: false,
      fs: { strict: "extended", allow: [...files.keys(), cacheDir] }
    }
  });
  try {
    await server.listen();
    send("http://127.0.0.1:" + server.httpServer.address().port + base);
    for (;;) {
      const { value, done } = await lines.next();
      if (done) break;
      const { changes } = JSON.parse(value);
      files = overlay(files, changes, true);
      for (const name of Object.keys(changes)) server.watcher.emit("change", source(name));
      send("ok");
    }
  } finally {
    await server.close();
  }
}

try {
  const { files, changes, origin } = await receive();
  const initial = new Map(files.map(source).map(file => [file, readFileSync(file, "utf8")]));
  check(initial.has(join(root, "index.html")));
  validateResources(initial);
  if (process.argv[2] === "check") await compile(initial, changes);
  else if (process.argv[2] === "serve") await serve(initial, origin);
  else check(false);
} catch {
  process.exitCode = 1;
} finally {
  input.close();
}
