"""Build a single metadata-free PNG from a bounded, already cropped RGB frame."""

import struct
import zlib

from provider import LabError

MAX_EDGE = 960


def validate_image(image):
    if type(image) is not tuple or len(image) != 3:
        raise LabError("需要框选后的 RGB 画面。")
    width, height, rgb = image
    if (
        not all(type(edge) is int and 1 <= edge <= MAX_EDGE for edge in (width, height))
        or type(rgb) is not bytes
        or len(rgb) != width * height * 3
    ):
        raise LabError("画面尺寸或 RGB 长度无效。")


def _chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def encode_png(image):
    validate_image(image)
    width, height, rgb = image
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    stride = width * 3
    # PNG filter byte 0 followed by the original RGB samples on each scanline.
    rows = b"".join(b"\0" + rgb[i : i + stride] for i in range(0, len(rgb), stride))
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(rows))
        + _chunk(b"IEND", b"")
    )
