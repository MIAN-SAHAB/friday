"""Generates the app icon (assets/icon.png + icon.ico) with the stdlib only: a glowing cyan ring."""
import math
import struct
import zlib
from pathlib import Path


def png(size: int) -> bytes:
    rows = []
    c = (size - 1) / 2
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            d = math.hypot(x - c, y - c) / (size / 2)
            ring = math.exp(-((d - 0.72) / 0.07) ** 2)          # main ring
            core = math.exp(-((d - 0.30) / 0.10) ** 2) * 0.55     # inner glow
            bg = 1.0 if d < 0.95 else max(0.0, 1 - (d - 0.95) / 0.03)
            a = min(1.0, bg)
            v = min(1.0, ring + core)
            r, g, b = (int(5 + 49 * v), int(8 + 216 * v), int(13 + 242 * v))
            row += bytes([r, g, b, int(255 * a)])
        rows.append(bytes(row))
    raw = zlib.compress(b"".join(rows), 9)

    def chunk(t: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + t + data + struct.pack(">I", zlib.crc32(t + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", raw) + chunk(b"IEND", b""))


def ico(pngs: dict[int, bytes]) -> bytes:  # ICO container with embedded PNGs (Windows Vista+)
    head = struct.pack("<HHH", 0, 1, len(pngs))
    offset = 6 + 16 * len(pngs)
    entries, blobs = b"", b""
    for size, data in pngs.items():
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
        blobs += data
    return head + entries + blobs


out = Path(__file__).parent / "assets"
out.mkdir(exist_ok=True)
sizes = {s: png(s) for s in (16, 32, 48, 256)}
(out / "icon.png").write_bytes(sizes[256])
(out / "tray.png").write_bytes(sizes[32])
(out / "icon.ico").write_bytes(ico(sizes))
print("icons written")
