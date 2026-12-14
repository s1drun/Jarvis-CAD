"""The app icon as PNG files: the design of static/icon.svg, drawn with Pillow (phones need PNG, not SVG)."""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

_SS = 4  # drawn at 4x, then shrunk, for smooth edges
_CYAN = (0x4F, 0xD8, 0xFF)


def _mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def _core_color(t: float) -> tuple[int, int, int]:
    """The core's radial gradient: white in the centre, #bff3ff at 40 %, cyan at the edge."""
    white, pale = (255, 255, 255), (0xBF, 0xF3, 0xFF)
    if t <= 0.4:
        return _mix(white, pale, t / 0.4)
    return _mix(pale, _CYAN, (t - 0.4) / 0.6)


def draw_app_icon(size: int) -> Image.Image:
    """RGBA icon of `size` x `size`, the icon.svg design (512 units) scaled to it."""
    px = size * _SS
    k = px / 512  # units to pixels
    c = px / 2

    def box(r):
        return [c - r * k, c - r * k, c + r * k, c + r * k]

    img = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle([0, 0, px - 1, px - 1], radius=112 * k, fill=(0x05, 0x08, 0x0D, 255))

    # Dashed ring r=178, width 34: dash 80 / gap 13.2 along the circle (12 dashes), starting at 0 degrees.
    ring = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    ring_draw = ImageDraw.Draw(ring)
    period = 360 / 12
    span = math.degrees(80 / 178)
    w = round(34 * k)
    for i in range(12):
        start = i * period
        ring_draw.arc(box(178 + 17), start, start + span, fill=_CYAN + (255,), width=w)
    img.alpha_composite(ring)

    # Ring r=122, width 8, 80 % opacity.
    thin = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    ImageDraw.Draw(thin).ellipse(box(122 + 4), outline=_CYAN + (204,), width=round(8 * k))
    img.alpha_composite(thin)

    # Core disc r=70, radial gradient built from the outside in.
    core = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    core_draw = ImageDraw.Draw(core)
    steps = max(1, round(70 * k))
    for s in range(steps, -1, -1):
        r = 70 * s / steps
        core_draw.ellipse(box(r), fill=_core_color(s / steps) + (255,))
    img.alpha_composite(core)

    return img.resize((size, size), Image.LANCZOS)


def write_page_icons(static_dir: Path) -> list[Path]:
    """Write icon-180.png (iPhone home screen), icon-192.png and icon-512.png (the manifest) into `static_dir`."""
    paths = []
    for n in (180, 192, 512):
        path = Path(static_dir) / f"icon-{n}.png"
        draw_app_icon(n).save(path, "PNG", optimize=True)
        paths.append(path)
    return paths
