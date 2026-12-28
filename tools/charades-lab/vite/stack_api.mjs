// Bridge one preview to a persistent Web API. Never pass a raw socket to the project.
import {Worker} from "node:worker_threads";

export const limit = 65536;
export const jsonType = /^application\/json(?:\s*;\s*charset\s*=\s*(?:utf-8|"utf-8"))?$/i;

export async function jsonBody(stream) {
  const chunks = [];
  let size = 0;
  for await (const chunk of stream) {
    size += chunk.byteLength;
    if (size > limit) throw Error();
    chunks.push(chunk);
  }
  const text = new TextDecoder("utf-8", {fatal:true}).decode(Buffer.concat(chunks));
  JSON.parse(text);
  return text;
}

async function read(req, route, origin) {
  const h = req.headersDistinct;
  const post = req.method === "POST";
  const path = route.split("?", 1)[0];
  if (h.host?.length !== 1 || "http://" + h.host[0] !== origin ||
      (h.origin && (h.origin.length !== 1 || h.origin[0] !== origin)) ||
      (post ? !h.origin : req.method !== "GET") ||
      Object.keys(h).some(key => key.startsWith("x-lab-")) ||
      h["transfer-encoding"] || h["content-encoding"] ||
      !/^\/api\/(?:[\w-]+(?:\.[\w-]+)*\/)*[\w-]*(?:\.[\w-]+)*$/.test(path) ||
      route.includes("#") || new URL(route, origin).pathname !== path) throw Error();
  const length = h["content-length"] || ["0"];
  if (length.length !== 1 || !/^\d{1,5}$/.test(length[0]) ||
      (post ? +length[0] < 1 || +length[0] > limit : +length[0] !== 0)) throw Error();
  if (!post) return {url:origin + route, method:req.method};
  if (h["content-type"]?.length !== 1 || !jsonType.test(h["content-type"][0])) throw Error();
  return {url:origin + route, method:req.method, body:await jsonBody(req)};
}

function reply(res, status, body = '{"error":"Request failed"}') {
  res.writeHead(status, {"Content-Type":"application/json; charset=utf-8", "Cache-Control":"no-store"});
  res.end(body);
}

export async function startApi(root, deps) {
  const worker = new Worker(new URL("./api_worker.mjs", import.meta.url), {
    workerData:{root, deps}, execArgv:[], stdin:true, stdout:true, stderr:true
  });
  worker.stdin.end();
  worker.stdout.resume();
  worker.stderr.resume();
  let running = false, closing = false, sequence = 0;
  const pending = new Map();
  const ready = Promise.withResolvers();

  function failed() {
    if (closing) return;
    if (running) process.exit(1); // The supervisor must revoke the whole preview.
    ready.reject(Error("API startup failed"));
  }
  worker.on("error", failed).on("exit", failed).on("messageerror", failed);
  worker.on("message", message => {
    if (closing) return;
    if (!running && message === "ready") {
      running = true;
      ready.resolve();
      return;
    }
    const call = pending.get(message?.id);
    if (!call) return failed();
    call.resolve(message);
  });
  const startup = setTimeout(failed, 4000);
  try {
    await ready.promise;
  } catch (error) {
    await close();
    throw error;
  } finally {
    clearTimeout(startup);
  }

  async function handle(req, res, route, origin) {
    let input;
    try {
      input = await read(req, route, origin);
    } catch {
      return reply(res, 403);
    }
    if (closing || pending.size >= 32) return reply(res, 503);
    const id = ++sequence;
    const call = Promise.withResolvers();
    pending.set(id, call);
    const timer = setTimeout(failed, 2500);
    try {
      worker.postMessage({...input, id});
      const {status, body} = await call.promise;
      reply(res, status, body);
    } finally {
      clearTimeout(timer);
      pending.delete(id);
    }
  }

  async function close() {
    closing = true;
    for (const call of pending.values()) call.resolve({status:503});
    await worker.terminate();
  }
  return {handle, close};
}
