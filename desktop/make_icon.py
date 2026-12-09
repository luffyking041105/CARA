"""Draws desktop/cara.ico (the CARA mark from frontend/src/assets/cara-logo.svg) with Pillow, for the app shortcut."""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

S = 1024                           # drawn large, then scaled down smoothly
BG = (15, 19, 27, 255)
TOP, BOTTOM = (0, 212, 255), (110, 139, 255)
CORE = (230, 251, 255, 255)
CYAN = (0, 212, 255, 255)


def ring_colour(angle: float) -> tuple:
    """Top -> bottom gradient. Pillow angles run clockwise from 3 o'clock, so sin() is 'how far down'."""
    t = 0.5 + 0.5 * math.sin(math.radians(angle))
    return tuple(round(a + (b - a) * t) for a, b in zip(TOP, BOTTOM)) + (255,)


def draw() -> Image.Image:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, S - 1, S - 1], radius=S * 7 // 32, fill=BG)
    c, r, width = S / 2, S * 10 / 32, round(S * 3.4 / 32)
    box = [c - r, c - r, c + r, c + r]
    # the open ring: everything except a gap on the right (40 degrees either side of 3 o'clock)
    for a in range(40, 320, 2):
        d.arc(box, start=a, end=a + 3, fill=ring_colour(a + 1), width=width)
    for a in (40, 320):                                   # rounded ends
        x, y = c + (r - width / 2) * math.cos(math.radians(a)), c + (r - width / 2) * math.sin(math.radians(a))
        d.ellipse([x - width / 2, y - width / 2, x + width / 2, y + width / 2], fill=ring_colour(a))
    core = S * 2.6 / 32
    d.ellipse([c - core, c - core, c + core, c + core], fill=CORE)
    dot, sx = S * 1.9 / 32, S * 26.2 / 32
    d.ellipse([sx - dot, c - dot, sx + dot, c + dot], fill=CYAN)
    return img


if __name__ == "__main__":
    out = Path(__file__).with_name("cara.ico")
    icon = draw().resize((256, 256), Image.LANCZOS)
    icon.save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(f"wrote {out}")
