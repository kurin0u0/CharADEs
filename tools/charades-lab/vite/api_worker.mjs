// Trusted project code runs here, separate from the preview control pipe.
import {realpathSync} from "node:fs";
import {registerHooks} from "node:module";
import {join, sep} from "node:path";
import {fileURLToPath, pathToFileURL} from "node:url";
import {parentPort, workerData} from "node:worker_threads";
import {jsonBody, jsonType} from "./stack_api.mjs";

const api = join(workerData.root, "api");
const roots = [api, workerData.deps].map(directory => realpathSync(directory) + sep);
registerHooks({
  resolve(name, context, next) {
    const result = next(name, context);
    if (result.url.startsWith("node:")) return result;
    const file = realpathSync(fileURLToPath(result.url));
    if (!roots.some(dir => file.startsWith(dir))) throw Error("Unsupported API module");
    return result;
  }
});
const entry = (await import(pathToFileURL(join(api, "index.mjs")))).default;
const handle = typeof entry === "function" ? entry : entry.fetch.bind(entry);
parentPort.on("message", async ({id, url, method, body}) => {
  try {
    const init = method === "POST" ? {method, body, headers:{"Content-Type":"application/json"}} : {};
    const response = await handle(new Request(url, init));
    if (!(response instanceof Response) || !jsonType.test(response.headers.get("content-type")) ||
        response.redirected || response.status < 200 || response.status >= 500 ||
        (response.status >= 300 && response.status < 400)) throw Error();
    parentPort.postMessage({id, status:response.status, body:await jsonBody(response.body)});
  } catch {
    parentPort.postMessage({id, status:502});
  }
});
parentPort.postMessage("ready");
