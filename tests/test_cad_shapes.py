"""Sketch shapes -> the lines, arcs, circles and centerlines SolidWorks draws. Pure geometry, millimetres in,
metres out, in the two model axes of the sketch's plane (top: x, z; front: x, y; right: z, y)."""

import math

import pytest

from jarvis.cad.geometry import CadError
from jarvis.cad.shapes import SHAPES, Arc, Axis, Circle, Ellipse, Line, Point, Spline, to_prims


def pts(prims):
    return [(type(p).__name__, *[tuple(round(c * 1000, 3) for c in v) if isinstance(v, tuple) else round(v * 1000, 3)
                                 for v in p.__dict__.values()]) for p in prims]


def test_rectangle_is_four_lines_round_its_centre():
    prims = to_prims([{"type": "rectangle", "width": 100, "height": 60, "center": [10, 0]}])
    assert all(isinstance(p, Line) for p in prims) and len(prims) == 4
    corners = {tuple(round(c * 1000, 3) for c in p.a) for p in prims}
    assert corners == {(-40.0, -30.0), (60.0, -30.0), (60.0, 30.0), (-40.0, 30.0)}


def test_a_rotated_rectangle_turns_about_its_centre():
    prims = to_prims([{"type": "rectangle", "width": 20, "height": 2, "center": [0, 0], "angle": 90}])
    xs = sorted({round(p.a[0] * 1000, 3) for p in prims})
    ys = sorted({round(p.a[1] * 1000, 3) for p in prims})
    assert xs == [-1.0, 1.0] and ys == [-10.0, 10.0]


def test_circle_takes_a_diameter():
    (c,) = to_prims([{"type": "circle", "diameter": 8.4, "center": [35, -15]}])
    assert isinstance(c, Circle) and c.r == pytest.approx(0.0042) and c.c == pytest.approx((0.035, -0.015))


def test_polygon_corners_sit_on_the_diameter():
    prims = to_prims([{"type": "polygon", "sides": 6, "diameter": 20}])
    assert len(prims) == 6
    for p in prims:
        assert math.hypot(*p.a) == pytest.approx(0.01)
    assert prims[0].a == pytest.approx((0.01, 0.0))  # the first corner on the +first axis


def test_slot_is_two_lines_and_two_round_ends():
    prims = to_prims([{"type": "slot", "length": 30, "width": 10, "center": [0, 0]}])
    lines = [p for p in prims if isinstance(p, Line)]
    arcs = [p for p in prims if isinstance(p, Arc)]
    assert len(lines) == 2 and len(arcs) == 2
    assert {tuple(round(v * 1000, 3) for v in a.mid) for a in arcs} == {(15.0, 0.0), (-15.0, 0.0)}


def test_slot_must_be_longer_than_wide():
    with pytest.raises(CadError, match="longer than it is wide"):
        to_prims([{"type": "slot", "length": 10, "width": 10}])


def test_outline_with_lines_and_an_arc_closes_itself():
    prims = to_prims([{"type": "outline", "points": [[0, 0], [40, 0], {"to": [40, 20], "through": [50, 10]},
                                                     [0, 20]]}])
    kinds = [type(p).__name__ for p in prims]
    assert kinds == ["Line", "Arc", "Line", "Line"]  # the last line closes back to the start
    assert prims[1].mid == pytest.approx((0.05, 0.01))
    assert prims[-1].b == pytest.approx((0.0, 0.0))


def test_an_open_outline_stays_open():
    prims = to_prims([{"type": "outline", "closed": False, "points": [[0, 0], [10, 0], [10, 10]]}])
    assert len(prims) == 2


def test_outline_needs_three_points_to_close():
    with pytest.raises(CadError, match="at least"):
        to_prims([{"type": "outline", "points": [[0, 0], [10, 0]]}])


def test_one_arc_closed_by_a_line_is_an_outline():
    # live 2026-12-10: a hull's cross-section, the deck line and one arc down through the keel, was refused
    prims = to_prims([{"type": "outline", "points": [[520, 430], {"to": [-520, 430], "through": [0, 80]}]}])
    assert [type(p).__name__ for p in prims] == ["Arc", "Line"]
    assert prims[1].b == pytest.approx((0.52, 0.43))


def test_centerline_is_the_axis_for_a_revolve():
    (ax,) = to_prims([{"type": "centerline", "from": [0, -10], "to": [0, 10]}])
    assert isinstance(ax, Axis) and ax.a == pytest.approx((0.0, -0.01))


def test_copies_around_a_centre_like_clock_markers():
    prims = to_prims([{"type": "circle", "diameter": 4, "center": [0, 80], "copies": {"count": 12,
                                                                                       "around": [0, 0]}}])
    assert len(prims) == 12
    angles = sorted(round(math.degrees(math.atan2(p.c[1], p.c[0])) % 360, 3) for p in prims)
    assert angles == [float(a) for a in range(0, 360, 30)]
    assert all(math.hypot(*p.c) == pytest.approx(0.08) for p in prims)


def test_copies_around_also_turn_the_shape():
    prims = to_prims([{"type": "rectangle", "width": 2, "height": 10, "center": [0, 80],
                       "copies": {"count": 4, "around": [0, 0]}}])
    assert len(prims) == 16
    # the copy at 90 degrees lies along the first axis: 10 long that way, 2 across
    quarter = prims[4:8]
    xs = [p.a[0] for p in quarter]
    ys = [p.a[1] for p in quarter]
    assert max(xs) - min(xs) == pytest.approx(0.01) and max(ys) - min(ys) == pytest.approx(0.002)


def test_copies_along_a_step():
    prims = to_prims([{"type": "circle", "diameter": 5, "center": [0, 0], "copies": {"count": 3, "step": [20, 0]}}])
    assert [round(p.c[0] * 1000, 3) for p in prims] == [0.0, 20.0, 40.0]


def test_copies_over_part_of_a_turn_include_both_ends():
    prims = to_prims([{"type": "circle", "diameter": 2, "center": [10, 0],
                       "copies": {"count": 3, "around": [0, 0], "angle": 90}}])
    assert [round(math.degrees(math.atan2(p.c[1], p.c[0])), 3) for p in prims] == [0.0, 45.0, 90.0]


def test_unknown_shape_says_what_it_can_draw():
    with pytest.raises(CadError, match="rectangle, circle, polygon, slot, outline"):
        to_prims([{"type": "star", "size": 10}])


def test_bad_numbers_are_sentences():
    with pytest.raises(CadError, match="diameter"):
        to_prims([{"type": "circle", "diameter": -3}])
    with pytest.raises(CadError, match="point"):
        to_prims([{"type": "circle", "diameter": 3, "center": "middle"}])


def test_no_shapes_is_a_question():
    with pytest.raises(CadError, match="What should I sketch"):
        to_prims([])


def test_too_many_pieces_are_refused():
    with pytest.raises(CadError, match="too much for one sketch"):
        to_prims([{"type": "polygon", "sides": 60, "diameter": 10, "copies": {"count": 100, "step": [1, 0]}}])


# --- spline, ellipse, arc and point (2026-12-09) -------------------------------------------------------------------
def test_spline_ellipse_arc_and_point():
    sp, = to_prims([{"type": "spline", "points": [[0, 0], [10, 5], [20, 0]]}])
    assert sp == Spline(((0.0, 0.0), (0.01, 0.005), (0.02, 0.0)))
    el, = to_prims([{"type": "ellipse", "center": [0, 0], "major": 40, "minor": 20, "angle": 90}])
    assert el.c == (0.0, 0.0)
    assert el.major == pytest.approx((0.0, 0.02), abs=1e-12) and el.minor == pytest.approx((-0.01, 0.0), abs=1e-12)
    arc, = to_prims([{"type": "arc", "center": [0, 0], "diameter": 20, "start": 0, "end": 90}])
    assert isinstance(arc, Arc)
    assert arc.a == pytest.approx((0.01, 0.0), abs=1e-12) and arc.b == pytest.approx((0.0, 0.01), abs=1e-12)
    assert arc.mid == pytest.approx((0.01 * math.cos(math.pi / 4), 0.01 * math.sin(math.pi / 4)))
    assert to_prims([{"type": "point", "at": [5, 5]}]) == [Point((0.005, 0.005))]
    assert {"spline", "ellipse", "arc", "point"} <= set(SHAPES)


def test_a_closed_spline_ends_where_it_starts():
    sp, = to_prims([{"type": "spline", "points": [[0, 0], [10, 5], [20, 0]], "closed": True}])
    assert sp.points[0] == sp.points[-1] and len(sp.points) == 4


def test_an_arc_the_long_way_round():
    arc, = to_prims([{"type": "arc", "center": [0, 0], "diameter": 20, "start": 90, "end": 0}])  # 270 degrees, ccw
    assert arc.mid == pytest.approx((-0.01 * math.cos(math.pi / 4), -0.01 * math.sin(math.pi / 4)))


def test_new_shapes_copy_around_a_centre_and_along_a_step():
    pts = to_prims([{"type": "point", "at": [10, 0], "copies": {"count": 4, "around": [0, 0]}}])
    assert [p.p for p in pts] == [pytest.approx(q, abs=1e-12) for q in [(0.01, 0), (0, 0.01), (-0.01, 0), (0, -0.01)]]
    els = to_prims([{"type": "ellipse", "center": [0, 0], "major": 40, "minor": 20,
                     "copies": {"count": 2, "step": [100, 0]}}])
    assert els[1].c == pytest.approx((0.1, 0.0)) and els[1].major == pytest.approx((0.12, 0.0))
    sps = to_prims([{"type": "spline", "points": [[0, 0], [10, 0]], "copies": {"count": 2, "step": [0, 10]}}])
    assert sps[1].points == (pytest.approx((0.0, 0.01)), pytest.approx((0.01, 0.01)))


def test_bad_new_shapes_are_refused():
    with pytest.raises(CadError, match="two points"):
        to_prims([{"type": "spline", "points": [[0, 0]]}])
    with pytest.raises(CadError, match="major"):
        to_prims([{"type": "ellipse", "center": [0, 0], "major": 10, "minor": 20}])
    with pytest.raises(CadError, match="start and end"):
        to_prims([{"type": "arc", "center": [0, 0], "diameter": 20, "start": 30, "end": 30}])
    with pytest.raises(CadError, match="point"):
        to_prims([{"type": "point"}])

