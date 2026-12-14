"""A picture the user sent from the page: checked, turned upright and kept in memory only, never on disk.

It arrives as a data URL (the page has already shrunk it to a JPEG); anything else that comes in is checked here
again, since anyone on the tailnet can post to the page."""

from __future__ import annotations

import base64
import binascii
import io
import re
from dataclasses import dataclass

MAX_BYTES = 12 * 1024 * 1024
MAX_PIXELS = 50_000_000
JPEG_QUALITY = 85
KEEP_SIDE = 2576  # the longest side Claude reads (tools/look.py CLAUDE_SIDE); the local model gets less
MAX_JPEG_BYTES = 3_700_000  # Claude takes pictures up to 5 MB as base64: 3.7 MB of JPEG is about 4.9 MB
FORMATS = {"JPEG", "PNG", "WEBP", "GIF"}
DEFAULT_QUESTION = "What's in this picture?"

UNREADABLE = "That picture can't be read"
TOO_BIG = "That picture is too big: 12 MB and 50 megapixels at most"
WRONG_FORMAT = "Pictures can be JPEG, PNG, WebP or GIF"

_DATA_URL = re.compile(r"data:(image/[\w.+-]+);base64,(.*)", re.S)


@dataclass(frozen=True)
class Picture:
    image: object  # a PIL image, RGB

    @classmethod
    def from_image(cls, image) -> Picture:
        return cls(image.convert("RGB"))

    @classmethod
    def from_data_url(cls, url: str) -> Picture:
        """The picture in a `data:image/...;base64,` URL. ValueError with a sentence for the user if it isn't one
        Jarvis takes."""
        from PIL import Image, ImageOps  # in the voice extra; imported here so the rest of Jarvis runs without it

        match = _DATA_URL.fullmatch(url.strip()) if isinstance(url, str) else None
        if match is None:
            raise ValueError(WRONG_FORMAT if isinstance(url, str) and url.startswith("data:") else UNREADABLE)
        data = match.group(2)
        if len(data) * 3 // 4 > MAX_BYTES:  # before decoding: never hold more than needed
            raise ValueError(TOO_BIG)
        try:
            raw = base64.b64decode(data, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError(UNREADABLE) from None
        if len(raw) > MAX_BYTES:
            raise ValueError(TOO_BIG)
        try:
            image = Image.open(io.BytesIO(raw))
            fmt, size = image.format, image.size
        except Image.DecompressionBombError:
            raise ValueError(TOO_BIG) from None
        except Exception:  # noqa: BLE001 - UnidentifiedImageError, and whatever a mangled file makes Pillow raise
            raise ValueError(UNREADABLE) from None
        if fmt not in FORMATS:
            raise ValueError(WRONG_FORMAT)
        if size[0] * size[1] > MAX_PIXELS:  # checked before the pixels are decoded
            raise ValueError(TOO_BIG)
        try:
            image.draft("RGB", (KEEP_SIDE, KEEP_SIDE))  # a JPEG decodes straight to a smaller size
            image.load()  # a GIF: its first frame
            image = ImageOps.exif_transpose(image)
            image.thumbnail((KEEP_SIDE, KEEP_SIDE))  # held no bigger than Claude reads, while it waits for the brain
            return cls(_flattened(image))
        except Image.DecompressionBombError:
            raise ValueError(TOO_BIG) from None
        except Exception:  # noqa: BLE001 - a bad EXIF block or data Pillow can't decode: never a 500
            raise ValueError(UNREADABLE) from None

    def jpeg_b64(self, max_side: int) -> str:
        """The picture as a base64 JPEG no wider or taller than `max_side` (it only ever shrinks), and no bigger
        than MAX_JPEG_BYTES: lower quality first, then smaller."""
        image = self.image.copy()
        image.thumbnail((max_side, max_side))
        quality = JPEG_QUALITY
        while True:
            out = io.BytesIO()
            image.save(out, "JPEG", quality=quality, subsampling=0)  # 4:4:4: coloured text stays sharp
            if out.tell() <= MAX_JPEG_BYTES or min(image.size) <= 16:
                return base64.b64encode(out.getvalue()).decode("ascii")
            if quality > 40:
                quality -= 15
            else:
                image = image.resize((max(1, image.width * 3 // 4), max(1, image.height * 3 // 4)))


def _flattened(image):
    """RGB, with anything transparent on white: a logo or cut-out on black would be unreadable."""
    from PIL import Image

    if image.mode in ("RGBA", "LA", "PA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        white = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        return Image.alpha_composite(white, rgba).convert("RGB")
    return image.convert("RGB")
