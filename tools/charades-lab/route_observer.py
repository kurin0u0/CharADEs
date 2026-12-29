"""Lossy local status channel, independent of preview control and request payloads."""

import os
import struct
from contextlib import contextmanager

# One atomic write per observed response. The other end never sends paths or arguments.
RECORD = struct.Struct(">IHH")


class RouteObserver:
    def __init__(self, routes):
        self.routes = [
            {"method": item["method"], "path": item["path"]} for item in routes
        ]
        self.generation = 0
        self.latest = {}
        self.reader = None

    @contextmanager
    def channel(self, payload):
        if not self.routes:
            yield ()
            return
        self.reader, writer = os.pipe()
        try:
            os.set_blocking(self.reader, False)
            os.set_blocking(writer, False)
            payload["observe"] = {"fd": writer, "routes": self.routes}
            yield (writer,)
        finally:
            os.close(writer)

    def published(self):
        self.generation += 1
        self.latest.clear()

    def snapshot(self):
        if self.reader is None:
            return []
        # Never block the project lock, even if the preview floods the pipe.
        try:
            data = os.read(self.reader, 8192)
        except BlockingIOError:
            data = None
        except OSError:
            data = b""
        if data is not None:
            if not data or len(data) % RECORD.size:
                self.close()
                return []
            for version, index, status in RECORD.iter_unpack(data):
                if (
                    version == self.generation
                    and index < len(self.routes)
                    and (200 <= status < 300 or 400 <= status < 500)
                ):
                    self.latest[index] = status
        return [{"route": i, "status": code} for i, code in sorted(self.latest.items())]

    def close(self):
        if self.reader is not None:
            os.close(self.reader)
            self.reader = None
        self.latest.clear()
