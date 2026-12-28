// Trusted project code runs here, separate from the preview control pipe.
import {realpathSync} from "node:fs";
import {registerHooks, stripTypeScriptTypes} from "node:module";
import {dirname, join, sep} from "node:path";
import {fileURLToPath, pathToFileURL} from "node:url";
import {parentPort, workerData} from "node:worker_threads";
import {jsonBody, jsonType} from "./stack_api.mjs";

const {root, deps, edit} = workerData;
const api = join(root, "api");
const entry = pathToFileURL(edit ? edit.entry : join(api, "index.mjs")).href;
const roots = [deps, edit ? edit.nestedDeps : api].filter(Boolean).map(directory => {
  if (realpathSync(directory) !== directory) throw Error("API dependency path changed");
  return directory + sep;
});
// Nested npm packages are in the source checkout. Resolve bare names as the
// server workspace would, while loading only the accepted worktree entry.
const parentURL = edit?.nestedDeps && pathToFileURL(join(dirname(edit.nestedDeps), "index.mjs")).href;
registerHooks({
  resolve(name, context, next) {
    const bare = /^(?:@[\w.-]+\/)?[\w-][\w.-]*(?:\/|$)/.test(name);
    const result = next(name, parentURL && context.parentURL === entry && bare ?
      {...context, parentURL} : context);
    if (edit && name === entry && result.url !== entry) throw Error("API entry path changed");
    if (result.url.startsWith("node:") || result.url === entry) return result;
    const file = realpathSync(fileURLToPath(result.url));
    if (!roots.some(dir => file.startsWith(dir))) throw Error("Unsupported API module");
    return result;
  },
  load(url, context, next) {
    if (!edit || url !== entry) return next(url, context);
    // The candidate is not on disk yet. Never fall back to an earlier revision.
    const source = edit.entry.endsWith(".ts") ? stripTypeScriptTypes(edit.source) : edit.source;
    return {shortCircuit:true, format:"module", source};
  }
});
const app = (await import(entry)).default;
const handle = typeof app === "function" ? app : app.fetch.bind(app);
parentPort.on("message", async ({id, url, method, body}) => {
  try {
    const init = body === undefined ? {method} : {method, body, headers:{"Content-Type":"application/json"}};
    const response = await handle(new Request(url, init));
    if (!(response instanceof Response) || response.redirected) throw Error();
    if (edit && response.status === 204 && response.body === null) {
      parentPort.postMessage({id, status:204});
      return;
    }
    if (!jsonType.test(response.headers.get("content-type")) ||
        response.status < 200 || response.status >= 500 ||
        (response.status >= 300 && response.status < 400)) throw Error();
    parentPort.postMessage({id, status:response.status, body:await jsonBody(response.body)});
  } catch {
    parentPort.postMessage({id, status:502});
  }
});
parentPort.postMessage("ready");
