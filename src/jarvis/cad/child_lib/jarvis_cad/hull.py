"""hull(): a boat hull as one valid CadQuery solid, built the way OpenCascade handles well.

Coordinates: x along the length from 0 at the stern (the transom) to `length` at the bow; y across, centred on 0;
z up, the lowest point of the keel at z = 0 and the gunwale (sheer, flat) at z = `depth`. So the bounding box is
exactly length x beam x depth.

How it is built (never shell() on a smooth loft, which fails on curved hulls):
- the outer hull is a loft through cross-sections sampled along the length: each section is the lower half of a
  superellipse (round bilge for bilge=2, flatter bottom and harder bilge for larger values), or with a chine a
  flared side down to a hard corner and a V bottom below it; the half-beam follows a plan shape (pointed or round
  bow, transom or pointed stern, widest where asked) and the keel rises toward each end by its rocker. The sections
  run on up past the gunwale and the loft is cut flat there, so the deck (or the rim) is a true plane;
- a hollow hull is that solid minus an inner loft through the same sections shrunk by the wall (sides, bottom and
  transom `wall` thick; the narrow tip of the bow stays solid): its sides run on up past the gunwale so the cut
  opens the top, or, with a closed deck, stop a wall below it;
- a cockpit is a round-cornered pocket cut down from the flat deck;
- a V bottom (deadrise) rises in straight lines from a keel line on the centre; lifting strakes are thin strips
  under the bottom, the hull itself moved down a little and cut to a narrow band, so they follow its shape;
- seats (thwarts) are slabs across the boat, cut to the outer hull's shape and fused to it.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import cadquery as cq

_SECTION_POINTS = 33  # points on each section's curve (odd: one at the keel)
_CHINE_SIDE = 6  # points down each side to a chine
_CHINE_BOTTOM = 21  # points across a chined bottom, chine to chine
_CHINE_TUCK = 0.9  # a chine's half-beam as a share of the gunwale's: the side flares out above it
_STATIONS = 24
_WIDEST = 0.45  # where the beam is widest by default, as a share of the length from the stern
_TRANSOM_SHARE = 0.78  # a transom's width as a share of the beam, with the widest point at its default


def _check(name: str, value, low: float, high: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"hull(): {name} must be a number") from None
    if not low <= v <= high:
        raise ValueError(f"hull(): {name} must be between {low:g} and {high:g}, not {v:g}")
    return v


@dataclass(frozen=True)
class _Plan:
    beam: float
    bow: str
    stern: str
    widest: float
    rocker_bow: float
    rocker_stern: float
    bilge: float
    chine: float | None
    vee: float = 0.0  # tan of the deadrise: 0 for no V
    full_aft: bool = False  # straight parallel sides: the full beam from the transom to the widest point

    def half_beam(self, t: float) -> float:
        """Half the beam at t (0 stern .. 1 bow)."""
        w = self.widest
        if t >= w:
            u = (t - w) / (1 - w)
            f = math.sqrt(max(0.0, 1 - u ** 2)) if self.bow == "round" else 1 - u ** 2
        else:
            u = (w - t) / w
            # the transom narrows less as the widest point moves aft: the full beam with it at the stern
            drop = (1 - _TRANSOM_SHARE) * min(w / _WIDEST, 1) if self.stern == "transom" else 1.0
            if self.full_aft:
                drop = 0.0
            f = 1 - drop * u ** 2
        return max(f * self.beam / 2, self.beam * 0.004, 0.3)

    def keel(self, t: float) -> float:
        """Height of the keel above its lowest point (at the widest point) at t."""
        w = self.widest
        if t >= w:
            return self.rocker_bow * ((t - w) / (1 - w)) ** 2
        return self.rocker_stern * ((w - t) / w) ** 2

    def section(self, b: float, keel: float, top: float) -> list[tuple[float, float]]:
        """A cross-section from (b, top) round the keel (0, keel) to (-b, top)."""
        if self.chine is None:
            return _curve(b, keel, top, self.bilge, self.vee)
        bc = b * _CHINE_TUCK
        if self.vee:
            zc = keel + min(self.vee * bc, 0.8 * (top - keel))  # where the V bottom meets the side
        else:
            zc = keel + self.chine * (top - keel)
        side = [(b + (bc - b) * i / (_CHINE_SIDE - 1), top + (zc - top) * i / (_CHINE_SIDE - 1))
                for i in range(_CHINE_SIDE)]
        bottom = []
        for i in range(1, _CHINE_BOTTOM - 1):
            s = 1 - 2 * i / (_CHINE_BOTTOM - 1)
            # a V: straight with a deadrise, else a little hollow toward the keel
            bottom.append((bc * s, keel + (zc - keel) * abs(s) ** (1.0 if self.vee else 1.3)))
        return side + bottom + [(-y, z) for y, z in reversed(side)]

    def stations(self) -> list[float]:
        ts = {0.5 - 0.5 * math.cos(math.pi * i / (_STATIONS - 1)) for i in range(_STATIONS)}
        ts.add(self.widest)
        return sorted(ts)


def _curve(b: float, keel: float, top: float, bilge: float, vee: float = 0.0) -> list[tuple[float, float]]:
    """The lower half of a superellipse from (b, top) round the keel (0, keel) to (-b, top); with a deadrise (`vee`
    its tan) the bottom is lifted to a V from the keel, kept below 80 % of the height at the side."""
    c = top - keel
    vee = min(vee, 0.8 * c / b) if b > 0 else 0.0
    pts = []
    for i in range(_SECTION_POINTS):
        th = math.pi * i / (_SECTION_POINTS - 1)
        cs, sn = math.cos(th), math.sin(th)
        y = b * math.copysign(abs(cs) ** (2 / bilge), cs)
        z = top - c * abs(sn) ** (2 / bilge)
        if vee:
            z = max(z, keel + vee * abs(y))
        pts.append((y, z))
    pts[0], pts[-1] = (b, top), (-b, top)
    return pts


def _wire(x: float, pts: list[tuple[float, float]]) -> cq.Wire:
    return cq.Wire.makePolygon([cq.Vector(x, y, z) for y, z in pts], close=True)


def _below(solid: cq.Solid, top: float, length: float, beam: float) -> cq.Solid:
    """The part of `solid` below the plane z = top: a flat, true plane where it is cut."""
    box = cq.Solid.makeBox(length * 1.2 + 2, beam * 2 + 2, top * 3 + 2,
                           pnt=cq.Vector(-length * 0.1 - 1, -beam - 1, top - (top * 3 + 2)))
    return solid.intersect(box)


def hull(length, beam, depth, bow="pointed", stern="transom", rocker=0.0, bilge=2.5, wall=None, seats=0,
         seat_height=None, seat_width=None, seat_thickness=None, deck=None, cockpit=None, widest_at=None,
         rocker_bow=None, rocker_stern=None, chine=None, deadrise=None, strakes=None,
         parallel_to=None) -> cq.Workplane:
    """A boat hull, sizes in mm, as a Workplane holding one solid (see the module's note for the axes).

    bow: "pointed" or "round"; stern: "transom" (flat) or "pointed".
    rocker: how far the keel rises toward the bow (half that at a transom, all of it at a pointed stern), mm; 0 for
      a straight keel. rocker_bow / rocker_stern set each end on its own (rocker_stern=0: the bottom rises only
      toward the bow); rocker_bow may go up to 0.85 of the depth, the bottom rising nearly to the deck.
    widest_at: where the beam is widest, as a share of the length from the stern (default 0.45; 0 = widening all
      the way to a transom the full beam wide; at least 0.2 with a pointed stern). The keel is lowest there too.
    parallel_to: None, or straight parallel sides: the full beam from the transom to this share of the length
      (0.05-0.8), then the taper to the bow; instead of widest_at, and only with a transom.
    bilge: 2 = round bottom; 3-6 = flatter bottom with a harder turn of the bilge.
    chine: None, or a hard chine (a corner along the side) at this share of the side's height above the keel
      (0.1-0.8): the side flares out above it, a V bottom below it; with a deadrise the chine is where that V
      meets the side instead.
    deadrise: None, or a V bottom: the angle in degrees (0-35) the bottom rises from a keel line on the centre.
    strakes: None, or (count per side 1-4, start): lifting strakes, thin strips under a V bottom from `start` (a
      share of the length from the stern) back to the transom.
    wall: None for a solid hull; a thickness in mm for a hollow one, open-topped unless deck="closed".
    deck: None (open if hollow) or "closed" (a flat deck `wall` thick over a hollow hull).
    cockpit: (start, end, width, depth): an opening cut down into the closed deck (or a solid hull's top) from
      start to end as shares of the length from the stern, width as a share of the beam, centred, depth in mm.
    seats: a number of thwarts, spaced evenly between 20 % and 70 % of the length, or a list of
      (x, width, thickness) with x from the stern; only for an open hollow hull. seat_height: top of the seats
      above the keel (default 55 % of the depth); seat_width/seat_thickness for a number of seats (defaults 8 % of
      the length within 150-300 mm, and 6 % of the depth within 5-30 mm, scaled down for small models)."""
    length = _check("length", length, 20, 50000)
    beam = _check("beam", beam, 5, length)
    depth = _check("depth", depth, 3, length)
    if bow not in ("pointed", "round"):
        raise ValueError('hull(): bow must be "pointed" or "round"')
    if stern not in ("transom", "pointed"):
        raise ValueError('hull(): stern must be "transom" or "pointed"')
    if deck not in (None, "open", "closed"):
        raise ValueError('hull(): deck must be None (open) or "closed"')
    closed = deck == "closed"
    rocker = _check("rocker", rocker, 0, depth * 0.6)
    r_bow = rocker if rocker_bow is None else _check("rocker_bow", rocker_bow, 0, depth * 0.85)  # up to near the deck
    if rocker_stern is None:
        r_stern = r_bow * (0.5 if stern == "transom" else 1.0)
    else:
        r_stern = _check("rocker_stern", rocker_stern, 0, depth * 0.6)
    widest = _WIDEST if widest_at is None else _check("widest_at", widest_at, 0, 0.8)
    if parallel_to is not None:
        if widest_at is not None:
            raise ValueError("hull(): give parallel_to or widest_at, not both")
        if stern != "transom":
            raise ValueError("hull(): parallel_to needs a transom stern")
        widest = _check("parallel_to", parallel_to, 0.05, 0.8)
    if stern == "pointed" and widest < 0.2:
        raise ValueError("hull(): widest_at must be at least 0.2 with a pointed stern")
    bilge = _check("bilge", bilge, 1.5, 8)
    chine = None if chine is None else _check("chine", chine, 0.1, 0.8)
    if wall is not None:
        wall = _check("wall", wall, 0.4, min(beam, depth) / 4)
    if closed and wall is not None and seats:
        raise ValueError("hull(): seats go in an open hollow hull, not under a closed deck")
    vee = 0.0 if deadrise is None else math.tan(math.radians(_check("deadrise", deadrise, 0, 35)))
    strake_set = None
    if strakes is not None:
        try:
            count, start = strakes
            count, start = int(count), float(start)
        except (TypeError, ValueError):
            count, start = -1, -1.0
        if not (1 <= count <= 4 and 0.1 <= start <= 1):
            raise ValueError("hull(): strakes is (count per side 1-4, start as a share of the length from the stern "
                             "0.1-1)")
        if not vee:
            raise ValueError("hull(): strakes go on a V bottom: give deadrise (degrees) too")
        strake_set = (count, start)
    plan = _Plan(beam, bow, stern, widest, r_bow, r_stern, bilge, chine, vee, parallel_to is not None)

    rise = depth * 0.1 + 1
    sections = []
    for t in plan.stations():
        b = plan.half_beam(t)
        pts = plan.section(b, plan.keel(t), depth)
        sections.append(_wire(t * length, [(b, depth + rise)] + pts + [(-b, depth + rise)]))
    outer = _below(cq.Solid.makeLoft(sections, False), depth, length, beam)
    body = outer
    if wall is not None:
        body = outer.cut(_inner(length, depth, plan, wall, closed))
        if not closed:
            for x, w, th, h in _seats(seats, length, depth, seat_height, seat_width, seat_thickness):
                slab = cq.Solid.makeBox(w, beam * 1.5, th, pnt=cq.Vector(x - w / 2, -beam * 0.75, h - th))
                body = body.fuse(slab.intersect(outer))
    if cockpit is not None:
        if wall is not None and not closed:
            raise ValueError('hull(): a cockpit is cut into a closed deck: add deck="closed" (or make it solid)')
        body = body.cut(_cockpit(cockpit, length, depth, plan, wall))
    if strake_set is not None:
        for strip in _strakes(outer, strake_set, length, depth, plan):
            body = body.fuse(strip)
    body = body.clean()
    solids = body.Solids()
    if len(solids) != 1:
        raise ValueError(f"hull(): the hull came out as {len(solids)} solids; try other sizes")
    return cq.Workplane("XY").add(solids[0])


def _inner(length, depth, plan: _Plan, wall, closed) -> cq.Solid:
    """The inside of a hollow hull: the outer sections shrunk by the wall, from the transom's inside face (or where
    a pointed stern is wide enough) to where the bow gets too narrow; its sides run up past the gunwale, or up to
    a wall below it under a closed deck."""
    top = depth - wall if closed else depth
    usable = []
    fine = [i / 400 for i in range(401)]
    for t in sorted(set(fine) | set(plan.stations())):
        x = t * length
        b = plan.half_beam(t) - wall
        keel = plan.keel(t) + wall
        if x < wall or b < max(wall, plan.beam * 0.03) or top - keel < wall * 2:
            continue
        usable.append(t)
    if len(usable) < 3:
        raise ValueError("hull(): the wall is too thick for a hull this small")
    t0, t1 = usable[0], usable[-1]
    ts = [t0] + [t for t in plan.stations() if t0 < t < t1] + [t1]
    rise = depth * 0.1 + wall
    sections = []
    for t in ts:
        x = max(t * length, wall)
        b = plan.half_beam(t) - wall
        pts = plan.section(b, plan.keel(t) + wall, top)
        sections.append(_wire(x, [(b, top + rise)] + pts + [(-b, top + rise)]))
    inner = cq.Solid.makeLoft(sections, False)
    return _below(inner, top, length, plan.beam) if closed else inner


def _strakes(outer: cq.Solid, strake_set, length, depth, plan: _Plan) -> list:
    """Each strake: the outer hull moved down by its height, cut to a narrow band along the length, minus the hull
    itself; so it follows the bottom, and nothing goes below the keel."""
    count, start = strake_set
    h = max(min(depth * 0.04, plan.beam * 0.02), 0.4)
    w = max(plan.beam * 0.025, 0.8)
    lowered = outer.translate(cq.Vector(0, 0, -h))
    reach = plan.half_beam(start) * 0.85
    out = []
    for k in range(1, count + 1):
        for side in (1, -1):
            y = side * reach * k / (count + 1)
            band = cq.Solid.makeBox(start * length + 1, w, depth * 2, pnt=cq.Vector(-1, y - w / 2, 0))
            strip = lowered.intersect(band).cut(outer)
            if strip.Volume() > 0:
                out.append(strip)
    return out


def _cockpit(cockpit, length, depth, plan: _Plan, wall) -> cq.Solid:
    """A round-cornered pocket down from the deck, checked to fit inside the deck and above the keel."""
    try:
        x0, x1, wf, cd = (float(v) for v in cockpit)
    except (TypeError, ValueError):
        raise ValueError("hull(): cockpit is (start, end, width, depth): start and end as shares of the length "
                         "from the stern, width as a share of the beam, depth in mm") from None
    if not (0 <= x0 < x1 <= 1 and 0 < wf < 1 and 0 < cd < depth):
        raise ValueError("hull(): cockpit is (start, end, width, depth): 0 <= start < end <= 1 as shares of the "
                         "length from the stern, width a share of the beam below 1, depth in mm below the depth")
    half = wf * plan.beam / 2
    margin = (wall or 0) + max(plan.beam * 0.03, 1)
    floor = max(wall or 0, depth * 0.05, 1)
    for i in range(21):
        t = x0 + (x1 - x0) * i / 20
        if plan.half_beam(t) - margin < half:
            raise ValueError(f"hull(): the cockpit is wider than the deck at {t:.2f} of the length: make it "
                             "narrower or move it toward the widest point")
        if depth - plan.keel(t) - floor < cd:
            raise ValueError(f"hull(): the cockpit is deeper than the hull at {t:.2f} of the length: make it "
                             "shallower")
    cl, cw = (x1 - x0) * length, 2 * half
    pocket = (cq.Workplane("XY").workplane(offset=depth - cd).center((x0 + x1) / 2 * length, 0)
              .rect(cl, cw).extrude(cd + depth * 0.1 + 1).edges("|Z").fillet(min(cl, cw) * 0.3))
    return pocket.val()


def _seats(seats, length, depth, seat_height, seat_width, seat_thickness):
    """(x, width, thickness, top height) of each seat."""
    h = depth * 0.55 if seat_height is None else _check("seat_height", seat_height, depth * 0.1, depth)
    if isinstance(seats, (int, float)) and not isinstance(seats, bool):
        n = int(seats)
        if n < 0 or n > 10:
            raise ValueError("hull(): seats must be 0 to 10, or a list of (x, width, thickness)")
        w = seat_width if seat_width is not None else min(max(length * 0.08, min(150, length * 0.08)), 300)
        th = seat_thickness if seat_thickness is not None else min(max(depth * 0.06, min(5, depth * 0.06)), 30)
        xs = [length * 0.45] if n == 1 else [length * (0.2 + 0.5 * i / (n - 1)) for i in range(n)]
        return [(x, float(w), float(th), h) for x in xs]
    out = []
    for s in seats or []:
        x, w, th = (float(v) for v in s)
        if not (0 < x < length and 0 < w < length and 0 < th < depth):
            raise ValueError("hull(): each seat is (x from the stern, width, thickness), all inside the hull")
        out.append((x, w, th, h))
    return out
