"""Screen capture with a stand-in for the real screen: these tests never take a screenshot."""

import base64
import io

import pytest
from PIL import Image

from jarvis.screen import Screen

MONITOR = (-2560, 0, 0, 1440)  # a second monitor left of the main one


class FakeScreen:
    def __init__(self, image=None, title="Cyberpunk 2077 (C) 2020 by CD Projekt RED", error=None):
        self.image = image if image is not None else _picture(2560, 1440)
        self.title, self.error, self.grabbed = title, error, []

    def active(self):
        return self.title, MONITOR

    def grab(self, bbox):
        self.grabbed.append(bbox)
        if self.error:
            raise self.error
        return self.image


def _picture(w, h, colour=(40, 120, 200)):
    img = Image.new("RGB", (w, h), colour)
    img.putpixel((0, 0), (255, 255, 255))
    return img


def make(**kw):
    fake = FakeScreen(**kw)
    return Screen(grab=fake.grab, active=fake.active), fake


def test_capture_is_the_active_monitor_scaled_down_as_jpeg():
    screen, fake = make()
    shot = screen.capture(max_side=1568)
    assert fake.grabbed == [MONITOR]
    assert (shot.width, shot.height) == (1568, 882) and shot.title.startswith("Cyberpunk 2077")
    assert shot.jpeg[:2] == b"\xff\xd8"  # a JPEG
    assert Image.open(io.BytesIO(shot.jpeg)).size == (1568, 882)
    assert base64.b64decode(shot.b64()) == shot.jpeg


def test_a_small_screen_is_not_enlarged():
    screen, _ = make(image=_picture(800, 600))
    shot = screen.capture(max_side=1568)
    assert (shot.width, shot.height) == (800, 600)


def test_a_black_screenshot_is_explained():
    screen, _ = make(image=Image.new("RGB", (1920, 1080), (3, 3, 3)))
    with pytest.raises(ValueError, match="came out black.*borderless"):
        screen.capture(max_side=1568)


def test_off_windows():
    with pytest.raises(ValueError, match="works on Windows only"):
        Screen(grab=lambda bbox: None, active=None).capture(max_side=1568)


def test_a_failed_screenshot_is_a_sentence():
    screen, _ = make(error=OSError("screen grab failed"))
    with pytest.raises(ValueError, match="couldn't take a screenshot"):
        screen.capture(max_side=1568)


def test_jpeg_keeps_colour_detail_for_small_text():
    from PIL import JpegImagePlugin
    screen, _ = make()
    shot = screen.capture(max_side=2576)
    assert JpegImagePlugin.get_sampling(Image.open(io.BytesIO(shot.jpeg))) == 0  # 4:4:4, no colour blur on text
