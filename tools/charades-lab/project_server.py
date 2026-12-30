"""Local project entry point. The repository is selected only at launch."""

import argparse
import json
import threading
import time
import webbrowser
from contextlib import nullcontext
from pathlib import Path
from typing import ClassVar

import realtime
from project import ProjectLab
from project_git import Project
from project_vite import check_runtime, configure
from provider import LabError
from serve import LocalServer, unique_fields
from speech_server import SpeechHandler, load_decoder
from visual import MAX_EDGE


class ProjectHandler(SpeechHandler):
    @property
    def action_limit(self):
        return 32768 if self.server.lab.stream_notes else 2048

    def do_POST(self):
        try:
            return super().do_POST()
        finally:
            if self.path == "/action" and self.server.room:
                self.server.room.invalidate()

    def do_GET(self):
        if self.path == "/state" and self.server.room:
            self.server.room.invalidate()
        return super().do_GET()

    def presentation_policy(self):
        if self.server.lab.vite:
            return "frame-src http://127.0.0.1:*; style-src 'self';"
        # srcdoc inherits this policy in addition to the stricter preview policy.
        return (
            f"frame-src 'self'; style-src 'self' 'nonce-{self.server.lab.style_nonce}';"
        )

    files: ClassVar = {
        "/": ("project.html", "text/html"),
        "/project.js": ("project.js", "text/javascript"),
        "/visual.js": ("visual.js", "text/javascript"),
        "/spoken_progress.js": ("spoken_progress.js", "text/javascript"),
        "/realtime.js": ("realtime.js", "text/javascript"),
        "/realtime.css": ("realtime.css", "text/css"),
        "/dialogue.js": ("dialogue.js", "text/javascript"),
        "/dialogue_audio.js": ("dialogue_audio.js", "text/javascript"),
        "/recall.js": ("recall.js", "text/javascript"),
        "/dialogue_frame.js": ("dialogue_frame.js", "text/javascript"),
        "/dialogue.css": ("dialogue.css", "text/css"),
        "/project.css": ("project.css", "text/css"),
        "/style.css": ("style.css", "text/css"),
        "/mic.js": ("mic.js", "text/javascript"),
        "/recorder.js": ("recorder.js", "text/javascript"),
    }


class VisualHandler(ProjectHandler):
    permissions = "camera=(), microphone=(self), display-capture=(self)"

    def _number(self, name):
        (value,) = self.headers.get_all(name, [])
        if len(value) > 16 or not value.isascii() or not value.isdecimal():
            raise ValueError
        return int(value)

    def do_POST(self):
        if self.path.startswith("/realtime/"):
            try:
                return realtime.handle(self)
            except (BrokenPipeError, ConnectionResetError):
                # The browser aborts pending caption requests on retry or close.
                self.close_connection = True
                return None
        if self.server.lab.dialogue and self.path in {"/dialogue", "/utterance"}:
            return self._dialogue()
        if self.path != "/visual-draft" or not self.server.lab.visual:
            return super().do_POST()
        if not self.valid_write("application/octet-stream"):
            return self.reply(403, {"error": "请求来源或图像类型无效。"})
        try:
            revision = self._number("X-Lab-Revision")
            width = self._number("X-Lab-Width")
            height = self._number("X-Lab-Height")
            if "Content-Encoding" in self.headers or not (
                1 <= width <= MAX_EDGE and 1 <= height <= MAX_EDGE
            ):
                raise ValueError
            size = width * height * 3
            if self._number("Content-Length") != size:
                raise ValueError
            pixels = self.body(size)
            self.server.touched = time.monotonic()
            state = self.server.lab.action(
                {"action": "draft", "revision": revision}, image=(width, height, pixels)
            )
        except (ValueError, TimeoutError):
            return self.reply(400, {"error": "选区尺寸、长度或版本无效。"})
        except LabError as exc:
            return self.reply(409, {"error": str(exc)})
        self.reply(200, state)

    def _dialogue(self):
        speech = self.path == "/utterance"
        if not self.valid_write(
            "application/octet-stream" if speech else "application/json"
        ):
            return self.reply(403, {"error": "请求来源或内容类型无效。"})
        try:
            if "Content-Encoding" in self.headers:
                raise ValueError
            revision = self._number("X-Lab-Revision")
            if speech:
                pcm = self.body(256000)
                if len(pcm) % 2:
                    raise ValueError
                result = self.server.lab.utterance(revision, pcm, self.server.decode)
            else:
                data = json.loads(
                    self.body(8192).decode(), object_pairs_hook=unique_fields
                )
                text, focus = dialogue_input(data)
                result = self.server.lab.converse(revision, text, focus)
        except (ValueError, RecursionError, TimeoutError):
            return self.reply(400, {"error": "对话内容或版本格式无效。"})
        except LabError as exc:
            return self.reply(409, {"error": str(exc)})
        self.server.touched = time.monotonic()
        self.reply(200, result)


def dialogue_input(data):
    def valid(value, limit):
        return (
            isinstance(value, str)
            and value.isprintable()
            and 0 < len(value) <= limit
            and value.strip()
        )

    if not isinstance(data, dict) or set(data) != {"transcript", "context"}:
        raise ValueError
    text, context = data["transcript"], data["context"]
    if (
        not valid(text, 500)
        or not isinstance(context, dict)
        or set(context) != {"width", "height", "focus"}
    ):
        raise ValueError
    if not all(
        type(n) is int and 1 <= n <= 640 for n in (context["width"], context["height"])
    ):
        raise ValueError
    focus = context["focus"]
    if focus is not None and not (
        isinstance(focus, dict)
        and set(focus) == {"kind", "label"}
        and focus["kind"] in ("button", "heading", "link", "field")
        and valid(focus["label"], 48)
    ):
        raise ValueError
    return text.strip(), focus


class ProjectServer(LocalServer):
    def __init__(self, lab, decode, model=None, *, captions=None, relisten=None):
        if relisten is not None and captions is None:
            raise ValueError("本机复听需要流式字幕。")
        if captions is not None and lab.realtime != "local":
            raise ValueError("流式字幕仅支持本机模式。")
        lab.stream_notes = captions is not None
        lab.mandarin_relisten = relisten is not None
        lab.local_draft = getattr(model, "draft", None) if lab.stream_notes else None
        lab.clarifier = getattr(model, "clarify", None) if lab.stream_notes else None
        if getattr(lab, "hands_free", False) and not (lab.vite and lab.stream_notes and callable(lab.clarifier)):
            raise ValueError("口述审批需要本机字幕和澄清模式。")
        capture = lab.visual or lab.dialogue or lab.realtime
        self.room = None
        super().__init__(lab, VisualHandler if capture else ProjectHandler)
        self.decode = decode
        if lab.realtime:
            lock = threading.Lock()

            def recognize(pcm):
                with lock:
                    return decode(pcm)

            self.decode = recognize
            self.room = realtime.Room(lab, recognize, model, captions=captions, relisten=relisten)
        lab.origin = self.origin
        # Periodic health checks must not extend an idle preview indefinitely.
        self.touch_on_state = not lab.vite

    def server_close(self):
        if self.room:
            self.room.close()
        super().server_close()


def _provider(name):
    if name == "openai":
        from realtime_openai import openai_model

        return openai_model()
    if name == "local":
        from realtime_local import local_model

        return local_model()
    return nullcontext()


def main(argv=None):
    parser = argparse.ArgumentParser(description="CharADEs 本机项目口述")
    parser.add_argument(
        "--repo",
        type=Path,
        default=Path(__file__).resolve().parents[2],
        help="可信本地 Git 仓库根目录，默认使用 CharADEs",
    )
    parser.add_argument(
        "--no-open", action="store_true", help="仅打印地址，不打开浏览器"
    )
    conversation = parser.add_mutually_exclusive_group()
    conversation.add_argument(
        "--realtime",
        choices=("local", "openai"),
        default="",
        help="预览中看图对话，local 用本机模型，openai 需要单独授权及 API 额度",
    )
    conversation.add_argument(
        "--dialogue", action="store_true", help="允许在 Vite 预览中开启本机实时语音对话"
    )
    parser.add_argument(
        "--visual",
        action="store_true",
        help="允许框选一帧，单独确认后交给 Codex 生成 Spec",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--discover-stack", action="store_true",
        help="从可信 npm 仓库识别 Vite、Hono 和页面调用，不运行项目启动脚本",
    )
    mode.add_argument(
        "--stack",
        metavar="DIR",
        help="执行受信项目的 Vite 配置、npm 依赖和本地 Node API",
    )
    mode.add_argument(
        "--vite", metavar="DIR", help="运行可信 React 应用，路径相对 Git 根目录"
    )
    parser.add_argument(
        "--edit-api",
        metavar="FILE",
        help="与 --stack 同用，选择允许编辑的 Web API 入口",
    )
    parser.add_argument("--stream-notes", action="store_true", help="启用本机流式字幕与思考停顿")
    parser.add_argument("--hands-free", action="store_true", help="允许本机定位和逐步语音审批，需在页面另行授权")
    parser.add_argument("--mandarin-relisten", action="store_true", help="本机中文短句复听，需先安装 FireRedASR2")
    args = parser.parse_args(argv)
    if args.mandarin_relisten and not args.stream_notes:
        parser.error("--mandarin-relisten 需要 --realtime local --stream-notes。")
    if args.discover_stack and args.realtime == "openai":
        parser.error("--discover-stack 仅支持本机对话。")
    if args.hands_free and not args.stream_notes:
        parser.error("--hands-free 需要 --realtime local --stream-notes。")
    if args.stream_notes and args.realtime != "local":
        parser.error("--stream-notes 需要 --realtime local。")
    if args.edit_api is not None and (not args.edit_api or args.stack is None):
        parser.error("--edit-api 需要 --stack 和非空的仓库相对路径。")
    directory = args.vite if args.stack is None else args.stack
    if (args.dialogue or args.realtime) and directory is None and not args.discover_stack:
        parser.error("对话需要 --vite、--stack 或 --discover-stack。")
    try:
        with _provider(args.realtime) as model:
            launch(args, directory, parser, model)
    except LabError as exc:
        parser.error(str(exc))


def launch(args, directory, parser, model):
    try:
        project = Project(
            args.repo.expanduser(), web=True, dynamic=directory is not None or args.discover_stack
        )
        if args.discover_stack:
            from stack_discovery import discover

            discover(project)
        elif directory is not None:
            configure(
                project,
                directory,
                stack=args.stack is not None,
                api_entry=args.edit_api or "",
            )
            check_runtime(stack=args.stack is not None)
    except LabError as exc:
        parser.error(str(exc))
    lab = ProjectLab(
        project, visual=args.visual, dialogue=args.dialogue, realtime=args.realtime
    )
    lab.hands_free = args.hands_free
    try:
        try:
            decode = load_decoder()
        except (ImportError, OSError, ValueError, RuntimeError):
            parser.error("无法加载本机 SenseVoice，请按 README 核对语音环境。")
        captions = None
        if args.stream_notes:
            from streaming_asr import load_captions

            try:
                captions = load_captions()
            except (ImportError, OSError, ValueError, RuntimeError):
                parser.error("字幕模型不可用，请先运行 python3.13 -B setup_captions.py。")
        relisten = None
        if args.mandarin_relisten:
            from acoustic import load_relistener

            try:
                relisten = load_relistener()
            except (ImportError, OSError, ValueError, RuntimeError):
                parser.error("中文复听模型不可用，请先运行 python3.13 -B setup_acoustic.py。")
        with ProjectServer(lab, decode, model, captions=captions, relisten=relisten) as server:
            print(f"CharADEs · 项目口述   {server.origin}/", flush=True)
            print(f"本机项目 {project.root} · 确认后使用 Codex 订阅。", flush=True)
            if lab.stack:
                if args.discover_stack:
                    print("本机识别 · " + project.discovery["startup"], flush=True)
                if lab.api_entry:
                    print(
                        f"联调入口 {lab.api_entry}。每轮均先核对生成的代码，再单独批准运行。",
                        flush=True,
                    )
                print(
                    "全栈预览以当前用户权限运行项目代码和 npm 包。请仅批准无外部副作用的可信项目。",
                    flush=True,
                )
            if lab.vite:
                print(
                    f"React · {lab.vite}  批准后将在浏览器中执行该项目的前端代码。",
                    flush=True,
                )
            print(
                "按 Ctrl+C 退出，闲置 60 分钟后自动关闭。退出时保留任务分支和工作区。",
                flush=True,
            )
            if not args.no_open:
                webbrowser.open(server.origin + "/")
            while time.monotonic() - server.touched < 3600:
                server.handle_request()
    except KeyboardInterrupt:
        pass
    finally:
        lab.close()


if __name__ == "__main__":
    main()
