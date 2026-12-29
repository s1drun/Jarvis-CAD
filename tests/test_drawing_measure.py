"""Measuring a drawing the user sent (jarvis.drawing): its separate views, their boxes and ratios, and the width
along each view, from the ink itself (live 2026-12-17: the vision model read a sketch's height/length as 0.2 where it
was about 0.07). Synthetic drawings made here with Pillow."""

import random

import pytest

from jarvis import drawing

Image = pytest.importorskip("PIL.Image")
ImageDraw = pytest.importorskip("PIL.ImageDraw")


def canvas(w=1200, h=700):
    img = Image.new("RGB", (w, h), "white")
    return img, ImageDraw.Draw(img)


def two_views(specks=True):
    """A plan view on the left (pointed at the top, straight parallel sides below, a line down the middle) and a
    long thin side view on the right, with a few specks."""
    img, d = canvas()
    # plan: 200 wide, 500 tall; pointed top from y 100 to 300, parallel sides from 300 to 600
    d.line([(300, 100), (400, 300), (400, 600), (200, 600), (200, 300), (300, 100)], fill="black", width=3)
    d.line([(300, 110), (300, 595)], fill="black", width=2)  # a centre line inside the outline
    d.rectangle([(270, 400), (330, 550)], outline="black", width=2)  # an opening inside the outline
    # side: 400 long, 40 tall
    d.line([(600, 300), (1000, 300), (1000, 340), (600, 340), (600, 300)], fill="black", width=3)
    if specks:
        for x, y in [(80, 60), (1150, 650), (700, 600)]:
            d.ellipse([(x, y), (x + 3, y + 3)], fill="black")
    return img


def test_two_views_are_found_with_their_ratios_and_places():
    views = drawing.measure(two_views())
    assert len(views) == 2
    plan, side = views
    assert plan.where == "left" and side.where == "right"
    assert plan.ratio == pytest.approx(200 / 500, rel=0.05) and plan.long_axis == "vertical"
    assert side.ratio == pytest.approx(40 / 400, rel=0.08) and side.long_axis == "horizontal"


def test_the_width_profile_shows_the_point_and_the_parallel_stretch():
    plan = drawing.measure(two_views())[0]
    w = plan.widths  # from the top end down, as shares of the widest
    assert len(w) == 10 and w[0] < 0.3 and w[1] < w[2] < w[3]
    assert all(v == pytest.approx(1.0, abs=0.05) for v in w[5:])  # the straight parallel sides


def test_specks_are_ignored():
    assert len(drawing.measure(two_views(specks=True))) == len(drawing.measure(two_views(specks=False))) == 2


def test_a_single_view():
    img, d = canvas(800, 600)
    d.rectangle([(100, 200), (700, 260)], outline="black", width=3)
    (view,) = drawing.measure(img)
    assert view.ratio == pytest.approx(60 / 600, rel=0.08) and view.where == "middle"


def test_a_blank_picture_or_a_photo_gives_no_measurements():
    blank, _ = canvas()
    assert drawing.measure(blank) is None
    rnd = random.Random(1)
    photo = Image.new("RGB", (300, 200))
    photo.putdata([(rnd.randrange(256),) * 3 for _ in range(300 * 200)])
    assert drawing.measure(photo) is None
    dark = Image.new("RGB", (300, 200), (30, 30, 30))
    assert drawing.measure(dark) is None


def test_the_summary_gives_each_view_and_how_to_use_it():
    text = drawing.summary(drawing.measure(two_views()))
    assert text.startswith(drawing.MEASURED_HEAD)
    assert "View 1 (left): " in text and "short/long side 0.40" in text and "long side vertical" in text
    assert "View 2 (right)" in text and "short/long side 0.10" in text
    assert "widths along the long side" in text
    assert drawing.summary(None) == ""


# --- views drawn at different scales (live 2026-12-17: the side view 175 px long, the bottom view 327 px) ----------

def plan_and_short_side():
    img, d = canvas()
    d.line([(300, 100), (400, 300), (400, 600), (200, 600), (200, 300), (300, 100)], fill="black", width=3)  # 500 long
    d.rectangle([(600, 300), (850, 340)], outline="black", width=3)  # 250 long, 40 tall: half the plan's scale
    return img


def test_views_at_different_scales_give_both_readings():
    views = drawing.measure(plan_and_short_side())
    text = drawing.summary(views)
    assert "View 2 is drawn shorter, at 0.50 of view 1's length" in text
    assert "its short side is 0.08 of view 1's long side" in text
    assert any(f"its own ratio, {r}," in text for r in ("0.15", "0.16"))  # 40/250, measured at 800 px across


def test_views_at_the_same_scale_get_no_scale_line():
    text = drawing.summary(drawing.measure(two_views()))
    assert "different scale" not in text



def test_the_scale_line_says_which_reading_to_use_by_default():
    # the user, 2026-12-17: "45 mm, same scale as bottom view": his views share one scale
    text = drawing.summary(drawing.measure(plan_and_short_side()))
    assert "By default the views share one scale" in text
    assert "only if the user says the views are at different scales" in text


def test_a_shorter_side_view_gives_the_depth_against_the_plan_views_length():
    img = plan_and_short_side()
    ImageDraw.Draw(img).line([(300, 110), (300, 595)], fill="black", width=2)
    v = drawing.hull_values(drawing.measure(img))
    assert v["length"] == 500 and v["depth"] == pytest.approx(40, rel=0.12)  # 40 px tall against the 500 px plan


# --- ready hull() values computed from a boat drawing (fractions from the stern, the wide end) -----------------------

def race_plan_side():
    """A bottom view pointed at the top, its sides parallel over the back 60 %, a centre line the full length and
    one line each side from 0.44 of the length (from the stern) back; and a side view, stern at the left, its
    bottom flat over the back half and rising to the bow at deck height."""
    img, d = canvas()
    d.line([(300, 100), (400, 300), (400, 600), (200, 600), (200, 300), (300, 100)], fill="black", width=3)
    d.line([(300, 108), (300, 596)], fill="black", width=2)
    for x in (250, 350):
        d.line([(x, 380), (x, 596)], fill="black", width=2)
    d.line([(600, 300), (1000, 300), (800, 340), (600, 340), (600, 300)], fill="black", width=3)
    return img


def cockpit_plan():
    """The first sketch's kind: a top view with a rectangular opening from 0.1 to 0.4 of the length from the stern,
    0.3 of the beam wide and off the centre; and a side view with a line along it (not read: a deck edge and a chine
    look alike)."""
    img, d = canvas()
    d.line([(300, 100), (400, 300), (400, 600), (200, 600), (200, 300), (300, 100)], fill="black", width=3)
    d.rectangle([(255, 400), (315, 550)], outline="black", width=2)
    d.line([(600, 300), (1000, 300), (1000, 340), (600, 340), (600, 300)], fill="black", width=3)
    d.line([(620, 320), (980, 320)], fill="black", width=2)
    return img


def test_hull_values_from_a_bottom_and_side_drawing():
    v = drawing.hull_values(drawing.measure(race_plan_side()))
    assert v["length"] == 500
    assert v["beam"] == pytest.approx(200, rel=0.06) and v["depth"] == pytest.approx(40, rel=0.12)  # one scale
    assert v["parallel_to"] == pytest.approx(0.6, abs=0.06) and "widest_at" not in v
    assert v["rocker_bow"] == pytest.approx(0.85 * v["depth"], rel=0.1) and v["rocker_stern"] == 0
    assert v["deadrise"] == 15
    assert v["strakes"][0] == 1 and v["strakes"][1] == pytest.approx(0.44, abs=0.05)
    assert "cockpit" not in v


def test_hull_values_find_an_opening_and_a_side_line():
    v = drawing.hull_values(drawing.measure(cockpit_plan()))
    x0, x1, w, depth = v["cockpit"]
    assert x0 == pytest.approx(0.1, abs=0.05) and x1 == pytest.approx(0.4, abs=0.05) and w == pytest.approx(0.3, abs=0.05)
    assert "strakes" not in v and "deadrise" not in v
    assert "chine" not in v
    assert v["rocker_bow"] == 0  # a side view with a straight bottom


def test_no_hull_values_for_drawings_that_arent_a_boat():
    assert drawing.hull_values(drawing.measure(two_views())) is not None  # pointed plan + side: a boat shape
    img, d = canvas(800, 600)
    d.rectangle([(100, 200), (700, 260)], outline="black", width=3)
    assert drawing.hull_values(drawing.measure(img)) is None  # one view
    assert drawing.hull_values(None) is None


def test_the_summary_gives_the_ready_hull_call_with_the_convention():
    text = drawing.summary(drawing.measure(race_plan_side()))
    assert "Computed hull() values (fractions of the length from the stern" in text
    assert "hull(500, " in text and "parallel_to=0.6" in text and 'deck="closed"' in text


def test_computed_rockers_never_pass_hulls_caps():
    # live 2026-12-17: rocker_bow=37 on a 43 mm hull, whose cap is 0.85 x 43 = 36.55
    assert drawing._capped(1.0, 0.85, 43) == 36 and drawing._capped(0.5, 0.85, 43) == 22
    assert drawing._capped(0.02, 0.85, 43) == 0  # under 5 %: none


def test_an_update_keeps_what_this_drawing_cant_show():
    keep = {"cockpit": (0.1, 0.6, 0.25, 38), "wall": 3}
    text = drawing.summary(drawing.measure(race_plan_side()), keep=keep)
    assert "Kept from the part before (this drawing doesn't show them): cockpit, wall." in text
    depth = drawing.hull_values(drawing.measure(race_plan_side()))["depth"]
    assert f"cockpit=(0.1, 0.6, 0.25, {round(0.6 * depth)})" in text and "wall=3" in text  # no deeper than 0.6 x depth
    own = drawing.summary(drawing.measure(cockpit_plan()), keep={"cockpit": (0.3, 0.5, 0.1, 5)})
    assert "cockpit=(0.1, 0.4, 0.3," in own and "Kept from" not in own  # what it shows wins


def test_the_scale_reading_names_the_plan_view_it_was_taken_at():
    assert drawing.scale_reading(drawing.measure(plan_and_short_side())) == "the height taken at the plan view's scale"
    img = plan_and_short_side()
    ImageDraw.Draw(img).line([(300, 110), (300, 595)], fill="black", width=2)  # a keel line: a bottom view
    assert drawing.scale_reading(drawing.measure(img)) == "the height taken at the bottom view's scale"
    assert drawing.scale_reading(drawing.measure(cockpit_plan())) is None  # one scale drawn: nothing to say
    assert drawing.scale_reading(None) is None


def test_a_summary_without_the_hull_call_for_a_plain_question():
    # live v9 2026-12-17: "what is this?" was answered "roughly 500 mm long", the default length taken as measured
    text = drawing.summary(drawing.measure(race_plan_side()), hull=False)
    assert "View 1" in text and "hull(" not in text and "500 mm" not in text
