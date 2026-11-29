"""Draws the app icon (appicon/favicon.ico): a white sparkle on a violet rounded square.

    python tools/make_icon.py

Pure Python (no Pillow). Sizes up to 128 px are stored as bitmaps, which every
Tk and Windows version reads; the 256 px entry is a PNG.
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mrdcln.icons import encode_png  # noqa: E402

SIZES = (16, 24, 32, 48, 64, 128, 256)
TOP, BOTTOM = (0x96, 0x78, 0xFF), (0x5B, 0x3C, 0xE0)    # around the app's accent #7c5cff
SAMPLES = 4                                             # per axis, for smooth edges


def _in_tile(x: float, y: float) -> bool:
    """Rounded square covering 0..1 with a small margin."""
    half, radius = 0.47, 0.22
    dx, dy = max(abs(x - 0.5) - (half - radius), 0.0), max(abs(y - 0.5) - (half - radius), 0.0)
    return dx * dx + dy * dy <= radius * radius


def _in_sparkle(x: float, y: float, cx: float, cy: float, r: float) -> bool:
    """Four-pointed star with concave sides."""
    return (abs(x - cx) / r) ** 0.62 + (abs(y - cy) / r) ** 0.62 <= 1.0


def render(size: int) -> bytes:
    """RGBA pixels, top row first."""
    small = size < 32       # tiny icons: one bigger sparkle, the second one would be a smudge
    stars = ((0.5, 0.5, 0.40),) if small else ((0.44, 0.55, 0.36), (0.73, 0.27, 0.15))
    out = bytearray()
    total = SAMPLES * SAMPLES
    for py in range(size):
        for px in range(size):
            covered = white = 0
            for sy in range(SAMPLES):
                y = (py + (sy + 0.5) / SAMPLES) / size
                for sx in range(SAMPLES):
                    x = (px + (sx + 0.5) / SAMPLES) / size
                    if _in_tile(x, y):
                        covered += 1
                        white += any(_in_sparkle(x, y, *s) for s in stars)
            if not covered:
                out += b"\x00\x00\x00\x00"
                continue
            k, w = (py + 0.5) / size, white / covered
            base = (a + (b - a) * k for a, b in zip(TOP, BOTTOM))
            out += bytes(round(c + (255 - c) * w) for c in base) + bytes([round(255 * covered / total)])
    return bytes(out)


def _bitmap(size: int, rgba: bytes) -> bytes:
    """An ICO bitmap entry: BITMAPINFOHEADER, bottom-up BGRA rows, then an empty AND mask."""
    stride = size * 4
    rows = bytearray()
    for y in range(size - 1, -1, -1):
        row = bytearray(rgba[y * stride:(y + 1) * stride])
        row[0::4], row[2::4] = row[2::4], row[0::4]
        rows += row
    mask = bytes(((size + 31) // 32) * 4 * size)
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, len(rows) + len(mask), 0, 0, 0, 0)
    return header + bytes(rows) + mask


def build_ico() -> bytes:
    images = [(s, encode_png(s, s, render(s)) if s >= 256 else _bitmap(s, render(s))) for s in SIZES]
    out = bytearray(struct.pack("<HHH", 0, 1, len(images)))
    offset = 6 + 16 * len(images)
    for size, data in images:
        out += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return bytes(out) + b"".join(data for _, data in images)


if __name__ == "__main__":
    target = ROOT / "appicon" / "favicon.ico"
    target.write_bytes(build_ico())
    print(f"{target.relative_to(ROOT)}: {target.stat().st_size} bytes, sizes {', '.join(map(str, SIZES))}")
