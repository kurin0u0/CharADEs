"""Local project entry point. The repository is selected only at launch."""

import argparse
import time
import webbrowser
from pathlib import Path
from typing import ClassVar

from project import ProjectLab
from project_git import Project
from project_vite import check_runtime, configure
from provider import LabError
from serve import LocalServer
from speech_server import SpeechHandler, load_decoder
from visual import MAX_EDGE


class ProjectHandler(SpeechHandler):
    action_limit = 2048

    def presentation_policy(self):
        if self.server.lab.vite:
            return "frame-src http://127.0.0.1:*; style-src 'self';"
        # srcdoc inherits this policy in addition to the stricter preview policy.
        return f"frame-src 'self'; style-src 'self' 'nonce-{self.server.lab.style_nonce}';"

    files: ClassVar = {
        "/": ("project.html", "text/html"),
        "/project.js": ("project.js", "text/javascript"),
        "/visual.js": ("visual.js", "text/javascript"),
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
        if self.path != "/visual-draft":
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


class ProjectServer(LocalServer):
    def __init__(self, lab, decode):
        super().__init__(lab, VisualHandler if lab.visual else ProjectHandler)
        self.decode = decode
        lab.origin = self.origin
        # Periodic health checks must not extend an idle preview indefinitely.
        self.touch_on_state = not lab.vite


def main(argv=None):
    parser = argparse.ArgumentParser(description="CharADEs 本机项目口述")
    parser.add_argument(
        "--repo",
        type=Path,
        default=Path(__file__).resolve().parents[2],
        help="可信本地 Git 仓库根目录，默认使用 CharADEs",
    )
    parser.add_argument("--no-open", action="store_true", help="仅打印地址，不打开浏览器")
    parser.add_argument(
        "--visual", action="store_true", help="允许框选一帧，单独确认后交给 Codex 生成 Spec"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--stack", metavar="DIR", help="执行受信项目的 Vite 配置、npm 依赖和本地 Node API")
    mode.add_argument("--vite", metavar="DIR", help="运行可信 React 应用，路径相对 Git 根目录")
    parser.add_argument(
        "--edit-api", metavar="FILE", help="与 --stack 同用，选择允许编辑的 Web API 入口"
    )
    args = parser.parse_args(argv)
    if args.edit_api is not None and (not args.edit_api or args.stack is None):
        parser.error("--edit-api 需要 --stack 和非空的仓库相对路径。")
    directory = args.vite if args.stack is None else args.stack
    try:
        project = Project(args.repo.expanduser(), web=True, dynamic=directory is not None)
        if directory is not None:
            configure(project, directory, stack=args.stack is not None, api_entry=args.edit_api or "")
            check_runtime(stack=args.stack is not None)
    except LabError as exc:
        parser.error(str(exc))
    lab = ProjectLab(project, visual=args.visual)
    try:
        try:
            decode = load_decoder()
        except (ImportError, OSError, ValueError, RuntimeError):
            parser.error("无法加载本机 SenseVoice，请按 README 核对语音环境。")
        with ProjectServer(lab, decode) as server:
            print(f"CharADEs · 项目口述   {server.origin}/", flush=True)
            print(f"本机项目 {project.root} · 确认后使用 Codex 订阅。", flush=True)
            if lab.stack:
                if lab.api_entry:
                    print(
                        f"联调入口 {lab.api_entry}。每轮均先核对生成的代码，再单独批准运行。", flush=True
                    )
                print(
                    "全栈预览以当前用户权限运行项目代码和 npm 包。请仅批准无外部副作用的可信项目。",
                    flush=True,
                )
            if lab.vite:
                print(f"React · {lab.vite}  批准后将在浏览器中执行该项目的前端代码。", flush=True)
            print("按 Ctrl+C 退出，闲置 60 分钟后自动关闭。退出时保留任务分支和工作区。", flush=True)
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
