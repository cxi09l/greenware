import struct
import zlib
from pathlib import Path


def write_png(path: Path, pixels, width: int, height: int) -> None:
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for c in pixels[y * width:(y + 1) * width]:
            rows += bytes((c.r, c.g, c.b))
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))
