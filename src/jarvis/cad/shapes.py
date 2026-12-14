"""Sketch shapes, as the model describes them, turned into what SolidWorks draws: lines, 3-point arcs, circles and
centerlines. Pure geometry: millimetres in, METRES out, in the two model axes of the sketch's plane (top/bottom:
x, z; front/back: x, y; right/left: z, y). The adapter maps those into the sketch itself."""

from __future__ import annotations

import math
from dataclasses import dataclass

from jarvis.cad.geometry import CadError
from jarvis.cad.units import number, present, to_m

P2 = tuple[float, float]

SHAPES = ("rectangle", "circle", "polygon", "slot", "outline", "centerline", "gear", "rack", "d_hole", "hex",
          "spline", "ellipse", "arc", "point")
MAX_PIECES = 3000  # lines, arcs and circles in one sketch: a 200-tooth gear is 2800; more is a runaway copy count


@dataclass(frozen=True)
class Line:
    a: P2
    b: P2


@dataclass(frozen=True)
class Arc:
    """From a to b through mid."""
    a: P2
    b: P2
    mid: P2


@dataclass(frozen=True)
class Circle:
    c: P2
    r: float


@dataclass(frozen=True)
class Axis:
    """A centerline: construction geometry, the axis a revolve turns around."""
    a: P2
    b: P2


@dataclass(frozen=True)
class Spline:
    """A smooth curve through the points, in order."""
    points: tuple[P2, ...]


@dataclass(frozen=True)
class Ellipse:
    """Centre, and the end points of the major and minor half-axes (absolute, not offsets)."""
    c: P2
    major: P2
    minor: P2


@dataclass(frozen=True)
class Point:
    p: P2


Prim = Line | Arc | Circle | Axis | Spline | Ellipse | Point


def _point(value, label: str) -> P2:
    """[a, b] or {"x": a, "y": b} in mm -> metres."""
    try:
        if isinstance(value, dict):
            a, b = value.get("x", value.get("a")), value.get("y", value.get("b"))
        elif isinstance(value, (list, tuple)) and len(value) >= 2:
            a, b = value[0], value[1]
        else:
            raise TypeError
        return (to_m(number({"v": a}, "v", label, positive=False)), to_m(number({"v": b}, "v", label, positive=False)))
    except (TypeError, KeyError):
        raise CadError(f"I couldn't read the {label} as a point, sir; I need two numbers in millimetres.") from None


def _angle(shape: dict, key: str = "angle", default: float = 0.0) -> float:
    """Degrees -> radians."""
    if not present(shape.get(key)):
        return math.radians(default)
    try:
        return math.radians(float(shape[key]))
    except (TypeError, ValueError):
        raise CadError("I couldn't read that angle as a number of degrees, sir.") from None


def _turn(p: P2, about: P2, ang: float) -> P2:
    if ang == 0:
        return p
    c, s = math.cos(ang), math.sin(ang)
    dx, dy = p[0] - about[0], p[1] - about[1]
    return (round(about[0] + dx * c - dy * s, 12), round(about[1] + dx * s + dy * c, 12))


def _move(p: P2, d: P2) -> P2:
    return (p[0] + d[0], p[1] + d[1])


def _map(prim: Prim, f) -> Prim:
    if isinstance(prim, Circle):
        return Circle(f(prim.c), prim.r)
    if isinstance(prim, Arc):
        return Arc(f(prim.a), f(prim.b), f(prim.mid))
    if isinstance(prim, Spline):
        return Spline(tuple(f(q) for q in prim.points))
    if isinstance(prim, Ellipse):
        return Ellipse(f(prim.c), f(prim.major), f(prim.minor))
    if isinstance(prim, Point):
        return Point(f(prim.p))
    return type(prim)(f(prim.a), f(prim.b))


def _closed(corners: list[P2]) -> list[Prim]:
    return [Line(corners[i], corners[(i + 1) % len(corners)]) for i in range(len(corners))]


def _rectangle(s: dict) -> list[Prim]:
    w, h = to_m(number(s, "width", "width")), to_m(number(s, "height", "height"))
    c = _point(s.get("center", [0, 0]), "rectangle's centre")
    corners = [(c[0] - w / 2, c[1] - h / 2), (c[0] + w / 2, c[1] - h / 2), (c[0] + w / 2, c[1] + h / 2),
               (c[0] - w / 2, c[1] + h / 2)]
    ang = _angle(s)
    return _closed([_turn(p, c, ang) for p in corners])


def _circle(s: dict) -> list[Prim]:
    return [Circle(_point(s.get("center", [0, 0]), "circle's centre"), to_m(number(s, "diameter", "diameter")) / 2)]


def _polygon(s: dict) -> list[Prim]:
    n = s.get("sides")
    if isinstance(n, bool) or not isinstance(n, (int, float)) or int(n) != n or not 3 <= n <= 64:
        raise CadError("A polygon needs a whole number of sides from 3 to 64, sir.")
    r = to_m(number(s, "diameter", "polygon's diameter across the corners")) / 2
    c = _point(s.get("center", [0, 0]), "polygon's centre")
    ang = _angle(s)
    corners = [(c[0] + r * math.cos(ang + 2 * math.pi * i / n), c[1] + r * math.sin(ang + 2 * math.pi * i / n))
               for i in range(int(n))]
    return _closed([(round(x, 12), round(y, 12)) for x, y in corners])


def _slot(s: dict) -> list[Prim]:
    length, width = to_m(number(s, "length", "slot's length")), to_m(number(s, "width", "slot's width"))
    if length <= width:
        raise CadError("A slot has to be longer than it is wide, sir; for a round hole use a circle.")
    c = _point(s.get("center", [0, 0]), "slot's centre")
    half, r = length / 2 - width / 2, width / 2
    pts = {"a": (c[0] - half, c[1] - r), "b": (c[0] + half, c[1] - r), "c": (c[0] + half, c[1] + r),
           "d": (c[0] - half, c[1] + r), "right": (c[0] + half + r, c[1]), "left": (c[0] - half - r, c[1])}
    ang = _angle(s)
    t = {k: _turn(v, c, ang) for k, v in pts.items()}
    return [Line(t["a"], t["b"]), Arc(t["b"], t["c"], t["right"]), Line(t["c"], t["d"]), Arc(t["d"], t["a"], t["left"])]


def _outline(s: dict) -> list[Prim]:
    raw = s.get("points")
    if not isinstance(raw, list) or not raw:
        raise CadError("An outline needs its points, sir: a list of positions in millimetres.")
    closed = s.get("closed", True) is not False
    if isinstance(raw[0], dict):
        raise CadError("An outline has to start at a plain point, sir, not an arc.")
    start = cur = _point(raw[0], "outline's first point")
    out: list[Prim] = []
    for item in raw[1:]:
        if isinstance(item, dict) and "through" in item:
            to = _point(item.get("to"), "arc's end point")
            out.append(Arc(cur, to, _point(item["through"], "point the arc passes through")))
        else:
            to = _point(item.get("to") if isinstance(item, dict) else item, "outline point")
            out.append(Line(cur, to))
        cur = to
    if closed:
        if len(raw) < 3 and not any(isinstance(p, Arc) for p in out):  # one arc and the line back make a D
            raise CadError("A closed outline needs at least three points, sir.")
        if math.dist(cur, start) > 1e-9:
            out.append(Line(cur, start))
    return out


def _centerline(s: dict) -> list[Prim]:
    return [Axis(_point(s.get("from"), "centerline's start"), _point(s.get("to"), "centerline's end"))]


def _d_hole(s: dict) -> list[Prim]:
    """A hole for a D-shaft: a circle with one flat (or two opposite flats), `flat` mm across from the flat to the
    far side (or across both flats). At angle 0 the flat faces the +first axis."""
    d, flat = number(s, "diameter", "D-hole's diameter"), number(s, "flat", "size across the flat")
    flats = s.get("flats", 1)
    if not present(flats):
        flats = 1
    if flats not in (1, 2):
        raise CadError("A D-hole has one flat or two, sir.")
    if not 0 < flat < d:
        raise CadError("The flat has to cut into the circle, sir: the size across it is less than the diameter.")
    r = to_m(d) / 2
    x = to_m(flat) - r if flats == 1 else to_m(flat) / 2
    h = math.sqrt(r * r - x * x)
    if flats == 1:
        pts = [Line((x, -h), (x, h)), Arc((x, h), (x, -h), (-r, 0.0))]
    else:
        pts = [Line((x, -h), (x, h)), Arc((x, h), (-x, h), (0.0, r)), Line((-x, h), (-x, -h)),
               Arc((-x, -h), (x, -h), (0.0, -r))]
    c, ang = _point(s.get("center", [0, 0]), "D-hole's centre"), _angle(s)
    return [_map(p, lambda q: _move(_turn(q, (0.0, 0.0), ang), c)) for p in pts]


def _hex(s: dict) -> list[Prim]:
    """A hexagon by its size across the flats (a nut or a hex shaft); at angle 0 a flat faces the +first axis."""
    r = to_m(number(s, "across_flats", "hexagon's size across the flats")) / math.sqrt(3)
    c, ang = _point(s.get("center", [0, 0]), "hexagon's centre"), _angle(s)
    turns = [ang + math.radians(30 + 60 * i) for i in range(6)]
    corners = [(c[0] + r * math.cos(t), c[1] + r * math.sin(t)) for t in turns]
    return _closed([(round(x, 12), round(y, 12)) for x, y in corners])


def _module(s: dict, settings) -> float:
    from jarvis.cad import mech
    module = number(s, "module", "gear module") if present(s.get("module")) else settings.module
    return mech._check_module(module, settings)


def _gear(s: dict, settings) -> list[Prim]:
    from jarvis.cad import mech
    from jarvis.cad.gears import gear_outline
    teeth = mech._check_teeth(s.get("teeth"))
    c = _point(s.get("center", [0, 0]), "gear's centre")
    ang = math.degrees(_angle(s))
    out = gear_outline(teeth, _module(s, settings), settings.backlash, (c[0] * 1000, c[1] * 1000), ang)
    if present(s.get("bore")):
        out.append(Circle(c, to_m(number(s, "bore", "gear's bore")) / 2))
    return out


def _rack(s: dict, settings) -> list[Prim]:
    from jarvis.cad import mech
    from jarvis.cad.gears import rack_outline
    n = s.get("teeth")
    if isinstance(n, bool) or not isinstance(n, (int, float)) or int(n) != n or not 1 <= n <= 200:
        raise CadError("A rack needs a whole number of teeth from 1 to 200, sir.")
    st = _point(s.get("start", [0, 0]), "rack's start")
    back = number(s, "back", "rack's back") if present(s.get("back")) else None
    return rack_outline(int(n), _module(s, settings), settings.backlash, (st[0] * 1000, st[1] * 1000),
                        math.degrees(_angle(s)), back)


def _spline(s: dict) -> list[Prim]:
    """A smooth curve through the given points; `closed` repeats the first one at the end."""
    raw = s.get("points")
    if not isinstance(raw, list) or len(raw) < 2:
        raise CadError("A spline needs at least two points, sir.")
    points = tuple(_point(value, "spline point") for value in raw)
    if s.get("closed"):
        points += (points[0],)
    return [Spline(points)]


def _ellipse(s: dict) -> list[Prim]:
    """An ellipse by its centre, its two full axis lengths in mm and the direction of its long one."""
    c = _point(s.get("center", [0, 0]), "ellipse's centre")
    major, minor = number(s, "major", "ellipse's long axis"), number(s, "minor", "ellipse's short axis")
    if minor > major:
        raise CadError("An ellipse's major axis has to be at least as long as its minor one, sir.")
    ang = _angle(s)
    rmaj, rmin = to_m(major) / 2, to_m(minor) / 2
    return [Ellipse(c, _turn((c[0] + rmaj, c[1]), c, ang), _turn((c[0] + rmin, c[1]), c, ang + math.pi / 2))]


def _arc(s: dict) -> list[Prim]:
    """Part of a circle, counter-clockwise from `start` to `end`, both in degrees."""
    if not present(s.get("start")) or not present(s.get("end")):
        raise CadError("An arc needs a start and end angle, sir.")
    r = to_m(number(s, "diameter", "arc's diameter")) / 2
    c = _point(s.get("center", [0, 0]), "arc's centre")
    start, end = _angle(s, "start"), _angle(s, "end")
    sweep = (end - start) % (2 * math.pi)
    if sweep == 0:
        raise CadError("An arc's start and end angles have to differ, sir.")
    far = (c[0] + r, c[1])
    return [Arc(_turn(far, c, start), _turn(far, c, end), _turn(far, c, start + sweep / 2))]


def _point_shape(s: dict) -> list[Prim]:
    """A single point. Not called `_point`: that name is already the helper that reads a point out of a shape."""
    if not present(s.get("at")):
        raise CadError("Where should the point go, sir?")
    return [Point(_point(s.get("at"), "point's position"))]


_MAKERS = {"rectangle": _rectangle, "circle": _circle, "polygon": _polygon, "slot": _slot, "outline": _outline,
           "centerline": _centerline, "d_hole": _d_hole, "hex": _hex, "gear": _gear, "rack": _rack,
           "spline": _spline, "ellipse": _ellipse, "arc": _arc, "point": _point_shape}
_WITH_SETTINGS = ("gear", "rack")


def _copies(prims: list[Prim], spec) -> list[Prim]:
    if not present(spec):
        return prims
    if not isinstance(spec, dict):
        raise CadError("Copies need a count and either a centre to go around or a step, sir.")
    n = spec.get("count")
    if isinstance(n, bool) or not isinstance(n, (int, float)) or int(n) != n or not 1 <= n <= 360:
        raise CadError("The number of copies has to be a whole number from 1 to 360, sir.")
    n = int(n)
    out: list[Prim] = []
    if present(spec.get("around")):
        about = _point(spec["around"], "centre to copy around")
        total = _angle(spec, default=360.0)
        full = abs(abs(math.degrees(total)) - 360) < 1e-9
        stepang = total / n if full else (total / (n - 1) if n > 1 else 0.0)
        for i in range(n):
            out += [_map(p, lambda q, a=stepang * i: _turn(q, about, a)) for p in prims]
        return out
    if present(spec.get("step")):
        d = _point(spec["step"], "step between copies")
        for i in range(n):
            out += [_map(p, lambda q, k=i: _move(q, (d[0] * k, d[1] * k))) for p in prims]
        return out
    raise CadError("Copies need either a centre to go around or a step between them, sir.")


def to_prims(shapes, settings=None) -> list[Prim]:
    """Every shape (with its copies) as SolidWorks pieces. Raises CadError with a sentence for the user. Gears and
    racks take their default module and their backlash from the print settings."""
    if settings is None:
        from jarvis.cad.mech import PrintSettings
        settings = PrintSettings()
    if not isinstance(shapes, list) or not shapes:
        raise CadError("What should I sketch, sir? Give me the shapes and their sizes.")
    out: list[Prim] = []
    for s in shapes:
        if not isinstance(s, dict):
            raise CadError("I couldn't read that shape, sir.")
        kind = str(s.get("type") or "").strip().lower()
        maker = _MAKERS.get(kind)
        if maker is None:
            raise CadError(f"I can sketch a {', '.join(SHAPES)}, sir.")
        made = maker(s, settings) if kind in _WITH_SETTINGS else maker(s)
        out += _copies(made, s.get("copies"))
        if len(out) > MAX_PIECES:
            raise CadError("That is too much for one sketch, sir; let's split it into smaller ones.")
    return out
