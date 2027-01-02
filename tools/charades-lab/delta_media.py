"""Generate only the fixed, public synthetic inputs in memory. No project, device or model."""

import base64
import json
import subprocess
import sys
from pathlib import Path

from delta_extra import PAGES

LABELS = {**PAGES, "length": "任务名称过长", "duplicate": "任务名称已存在", "similar": "任务名称已存档",
          "control": "确认运行", "together": "任务名称过长\n任务名称已存在"}
WIDTH, HEIGHT = 480, 270


def raster(scene):
    # Use the system Python's Pillow, not the offline recognizer's environment.
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.truetype("/System/Library/Fonts/Hiragino Sans GB.ttc", 16)
    image = Image.new("RGBA", (WIDTH, HEIGHT), "white")
    draw = ImageDraw.Draw(image)
    draw.multiline_text((240, 135), LABELS[scene], anchor="mm", font=font, fill="red", spacing=5)
    return image.tobytes()


def tiles(scene):
    common = ("length", "duplicate")
    if scene in ("end", "blank"):
        return []
    if scene in ("both", "reverse", "switch"):
        return list(common[::-1] if scene == "reverse" else common)
    return [scene if scene in LABELS else "length"]


def replay(scene, samples=b""):
    pictures = {name: base64.b64encode(subprocess.check_output(
        [sys._base_executable, "-EBs", __file__, name], timeout=5
    )).decode() for name in tiles(scene)}
    data = dict(scene=scene, pictures=pictures, samples=base64.b64encode(samples).decode())
    out = json.loads(subprocess.check_output(
        ["node", "delta_replay.cjs"], cwd=Path(__file__).parent,
        input=json.dumps(data).encode(), timeout=10, stderr=subprocess.DEVNULL,
    ))
    rgb = base64.b64decode(out.pop("rgb"), validate=True)
    pcm = base64.b64decode(out.pop("pcm"), validate=True)
    if rgb and len(rgb) != WIDTH * HEIGHT * 3:
        raise ValueError("frame size")
    return out, (WIDTH, HEIGHT, rgb) if rgb else None, pcm


def evidence(scene):
    out, frame, _ = replay(scene)
    return out["kind"], frame


if __name__ == "__main__":
    sys.stdout.buffer.write(raster(sys.argv[1]))
