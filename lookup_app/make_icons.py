"""
앱 아이콘(파란 둥근 사각형 위의 흰 돋보기)을 표준 라이브러리만으로 그린다.

    python lookup_app/make_icons.py      -> docs/lookup/icon-192.png, icon-512.png
"""

import math
import os
import struct
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, 'docs', 'lookup')
BACKGROUND = (0x1a, 0x73, 0xe8)
FOREGROUND = (0xff, 0xff, 0xff)


def _coverage(distance: float) -> float:
    """Signed distance (pixels, negative inside) -> 0..1 coverage with a one-pixel soft edge"""
    return max(0.0, min(1.0, 0.5 - distance))


def _round_box(x, y, half, radius):
    qx, qy = abs(x) - half + radius, abs(y) - half + radius
    return math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - radius


def _segment(x, y, ax, ay, bx, by):
    px, py, dx, dy = x - ax, y - ay, bx - ax, by - ay
    t = max(0.0, min(1.0, (px * dx + py * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - dx * t, py - dy * t)


def draw(size: int) -> bytes:
    s = size / 512.0
    rows = []
    for j in range(size):
        row = bytearray([0])   # PNG filter type: none
        for i in range(size):
            x, y = (i + 0.5) - size / 2, (j + 0.5) - size / 2
            bg = _coverage(_round_box(x, y, 256 * s, 110 * s))
            ring = abs(math.hypot(x + 30 * s, y + 30 * s) - 120 * s) - 22 * s
            handle = _segment(x, y, 60 * s, 60 * s, 165 * s, 165 * s) - 30 * s
            fg = _coverage(min(ring, handle)) * bg
            color = [round(b * (1 - fg) + f * fg) for b, f in zip(BACKGROUND, FOREGROUND)]
            row += bytes(color + [round(bg * 255)])
        rows.append(bytes(row))

    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)

    header = struct.pack('>IIBBBBB', size, size, 8, 6, 0, 0, 0)   # 8-bit RGBA
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + chunk(b'IDAT', zlib.compress(b''.join(rows), 9))
            + chunk(b'IEND', b''))


if __name__ == '__main__':
    for size in (192, 512):
        path = os.path.join(OUT_DIR, f'icon-{size}.png')
        with open(path, 'wb') as f:
            f.write(draw(size))
        print(path)
