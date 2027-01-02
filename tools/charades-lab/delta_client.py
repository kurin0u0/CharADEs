"""Test driver for the isolated listener. No configurable URL, real grant or replay."""

import http.client
import json


class Client:
    def __init__(self, server):
        self.server = server

    def request(self, op, data, extra=None, mime="application/json"):
        if isinstance(data, dict):
            data = json.dumps(data, ensure_ascii=False).encode()
        server = self.server
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=30)
        headers = {"X-Lab-Token": server.token, "Host": server.host,
                   "Origin": server.origin, "Content-Type": mime, **(extra or {})}
        path = "/" + op if op in ("action", "state") else "/preview-delta/" + op
        try:
            conn.request("GET" if op == "state" else "POST", path, data, headers)
            reply = conn.getresponse()
            if reply.getheader("Cache-Control") != "no-store":
                raise AssertionError("cacheable response")
            return reply.status, json.loads(reply.read())
        finally:
            conn.close()

    @staticmethod
    def ok(reply):
        code, payload = reply
        if code != 200:
            raise AssertionError(("HTTP", code))
        return payload

    def state(self):
        return self.ok(self.request("state", None))

    def post(self, op, **fields):
        return self.request(op, {"session": self.session, "revision": self.revision, **fields})

    def prepare(self):
        self.revision = self.state()["revision"]
        reply = self.ok(self.request("prepare", dict(revision=self.revision)))
        self.session, self.mount = reply["session"], reply["mount"]

    def prove(self, fault=None):
        # In-process synthetic controller evidence only. No HTTP client can create it.
        self.server.delta.loaded(self.mount, self.server.lab.runtime, fault)

    def mounted(self):
        self.prove()
        self.ok(self.post("mounted", mount=self.mount))

    def activate(self):
        self.ok(self.post("open", mount=self.mount))

    def open(self):
        self.prepare()
        self.mounted()
        self.activate()

    def binary(self, region="middle", frame=(1, 1, b"\xff\x00\x00"), pcm=bytes(640), extra=None):
        w, h, rgb = frame or (0, 0, b"")
        return self.request("turn", pcm + rgb, {
            "X-Lab-Session": self.session, "X-Lab-Revision": str(self.revision),
            "X-Lab-Delta-Region": region, "X-Lab-Width": str(w), "X-Lab-Height": str(h),
            **(extra or {}),
        }, "application/octet-stream")

    def turn(self, *args, **kwargs):
        return self.ok(self.binary(*args, **kwargs))

    def target(self, result):
        return self.ok(self.post("target", target_ref=result["target_ref"]))

    def publish(self, draft, **extra):
        return self.post("action", action="adopt_delta", draft_ref=draft["draft_ref"], **extra)

    def adopt(self, draft):
        return self.ok(self.publish(draft))

    def close(self):
        self.ok(self.request("close", {"session": self.session}))
