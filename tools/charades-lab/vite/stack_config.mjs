// Executed once, before any generated source is written. Project code must be trusted.
import { readFileSync, realpathSync, statSync } from "node:fs";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { registerHooks } from "node:module";

const root = process.cwd();
const {deps, packages} = JSON.parse(readFileSync(0, "utf8"));
const entry = pathToFileURL(join(root, "vite.config.mjs")).href;
const modules = pathToFileURL(deps + "/").href;
const output = process.stdout.write.bind(process.stdout);
process.stdout.write = process.stderr.write.bind(process.stderr);

function check(ok) {
  if (!ok) throw Error("Unsupported stack configuration");
}
function record(obj, keys) {
  check(obj && Object.getPrototypeOf(obj) === Object.prototype);
  if (keys) check(Object.keys(obj).every(key => keys.includes(key)));
  return obj;
}

registerHooks({
  resolve(specifier, context, next) {
    const result = next(specifier, context);
    check(result.url === entry || result.url.startsWith(modules) || result.url.startsWith("node:"));
    return result;
  }
});

const config = record((await import(entry)).default, ["define", "resolve", "optimizeDeps"]);
const resolution = record(config.resolve ?? {}, ["alias"]);
const optimizer = record(config.optimizeDeps ?? {}, ["include"]);
const include = optimizer.include ?? [];
check(Array.isArray(include) && include.length <= 32 && new Set(include).size === include.length);
for (const name of include) {
  check(packages.includes(name) && !["react", "react-dom", "vite"].includes(name));
}
const alias = [];
const src = join(root, "src");
for (const [find, target] of Object.entries(record(resolution.alias ?? {}))) {
  check(/^[@~](?:[\w-]+)?$/.test(find));
  check(typeof target === "string" && target === resolve(target) && realpathSync(target) === target);
  check((target === src || target.startsWith(src + "/")) && statSync(target).isDirectory());
  alias.push({find, replacement:target});
}
const define = {};
for (const [key, value] of Object.entries(record(config.define ?? {}))) {
  check(/^__[A-Z][A-Z_0-9]*__$/.test(key));
  const scalar = typeof value === "string" ? JSON.parse(value) : value;
  check(typeof scalar === "boolean" || typeof scalar === "string" || Number.isFinite(scalar));
  define[key] = JSON.stringify(scalar);
}
const options = JSON.stringify({alias, define, include});
check(Buffer.byteLength(options) <= 16384);
output(options + "\n");
