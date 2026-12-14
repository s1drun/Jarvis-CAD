"""Screenshots for screen vision: the monitor showing the active window, scaled down, as a JPEG.

Taken only when the user asks Jarvis to look; never saved to disk."""

from __future__ import annotations

import base64
import io
import logging
import sys
from collections.abc import Callable
from dataclasses import dataclass

log = logging.getLogger(__name__)

JPEG_QUALITY = 85
BLACK_BELOW = 16  # brightest pixel darker than this: nothing was captured
NOT_WINDOWS = "Screen vision works on Windows only"
BLACK = ("The screenshot came out black: a game in exclusive fullscreen can't be captured, but borderless "
         "windowed works")

Rect = tuple[int, int, int, int]


@dataclass(frozen=True)
class Shot:
    jpeg: bytes
    width: int
    height: int
    title: str  # the active window's title

    def b64(self) -> str:
        return base64.b64encode(self.jpeg).decode("ascii")


class Screen:
    def __init__(self, grab: Callable[[Rect], object] | None = None,
                 active: Callable[[], tuple[str, Rect]] | None = ...):
        self.grab = grab or _grab
        if active is ...:
            from jarvis import winapi
            active = winapi.active_monitor if sys.platform == "win32" else None
        self.active = active  # () -> (title, monitor rectangle in real pixels), or None off Windows

    def capture(self, max_side: int) -> Shot:
        """A screenshot no wider or taller than `max_side`. ValueError with a sentence for the user if it can't."""
        if self.active is None:
            raise ValueError(NOT_WINDOWS)
        try:
            title, rect = self.active()
            image = self.grab(rect).convert("RGB")
        except (OSError, ImportError) as e:
            log.warning("screenshot failed: %s", e)
            raise ValueError("I couldn't take a screenshot just now") from e
        if image.convert("L").getextrema()[1] < BLACK_BELOW:
            raise ValueError(BLACK)
        image.thumbnail((max_side, max_side))  # only ever shrinks; keeps the shape
        out = io.BytesIO()
        image.save(out, "JPEG", quality=JPEG_QUALITY, subsampling=0)  # 4:4:4: coloured text stays sharp
        return Shot(out.getvalue(), image.width, image.height, title)


def _grab(rect: Rect):
    from PIL import ImageGrab  # in the voice extra; imported here so the rest of Jarvis runs without it
    return ImageGrab.grab(bbox=rect, all_screens=True)
