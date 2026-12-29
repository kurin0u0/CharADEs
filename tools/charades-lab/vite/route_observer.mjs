import {writeSync} from "node:fs";

export function endpoint(routes, method, url) {
  const actual = url.split("?", 1)[0].split("/");
  let found = -1;
  for (const [i, rule] of routes.entries()) {
    if (rule.method !== method) continue;
    const parts = rule.path.split("/");
    if (parts.length !== actual.length || !parts.every((part, j) =>
      part.startsWith(":") ? /^[\w.-]+$/.test(actual[j]) : part === actual[j])) continue;
    if (found !== -1) return -1;
    found = i;
  }
  return found;
}

export function observe({fd, routes}, version, method, url, status) {
  if (!Number.isInteger(status) || !(status >= 200 && status < 300 || status >= 400 && status < 500)) return;
  const index = endpoint(routes, method, url);
  if (index < 0) return;
  const record = Buffer.alloc(8);
  record.writeUInt32BE(version);
  record.writeUInt16BE(index, 4);
  record.writeUInt16BE(status, 6);
  // A full or closed observation channel must never cause a request to be retried.
  try { writeSync(fd, record); } catch {}
}
