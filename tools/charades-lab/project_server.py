"""Local project entry point. The repository is selected only at launch."""

import argparse
import time
import webbrowser
from pathlib import Path
from typing import ClassVar

from project import ProjectLab
from project_git import Project
from provider import LabError
from serve import LocalServer
from speech_server import SpeechHandler, load_decoder


class ProjectHandler(SpeechHandler):
    action_limit = 2048

    def presentation_policy(self):
        # srcdoc inherits this policy in addition to the stricter preview policy.
        return f"frame-src 'self'; style-src 'self' 'nonce-{self.server.lab.style_nonce}';"

    files: ClassVar = {
        "/": ("project.html", "text/html"),
        "/project.js": ("project.js", "text/javascript"),
        "/project.css": ("project.css", "text/css"),
        "/style.css": ("style.css", "text/css"),
        "/mic.js": ("mic.js", "text/javascript"),
        "/recorder.js": ("recorder.js", "text/javascript"),
    }


class ProjectServer(LocalServer):
    def __init__(self, lab, decode):
        super().__init__(lab, ProjectHandler)
        self.decode = decode


def main(argv=None):
    parser = argparse.ArgumentParser(description="CharADEs 本机项目口述")
    parser.add_argument(
        "--repo",
        type=Path,
        default=Path(__file__).resolve().parents[2],
        help="可信本地 Git 仓库根目录，默认使用 CharADEs",
    )
    parser.add_argument("--no-open", action="store_true", help="仅打印地址，不打开浏览器")
    args = parser.parse_args(argv)
    try:
        project = Project(args.repo.expanduser(), web=True)
    except LabError as exc:
        parser.error(str(exc))
    lab = ProjectLab(project)
    try:
        try:
            decode = load_decoder()
        except (ImportError, OSError, ValueError, RuntimeError):
            parser.error("无法加载本机 SenseVoice，请按 README 核对语音环境。")
        with ProjectServer(lab, decode) as server:
            print(f"CharADEs · 项目口述   {server.origin}/", flush=True)
            print(f"本机项目 {project.root} · 确认后使用 Codex 订阅。", flush=True)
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
