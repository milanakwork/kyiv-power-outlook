"""PNG-іконки з тих самих координат, що й site/favicon.svg (без сторонніх бібліотек).

    python scripts/make_icons.py

Малюємо з надвибіркою 4×4 на піксель (згладжені краї) і пишемо PNG через zlib.
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

INK, WHITE, LIME = (0x16, 0x18, 0x1D), (255, 255, 255), (0xD4, 0xF3, 0x4A)
K = [(20, 16), (38, 16), (38, 52), (52, 34), (47, 34), (58, 16), (84, 16), (66, 38), (74, 38), (52, 54),
     (82, 84), (62, 84), (42, 64), (38, 68), (38, 84), (20, 84)]


def in_poly(x: float, y: float, pts) -> bool:
    inside, j = False, len(pts) - 1
    for i, (xi, yi) in enumerate(pts):
        xj, yj = pts[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def in_rrect(x: float, y: float, r: float) -> bool:
    if not (0 <= x <= 100 and 0 <= y <= 100):
        return False
    cx, cy = min(max(x, r), 100 - r), min(max(y, r), 100 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def color(x: float, y: float, r: float):
    """Колір у точці (координати SVG 0..100) або None — прозоро."""
    d = (x - 83) ** 2 + (y - 83) ** 2
    if d <= 8 ** 2:
        return LIME
    if d <= 9.5 ** 2:            # обвідка крапки кольором фону
        return INK
    if not in_rrect(x, y, r):
        return None
    return WHITE if in_poly(x, y, K) else INK


def render(size: int, radius: float, ss: int = 4) -> bytes:
    rows = []
    for py in range(size):
        row = bytearray([0])
        for px in range(size):
            acc, n = [0, 0, 0], 0
            for sy in range(ss):
                for sx in range(ss):
                    c = color((px + (sx + .5) / ss) * 100 / size, (py + (sy + .5) / ss) * 100 / size, radius)
                    if c:
                        acc = [a + b for a, b in zip(acc, c)]
                        n += 1
            row += bytes([a // n for a in acc] + [255 * n // (ss * ss)]) if n else bytes(4)
        rows.append(bytes(row))
    def chunk(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


if __name__ == "__main__":
    out = Path(__file__).resolve().parent.parent / "site"
    (out / "favicon-32.png").write_bytes(render(32, 26))
    (out / "icon-192.png").write_bytes(render(192, 26))
    (out / "apple-touch-icon.png").write_bytes(render(180, 0))   # iOS заокруглює сам
    print("ok")
