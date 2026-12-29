"""One local, short-lived UI for the local-loop fixture. No arbitrary paths or external endpoints."""

import argparse
import json
import secrets
import subprocess
import time
import webbrowser
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from lab import Lab, LabError
from provider import LoopbackServer

ROOT = Path(__file__).resolve().parent
FILES = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/media.js": ("media.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
}


class LocalServer(LoopbackServer):
    daemon_threads = False
    touch_on_state = True

    def __init__(self, lab, handler=None):
        super().__init__(handler or Handler)
        self.lab = lab
        self.token = secrets.token_hex(32)
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = "http://" + self.host
        self.touched = time.monotonic()
        self.timeout = 1


def unique_fields(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate fields")
    return data


class Handler(BaseHTTPRequestHandler):
    files = FILES
    permissions = (
        "camera=(self), microphone=(self), display-capture=(self), on-device-speech-recognition=(self)"
    )
    private_state = False
    action_limit = 512

    def presentation_policy(self):
        return "style-src 'self';"

    def setup(self):
        super().setup()
        self.connection.settimeout(4)

    def log_message(self, *_):
        pass

    def reply(self, code, payload, kind="application/json"):
        if kind == "application/json":
            payload = json.dumps(payload, ensure_ascii=False)
        data = payload.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Permissions-Policy",
            self.permissions,
        )
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; "
            f"{self.presentation_policy()} connect-src 'self'; img-src 'self'; media-src 'self' blob:; base-uri 'none'; "
            "form-action 'none'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get_all("Host") != [self.server.host]:
            return self.reply(403, {"error": "仅限本机访问。"})
        if self.path == "/state":
            if self.private_state and not self.valid_token():
                return self.reply(403, {"error": "请刷新页面。"})
            if self.server.touch_on_state:
                self.server.touched = time.monotonic()
            return self.reply(200, self.server.lab.state())
        if self.path not in self.files:
            return self.reply(404, {"error": "无此资源。"})
        name, kind = self.files[self.path]
        if not (ROOT / name).is_file():
            return self.reply(404, {"error": "当前分支没有此页面。"})
        content = (ROOT / name).read_text(encoding="utf-8")
        if self.path == "/":
            content = content.replace("__LAB_TOKEN__", self.server.token)
        self.reply(200, content, kind)

    def valid_token(self):
        tokens = self.headers.get_all("X-Lab-Token", [])
        return len(tokens) == 1 and secrets.compare_digest(
            tokens[0].encode(), self.server.token.encode()
        )

    def valid_write(self, mime):
        return (
            self.headers.get_all("Host") == [self.server.host]
            and self.headers.get_all("Origin") == [self.server.origin]
            and len(self.headers.get_all("Content-Type", [])) == 1
            and self.headers.get_content_type() == mime
            and self.valid_token()
        )

    def body(self, maximum):
        lengths = self.headers.get_all("Content-Length", [])
        if (
            len(lengths) != 1
            or "Transfer-Encoding" in self.headers
            or len(lengths[0]) > 10
            or not lengths[0].isascii()
            or not lengths[0].isdecimal()
        ):
            raise ValueError
        size = int(lengths[0])
        if not 0 < size <= maximum:
            raise ValueError
        data = self.rfile.read(size)
        if len(data) != size:
            raise ValueError
        return data

    def do_POST(self):
        if self.path != "/action" or not self.valid_write("application/json"):
            return self.reply(403, {"error": "请求来源无效。请刷新页面。"})
        try:
            payload = json.loads(self.body(self.action_limit), object_pairs_hook=unique_fields)
            self.server.touched = time.monotonic()
            self.reply(200, self.server.lab.action(payload))
        except (ValueError, TimeoutError, RecursionError):
            self.reply(400, {"error": "请求格式无效。"})
        except LabError as exc:
            self.reply(409, {"error": str(exc)})
        except (subprocess.SubprocessError, OSError):
            self.reply(500, {"error": "Git 操作未能完成，请检查样例分支。"})


def serve(lab_class, factory, title):
    args = argparse.ArgumentParser()
    args.add_argument("--no-open", action="store_true")
    options = args.parse_args()
    lab = lab_class()
    try:
        with factory(lab) as server:
            print(f"CharADEs · {title}   {server.origin}/", flush=True)
            print("仅在本机运行。按 Ctrl+C 退出，闲置 60 分钟后自动关闭并清理临时样例。", flush=True)
            if not options.no_open:
                webbrowser.open(server.origin + "/")
            while time.monotonic() - server.touched < 3600:
                server.handle_request()
    except KeyboardInterrupt:
        pass
    finally:
        lab.close()


if __name__ == "__main__":
    serve(Lab, LocalServer, "Local loop")
