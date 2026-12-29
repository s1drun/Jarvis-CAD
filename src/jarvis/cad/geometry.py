"""Geometry rules that need no SolidWorks: which edges and faces words like "vertical edges" or "top face" mean,
and the hole checks. Everything here is in METRES (the API's unit) in SolidWorks' model space, where Y is up:
the Top plane's normal is +Y, so a part extruded from the Top plane grows upwards along Y."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Callable

TOL = 1e-5  # 0.01 mm: geometry from the API is exact to far better than this

Vec = tuple[float, float, float]


class CadError(Exception):
    """A problem to tell the user, worded as a spoken sentence."""


@dataclass(frozen=True)
class EdgeInfo:
    handle: Any  # the adapter's own reference (a COM Edge2); only the adapter looks inside
    start: Vec
    end: Vec
    kind: str = "line"  # "line", "circle" (start == end when it is a whole circle) or "other"
    seam: bool = False  # the same face on both sides: the seam of a cylinder, which can't be filleted


@dataclass(frozen=True)
class FaceInfo:
    handle: Any
    planar: bool
    normal: Vec | None  # outward unit normal of a planar face, else None
    box_min: Vec
    box_max: Vec
    area: float = 0.0
    # Cylindrical faces only: axis point, axis direction, radius, whether the surface faces the axis (a hole,
    # not a boss) and how many degrees of the circle the face covers (a hole is 180 or more; a fillet 90).
    cyl_origin: Vec | None = None
    cyl_axis: Vec | None = None
    cyl_radius: float = 0.0
    cyl_inward: bool = False
    cyl_span_deg: float = 0.0


Box = tuple[Vec, Vec]

_EDGE_WORDS = {"": "all", "everything": "all", "every": "all", "vertical": "vertical", "uprights": "vertical",
               "top": "top", "upper": "top", "bottom": "bottom", "lower": "bottom"}
EDGE_SELECTORS = "all edges, vertical edges, top edges and bottom edges"
FACE_SELECTORS = "top, bottom, front, back, left or right"


def edge_selector(text: str) -> str:
    """'all vertical edges' -> 'vertical'. Anything else is a CadError saying what can be done."""
    key = re.sub(r"\b(?:the|of|part|block|body|edges?|all|my)\b|[^a-z]", "", str(text).lower())
    which = _EDGE_WORDS.get(key)
    if which is None:
        raise CadError(f"I can select {EDGE_SELECTORS}, sir; I can't pick edges by any other description.")
    return which


def _near(a: float, b: float) -> bool:
    return abs(a - b) <= TOL


def select_edges(edges: list[EdgeInfo], box: Box, which: str) -> list[EdgeInfo]:
    """The edges a selector means, never cylinder seams. Raises CadError when none match."""
    lo, hi = box
    chosen = []
    for e in edges:
        if e.seam:
            continue
        if which == "all":
            ok = True
        elif which == "vertical":
            ok = (e.kind == "line" and _near(e.start[0], e.end[0]) and _near(e.start[2], e.end[2])
                  and not _near(e.start[1], e.end[1]))
        elif which == "top":
            ok = _near(e.start[1], hi[1]) and _near(e.end[1], hi[1])
        elif which == "bottom":
            ok = _near(e.start[1], lo[1]) and _near(e.end[1], lo[1])
        else:
            raise CadError(f"I can select {EDGE_SELECTORS}, sir.")
        if ok:
            chosen.append(e)
    if not chosen:
        name = "edges" if which == "all" else f"{which} edges"
        raise CadError(f"I can't find any {name} on the part, sir.")
    return chosen


FACE_DIRS = {"top": (1, 1.0), "bottom": (1, -1.0), "front": (2, 1.0), "back": (2, -1.0), "right": (0, 1.0),
              "left": (0, -1.0)}


def pick_face(faces: list[FaceInfo], box: Box, which: str, near: Vec | None = None,
              normal_of: Callable[[FaceInfo], Vec | None] | None = None) -> FaceInfo:
    """The flat face looking `which` way (top +Y, bottom -Y, front +Z, back -Z, right +X, left -X): the outermost
    one that way, or with `near` (a model point, metres) the one closest to that point. With `normal_of` (a curved
    face's outward normal, roughly), a curved face looking that way (within 45 degrees) stands in when no flat one
    does: a hull's deck that rises to the bow."""
    key = re.sub(r"\b(?:the|face|surface|side)\b", "", str(which).lower()).strip()
    if key not in FACE_DIRS:
        raise CadError(f"I can pick the {FACE_SELECTORS} face, sir; I can't pick a face by any other description.")
    axis, sign = FACE_DIRS[key]
    found = [f for f in faces if f.planar and f.normal is not None and f.normal[axis] * sign > 1 - 1e-6]
    if not found and normal_of is not None:
        def looks(f: FaceInfo) -> bool:
            n = normal_of(f)
            return n is not None and n[axis] * sign > math.sqrt(0.5)
        found = [f for f in faces if not f.planar and looks(f)]
        if not found:
            raise CadError(f"There is no {key} face, sir.")
        if near is None:
            def reach(f: FaceInfo) -> float:  # how far out that way the curved face goes
                return max(f.box_max[axis] * sign, f.box_min[axis] * sign)
            level = max(reach(f) for f in found)
            return max((f for f in found if _near(reach(f), level)), key=lambda f: f.area)
    if not found:
        raise CadError(f"There is no flat {key} face, sir.")
    if near is not None:
        def gap(f: FaceInfo) -> float:
            return math.dist(near, tuple(min(max(near[i], f.box_min[i]), f.box_max[i]) for i in range(3)))
        return min(found, key=gap)
    level = max(f.box_max[axis] * sign for f in found)
    outer = [f for f in found if _near(f.box_max[axis] * sign, level)]
    if len(outer) > 1:
        # islands inside a face (the middle of an engraved A) are level with it: the face around them all is meant
        around = [f for f in outer if all(_inside(o, f) for o in outer)]
        if len(around) == 1:
            return around[0]
        raise CadError(f"There is more than one {key} face, sir; give me a point near the one you mean.")
    return outer[0]


def _inside(inner: FaceInfo, outer: FaceInfo) -> bool:
    """`inner`'s bounding box lies within `outer`'s."""
    return all(outer.box_min[i] - TOL <= inner.box_min[i] and inner.box_max[i] <= outer.box_max[i] + TOL
               for i in range(3))


# --- sketch planes ------------------------------------------------------------------------------------
# A sketch's points are given in the two MODEL axes of its plane, so a number means the same place on every face:
# normal Y (top, bottom): [x, z]; normal Z (front, back): [x, y]; normal X (right, left): [z, y].
_IN_PLANE = {1: (0, 2), 2: (0, 1), 0: (2, 1)}
PLANE_AXES_TEXT = "top or bottom: [x, z]; front or back: [x, y]; right or left: [z, y]"


def plane_axes(xform) -> tuple[int, int, int]:
    """(normal axis, first axis, second axis) of a sketch from its ModelToSketchTransform's ArrayData (3x3
    rotation by rows, then the translation): the model axis that becomes the sketch's own z is the normal."""
    normal = max(range(3), key=lambda i: abs(xform[3 * i + 2]))
    if abs(xform[3 * normal + 2]) < 1 - 1e-6:
        raise CadError("I can only sketch on planes and faces square to the part's axes, sir.")
    return (normal, *_IN_PLANE[normal])


def to_sketch(xform, point) -> tuple[float, float]:
    """A point in the plane's two model axes (metres) -> the sketch's own x, y. Live 2026-12-08: a model point p
    maps to p * R + t (row vector), e.g. on the Top plane sketch y is model -Z."""
    normal, u, v = plane_axes(xform)
    p = [0.0, 0.0, 0.0]
    p[u], p[v] = point[0], point[1]
    return tuple(sum(p[i] * xform[3 * i + j] for i in range(3)) + xform[9 + j] for j in range(2))  # type: ignore


# --- holes ----------------------------------------------------------------------------------------------

# Diameters in mm. Clearance holes (ISO 273 fine and medium) and tap drills (coarse threads).
_CLEARANCE_FINE = {"M3": 3.2, "M4": 4.3, "M5": 5.3, "M6": 6.4, "M8": 8.4, "M10": 10.5, "M12": 13.0}
_CLEARANCE_MEDIUM = {"M3": 3.4, "M4": 4.5, "M5": 5.5, "M6": 6.6, "M8": 9.0, "M10": 11.0, "M12": 13.5}
_TAP_DRILL = {"M3": 2.5, "M4": 3.3, "M5": 4.2, "M6": 5.0, "M8": 6.8, "M10": 8.5, "M12": 10.2}
_STANDARD_TOL_MM = 0.05
_SUGGEST_WITHIN_MM = 0.6
MIN_EDGE_DISTANCE = 1.5  # centre-to-edge distance, in hole diameters
# A round inside face at least half as wide as the part is a bore or a shelled inside (live 2026-12-08: a shelled
# 200 mm disc), not a hole for a fastener.
OPENING_SHARE = 0.5
OPENING_NOTE = "a large round opening (a bore or a shelled inside), not a fastener hole"


@dataclass(frozen=True)
class Hole:
    diameter_mm: float
    centre_mm: Vec
    axis: Vec
    edge_distance_mm: float | None  # approximate, from the bounding box
    note: str = ""  # what is wrong with it, or ""


def standard_note(diameter_mm: float) -> str:
    """'' for a standard size, else which clearance size it is probably meant to be."""
    for table in (_CLEARANCE_FINE, _CLEARANCE_MEDIUM, _TAP_DRILL):
        if any(abs(diameter_mm - d) <= _STANDARD_TOL_MM for d in table.values()):
            return ""
    size, d = min(_CLEARANCE_FINE.items(), key=lambda kv: abs(kv[1] - diameter_mm))
    if abs(d - diameter_mm) <= _SUGGEST_WITHIN_MM:
        return f"not a standard size; {size} clearance is {d:g} mm"
    return "not a standard hole size"


def holes(faces: list[FaceInfo], box: Box) -> list[Hole]:
    """The round holes in a part, from its cylindrical faces (a hole split into two half faces counts once)."""
    seen: dict[tuple, Hole] = {}
    lo, hi = box
    for f in faces:
        if f.cyl_origin is None or f.cyl_axis is None or not f.cyl_inward or f.cyl_span_deg < 170:
            continue
        axis = f.cyl_axis
        k = max(range(3), key=lambda i: abs(axis[i]))
        sign = 1.0 if axis[k] >= 0 else -1.0
        axis = (axis[0] * sign, axis[1] * sign, axis[2] * sign)
        centre = tuple(f.cyl_origin[i] if i != k else (f.box_min[i] + f.box_max[i]) / 2 for i in range(3))
        d_mm = 2 * f.cyl_radius * 1000
        key = (round(d_mm, 3), k, *(round(centre[i] * 1000, 3) for i in range(3) if i != k))
        if key in seen:
            continue
        # Distance from the axis to the nearest outer side, across the two directions that are not the axis.
        across = [i for i in range(3) if i != k]
        dist = min(min(centre[i] - lo[i], hi[i] - centre[i]) for i in across) * 1000
        notes = []
        span = min(hi[i] - lo[i] for i in across) * 1000
        if d_mm >= OPENING_SHARE * span:  # half the part across or more: no fastener rules apply to it
            notes.append(OPENING_NOTE)
        else:
            n = standard_note(d_mm)
            if n:
                notes.append(n)
            if dist < MIN_EDGE_DISTANCE * d_mm - 1e-6:
                notes.append(f"only about {dist:.1f} mm from an edge; at least {MIN_EDGE_DISTANCE * d_mm:.1f} mm "
                             f"(1.5 diameters) is safer")
        seen[key] = Hole(round(d_mm, 2), tuple(round(c * 1000, 2) for c in centre), axis, round(dist, 2),
                         "; ".join(notes))
    return list(seen.values())


def hole_faces(faces: list[FaceInfo], box: Box, diameter_mm: float, tol_mm: float = 0.1) -> list[FaceInfo]:
    """Every inward round face (a hole, span 170 degrees or more) of that diameter in mm, within `tol_mm`. A hole
    split into two half faces gives both. `[]` when there is none. `box` is the part's box, for symmetry with
    holes(): the size alone decides here."""
    return [f for f in faces if f.cyl_origin is not None and f.cyl_axis is not None and f.cyl_inward
            and f.cyl_span_deg >= 170 and abs(2000 * f.cyl_radius - diameter_mm) <= tol_mm + 1e-9]


def to_mm(v: float) -> float:
    return round(v * 1000, 3)


def length(a: Vec, b: Vec) -> float:
    return math.dist(a, b)
