"""Gear and rack outlines for printing: involute spur gears (20 degree pressure angle) and straight-flanked racks.
Millimetres in, METRES out, like every shape: one closed loop of lines and 3-point arcs that SolidWorks sketches
and extrudes. Each gear takes half the backlash off its teeth, so a pair has the whole of it between them."""

from __future__ import annotations

import math

from jarvis.cad.geometry import CadError
from jarvis.cad.mech import PRESSURE_ANGLE_DEG
from jarvis.cad.shapes import Arc, Line, P2, Prim

_ALPHA = math.radians(PRESSURE_ANGLE_DEG)


def _inv(a: float) -> float:
    return math.tan(a) - a


def _out(p: P2, center: P2, turn: float) -> P2:
    """A point in mm about the origin -> turned, moved to the centre, in metres."""
    c, s = math.cos(turn), math.sin(turn)
    x, y = p[0] * c - p[1] * s + center[0], p[0] * s + p[1] * c + center[1]
    return (round(x / 1000, 12), round(y / 1000, 12))


def _polar(r: float, ang: float) -> P2:
    return (r * math.cos(ang), r * math.sin(ang))


def gear_outline(teeth: int, module: float, backlash: float, center: P2 = (0.0, 0.0), angle: float = 0.0,
                 flank_lines: int = 6) -> list[Prim]:
    """The outline of a spur gear, one tooth centred on `angle` (degrees). Each flank is `flank_lines` lines along
    the involute from the base circle (or the root, if that is bigger) to the tip; a radial line drops a flank that
    starts on the base circle to the root; 3-point arcs make the tips and the roots between the teeth."""
    z, m = int(teeth), float(module)
    rp = m * z / 2
    ra, rf, rb = rp + m, rp - 1.25 * m, rp * math.cos(_ALPHA)
    rs = max(rb, rf)
    half_p = (math.pi * m / 2 - backlash / 2) / (2 * rp) + _inv(_ALPHA)  # half a tooth, in angle, at the base

    def half(r: float) -> float:
        return half_p - _inv(math.acos(min(1.0, rb / r)))

    if half(ra) <= 0:
        raise CadError("Those teeth would come to a point, sir; use more teeth or less backlash.")
    if math.pi / z - half(rs) <= 0:
        raise CadError("Those teeth would run into each other at the root, sir; use more teeth.")
    t0, t1 = math.sqrt(max(0.0, (rs / rb) ** 2 - 1)), math.sqrt((ra / rb) ** 2 - 1)
    radii = [rs] + [rb * math.sqrt(1 + (t0 + (t1 - t0) * k / flank_lines) ** 2) for k in range(1, flank_lines)] + [ra]
    step = 2 * math.pi / z
    theta0 = math.radians(angle)

    def start(i: int) -> P2:  # where tooth i begins: on the root circle, before its right flank
        return _polar(rf, theta0 + step * (i % z) - half(rs))

    pts: list[Prim] = []
    for i in range(z):
        th = theta0 + step * i
        right = [_polar(r, th - half(r)) for r in radii]
        left = [_polar(r, th + half(r)) for r in radii]
        loop: list[tuple] = []
        if rf < rs:
            loop.append(("line", start(i), right[0]))
        else:
            right[0] = start(i)
        loop += [("line", a, b) for a, b in zip(right, right[1:])]
        loop.append(("arc", right[-1], left[-1], _polar(ra, th)))
        loop += [("line", a, b) for a, b in zip(left[::-1], left[::-1][1:])]
        end = _polar(rf, th + half(rs))
        if rf < rs:
            loop.append(("line", left[0], end))
        else:
            loop[-1] = ("line", loop[-1][1], end)
        loop.append(("arc", end, start(i + 1), _polar(rf, th + step / 2)))
        for piece in loop:
            pts.append(piece)
    turn = 0.0
    out: list[Prim] = []
    for kind, a, b, *mid in pts:
        if kind == "line":
            out.append(Line(_out(a, center, turn), _out(b, center, turn)))
        else:
            out.append(Arc(_out(a, center, turn), _out(b, center, turn), _out(mid[0], center, turn)))
    return out


def rack_outline(teeth: int, module: float, backlash: float, start: P2 = (0.0, 0.0), angle: float = 0.0,
                 back: float | None = None) -> list[Prim]:
    """A straight rack: `start` is its left end on the pitch line, it runs along `angle` (degrees) for teeth x pi x
    module, its teeth point to the left of that direction and its back is `back` mm (3 modules) below the roots."""
    z, m = int(teeth), float(module)
    p, tan = math.pi * m, math.tan(_ALPHA)
    s = p / 2 - backlash / 2
    hf = 1.25 * m
    depth = 3 * m if back is None else float(back)

    def half(y: float) -> float:
        return s / 2 - y * tan

    pts: list[P2] = [(0.0, -hf)]
    for i in range(z):
        xc = (i + 0.5) * p
        pts += [(xc - half(-hf), -hf), (xc - half(m), m), (xc + half(m), m), (xc + half(-hf), -hf)]
    length = z * p
    pts += [(length, -hf), (length, -hf - depth), (0.0, -hf - depth)]
    turn = math.radians(angle)
    q = [_out(pt, start, turn) for pt in pts]
    return [Line(q[i], q[(i + 1) % len(q)]) for i in range(len(q))]
