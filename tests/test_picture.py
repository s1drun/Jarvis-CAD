"""A picture sent from the page: read, checked and re-encoded in memory. Pictures are built here with Pillow."""

import base64
import io

import pytest
from PIL import Image

from jarvis import picture
from jarvis.picture import Picture


def _url(image: Image.Image, fmt: str, mime: str | None = None, **save) -> str:
    out = io.BytesIO()
    image.save(out, fmt, **save)
    return f"data:{mime or 'image/' + fmt.lower()};base64,{base64.b64encode(out.getvalue()).decode()}"


def _decoded(b64: str) -> Image.Image:
    return Image.open(io.BytesIO(base64.b64decode(b64)))


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP", "GIF"])
def test_jpeg_png_webp_gif_data_urls_are_read(fmt):
    pic = Picture.from_data_url(_url(Image.new("RGB", (64, 48), (200, 30, 30)), fmt))
    out = _decoded(pic.jpeg_b64(2576))
    assert out.format == "JPEG" and out.size == (64, 48)


def test_shrinks_to_max_side_keeping_shape():
    pic = Picture.from_data_url(_url(Image.new("RGB", (4000, 1000), "white"), "PNG"))
    assert _decoded(pic.jpeg_b64(1280)).size == (1280, 320)
    assert _decoded(pic.jpeg_b64(2000)).size == (2000, 500)


def test_transparent_png_is_flattened_onto_white():
    pic = Picture.from_data_url(_url(Image.new("RGBA", (10, 10), (0, 0, 0, 0)), "PNG"))
    r, g, b = _decoded(pic.jpeg_b64(100)).convert("RGB").getpixel((5, 5))
    assert min(r, g, b) > 240


def test_exif_rotation_is_applied():
    exif = Image.Exif()
    exif[0x0112] = 6  # Orientation: rotate 90° clockwise to view
    pic = Picture.from_data_url(_url(Image.new("RGB", (80, 20), "white"), "JPEG", exif=exif))
    assert _decoded(pic.jpeg_b64(1000)).size == (20, 80)


def test_from_image():
    assert _decoded(Picture.from_image(Image.new("RGB", (30, 20))).jpeg_b64(100)).size == (30, 20)


def _bmp_as_png() -> str:
    return _url(Image.new("RGB", (8, 8)), "BMP", mime="image/png")


@pytest.mark.parametrize("url", [
    "hello",
    "data:image/png;base64,***not base64***",
    "data:text/plain;base64," + base64.b64encode(b"hi").decode(),
    "data:image/png;base64," + base64.b64encode(b"not a picture at all").decode(),
    "data:image/png," + "abc",  # not base64-encoded
])
def test_refused(url):
    with pytest.raises(ValueError) as e:
        Picture.from_data_url(url)
    assert str(e.value)[0].isupper() and " " in str(e.value)


def test_bmp_claiming_to_be_png_is_refused():
    with pytest.raises(ValueError, match="JPEG, PNG, WebP or GIF"):
        Picture.from_data_url(_bmp_as_png())


def test_too_many_bytes_refused(monkeypatch):
    monkeypatch.setattr(picture, "MAX_BYTES", 100)
    with pytest.raises(ValueError, match="too big"):
        Picture.from_data_url(_url(Image.effect_noise((64, 64), 50).convert("RGB"), "PNG"))


def test_too_many_pixels_refused(monkeypatch):
    monkeypatch.setattr(picture, "MAX_PIXELS", 1000)
    with pytest.raises(ValueError, match="too big"):
        Picture.from_data_url(_url(Image.new("RGB", (100, 100)), "PNG"))


def test_a_big_picture_is_kept_no_bigger_than_claude_reads():
    pic = Picture.from_data_url(_url(Image.new("RGB", (6000, 3000), "white"), "PNG"))
    assert pic.image.size == (2576, 1288)  # memory: never the full 50 megapixels while it waits for the brain


def test_odd_failures_inside_pillow_are_a_sentence(monkeypatch):
    import struct

    from PIL import ImageOps
    url = _url(Image.new("RGB", (8, 8)), "JPEG")
    for error in (struct.error("bad exif"), ValueError("Decompressed data too large"), ZeroDivisionError()):
        def broken(image, error=error):
            raise error
        monkeypatch.setattr(ImageOps, "exif_transpose", broken)
        with pytest.raises(ValueError) as e:
            Picture.from_data_url(url)
        assert str(e.value) == picture.UNREADABLE


def test_the_jpeg_stays_under_the_size_claude_takes(monkeypatch):
    monkeypatch.setattr(picture, "MAX_JPEG_BYTES", 30_000)
    noisy = Picture.from_image(Image.effect_noise((1200, 1200), 90).convert("RGB"))
    assert len(base64.b64decode(noisy.jpeg_b64(2576))) <= 30_000
