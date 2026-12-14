"""Involute gear and rack outlines: millimetres in, metres out, one closed loop of lines and 3-point arcs."""

import math

import pytest

from jarvis.cad.gears import gear_outline, rack_outline
from jarvis.cad.geometry import CadError
from jarvis.cad.shapes import Arc, Circle, Line, to_prims


def all_points(prims):
    out = []
    for p in prims:
        out += [p.a, p.b] + ([p.mid] if isinstance(p, Arc) else [])
    return out


def crossings(prims, r):
    """Angles (radians) where the outline crosses the circle of radius r (metres)."""
    out = []
    for p in prims:
        if not isinstance(p, Line):
            continue
        (x1, y1), (x2, y2) = p.a, p.b
        r1, r2 = math.hypot(x1, y1), math.hypot(x2, y2)
        if (r1 - r) * (r2 - r) <= 0 and r1 != r2:
            t = (r - r1) / (r2 - r1)  # good enough on short pieces
            dx, dy = x2 - x1, y2 - y1  # refine on the segment: solve |a + t d| = r
            a2, b2, c2 = dx * dx + dy * dy, 2 * (x1 * dx + y1 * dy), x1 * x1 + y1 * y1 - r * r
            disc = b2 * b2 - 4 * a2 * c2
            for t in ((-b2 + math.sqrt(disc)) / (2 * a2), (-b2 - math.sqrt(disc)) / (2 * a2)):
                if -1e-9 <= t <= 1 + 1e-9:
                    out.append(math.atan2(y1 + t * dy, x1 + t * dx))
                    break
    return out


def tooth_thickness_at(prims, r):
    """The arc thickness of the tooth centred on angle 0 at radius r."""
    angs = crossings(prims, r)
    left = min(a for a in angs if a > 0)
    right = max(a for a in angs if a < 0)
    return (left - right) * r


def test_gear_outline_radii():
    pts = all_points(gear_outline(15, 1.5, 0.3))
    r = [math.hypot(*p) * 1000 for p in pts]
    assert max(r) == pytest.approx(12.75, abs=1e-6) and min(r) == pytest.approx(9.375, abs=1e-6)


@pytest.mark.parametrize("teeth", [8, 15, 45, 120])
def test_gear_outline_is_one_closed_loop(teeth):
    prims = gear_outline(teeth, 1.5, 0.3)
    assert all(isinstance(p, (Line, Arc)) for p in prims)
    for p, q in zip(prims, prims[1:] + prims[:1]):
        assert math.dist(p.b, q.a) < 1e-9


def test_tooth_thickness_at_pitch_circle_has_the_backlash():
    # on the pitch circle r = 11.25: arc thickness 2.2062 mm (pi*1.5/2 - 0.15)
    assert tooth_thickness_at(gear_outline(15, 1.5, 0.3), 11.25e-3) * 1000 == pytest.approx(2.2062, abs=0.01)


def test_a_tooth_is_centred_on_the_angle():
    prims = gear_outline(15, 1.5, 0.3, angle=10)
    tips = [a for a in (math.degrees(math.atan2(p.mid[1], p.mid[0])) for p in prims
                        if isinstance(p, Arc) and math.hypot(*p.mid) > 12.7e-3)]
    assert min(tips, key=lambda t: abs(t - 10)) == pytest.approx(10, abs=1e-6)


def test_gear_outline_moves_to_its_centre():
    pts = all_points(gear_outline(15, 1.5, 0.3, center=(40, -5)))
    cx = (max(p[0] for p in pts) + min(p[0] for p in pts)) / 2
    assert max(math.hypot(p[0] - 0.04, p[1] + 0.005) for p in pts) * 1000 == pytest.approx(12.75, abs=1e-6)
    assert cx == pytest.approx(0.04, abs=1e-3)


def test_45_teeth_fit_in_one_sketch():
    assert len(to_prims([{"type": "gear", "teeth": 45, "module": 1.5, "center": [0, 0]}])) <= 3000


def test_200_teeth_fit_in_one_sketch():
    assert len(to_prims([{"type": "gear", "teeth": 200, "module": 1.5, "center": [0, 0]}])) <= 3000


def test_gear_shape_takes_a_bore_and_the_default_module():
    from jarvis.cad.mech import PrintSettings
    prims = to_prims([{"type": "gear", "teeth": 20, "center": [0, 0], "bore": 5.3}], PrintSettings(module=2.0))
    (bore,) = [p for p in prims if isinstance(p, Circle)]
    assert bore.r == pytest.approx(0.00265)
    assert max(math.hypot(*q) for q in all_points([p for p in prims if not isinstance(p, Circle)])) == (
        pytest.approx(0.022))  # 2 * (20 + 2) / 2


def test_gear_shape_refuses_bad_teeth_and_tiny_modules():
    with pytest.raises(CadError, match="whole number of teeth"):
        to_prims([{"type": "gear", "teeth": 5, "module": 1.5}])
    with pytest.raises(CadError, match="won't print"):
        to_prims([{"type": "gear", "teeth": 20, "module": 0.5}])


def test_rack_is_a_closed_outline_with_its_pitch():
    prims = rack_outline(5, 1.5, 0.3, start=(0, 0))
    for p, q in zip(prims, prims[1:] + prims[:1]):
        assert math.dist(p.b, q.a) < 1e-9
    pts = all_points(prims)
    assert max(p[0] for p in pts) * 1000 == pytest.approx(5 * math.pi * 1.5)
    assert max(p[1] for p in pts) * 1000 == pytest.approx(1.5)  # the tips one module above the pitch line
    tips = sorted({round(p.a[0] * 1000, 6) for p in prims if isinstance(p, Line)
                   and p.a[1] == pytest.approx(1.5e-3) and p.b[1] == pytest.approx(1.5e-3)})
    assert len(tips) == 5 and tips[1] - tips[0] == pytest.approx(math.pi * 1.5)


def test_rack_tooth_thickness_at_the_pitch_line_has_the_backlash():
    prims = rack_outline(3, 1.5, 0.3, start=(0, 0))
    xs = sorted(x for p in prims if isinstance(p, Line) and (p.a[1] - 0) * (p.b[1] - 0) < 0
                for x in [p.a[0] + (p.b[0] - p.a[0]) * (0 - p.a[1]) / (p.b[1] - p.a[1])])
    assert (xs[1] - xs[0]) * 1000 == pytest.approx(math.pi * 1.5 / 2 - 0.15)


def test_d_hole_has_its_flat():  # 5 mm, flat 4.5: the line is 2.0 mm from the centre
    prims = to_prims([{"type": "d_hole", "diameter": 5, "flat": 4.5, "center": [10, 0]}])
    (line,) = [p for p in prims if isinstance(p, Line)]
    (arc,) = [p for p in prims if isinstance(p, Arc)]
    assert line.a[0] * 1000 == pytest.approx(12.0) and line.b[0] * 1000 == pytest.approx(12.0)
    assert arc.mid == pytest.approx((0.0075, 0.0))  # round on the far side
    assert math.dist(line.b, arc.a) < 1e-12 and math.dist(arc.b, line.a) < 1e-12


def test_d_hole_with_two_flats():  # the 28BYJ-48's 5 mm shaft, 3 mm across the flats
    prims = to_prims([{"type": "d_hole", "diameter": 5, "flat": 3, "flats": 2, "center": [0, 0]}])
    lines = [p for p in prims if isinstance(p, Line)]
    assert len(lines) == 2 and sorted(round(p.a[0] * 1000, 6) for p in lines) == [-1.5, 1.5]
    for p, q in zip(prims, prims[1:] + prims[:1]):
        assert math.dist(p.b, q.a) < 1e-12


def test_d_hole_flat_must_be_inside_the_circle():
    with pytest.raises(CadError, match="flat"):
        to_prims([{"type": "d_hole", "diameter": 5, "flat": 5}])


def test_hex_takes_its_size_across_the_flats():
    prims = to_prims([{"type": "hex", "across_flats": 5.5, "center": [0, 0]}])
    assert len(prims) == 6
    xs = [p.a[0] for p in prims]
    assert max(xs) * 1000 == pytest.approx(5.5 / 2)  # a flat faces +x at angle 0
    assert max(math.hypot(*p.a) for p in prims) * 1000 == pytest.approx(5.5 / math.sqrt(3))
