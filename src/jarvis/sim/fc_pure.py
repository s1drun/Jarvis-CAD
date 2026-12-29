"""Job and result files and the plain-data helpers fc_job.py needs.

Imported by Jarvis and, next to fc_job.py, inside FreeCAD's own Python (3.13): the standard library and the
shared jarvis modules only. Numbers are mm unless a name says otherwise; `face_info` is the one place that turns
FreeCAD's mm into the metres FaceInfo holds."""

from __future__ import annotations

import dataclasses
import json
import math
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from jarvis.cad.geometry import FaceInfo, Vec
from jarvis.sim import pick
from jarvis.sim.pick import to_sw

SCHEMA = 1
ANALYSES = ("static", "thermomech", "frequency", "buckling")
JOB_FILE = "job.json"
RESULT_FILE = "result.json"


@dataclass
class JobSpec:
    analysis: str
    step: str
    frame: str
    material: dict
    supports: list[dict] = field(default_factory=list)
    loads: list[dict] = field(default_factory=list)
    film: dict | None = None
    free_hold: bool = False
    mesh_mm: float | None = None
    modes: int = 5
    gap_face: dict | None = None
    probes: list[list[float]] = field(default_factory=list)
    picture: str | None = None
    gravity: bool = False
    ref_temp_c: float = 20.0
    part_name: str = ""  # for the picture's title only
    body: str | None = None  # "largest": a STEP of several bodies apart is tested as its biggest alone
    mesh_only: bool = False  # only mesh at mesh_mm and give the node count: no solve, no picture


def write_job(job_dir: Path, spec: JobSpec) -> Path:
    path = Path(job_dir) / JOB_FILE
    path.write_text(json.dumps({"schema": SCHEMA, **dataclasses.asdict(spec)}, indent=2), encoding="utf-8")
    return path


def read_job(job_dir: Path) -> JobSpec:
    data = json.loads((Path(job_dir) / JOB_FILE).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.pop("schema", None) != SCHEMA:
        raise ValueError("job.json has a schema this version does not read")
    try:
        return JobSpec(**data)
    except TypeError as e:  # a key this version does not know, or one it needs missing
        raise ValueError(f"job.json does not fit this version: {e}") from None


SOLVER_DIR = "ccx"  # CalculiX's working folder in the job folder


def clear_old_outputs(job_dir: Path, spec: JobSpec) -> None:
    """Remove an earlier run's solver folder and picture: every run of a study shares one job folder, and an old
    Mesh.frd or picture must never pass for this run's."""
    shutil.rmtree(Path(job_dir) / SOLVER_DIR, ignore_errors=True)
    if spec.picture:
        try:
            (Path(job_dir) / spec.picture).unlink()
        except FileNotFoundError:
            pass


def write_result(job_dir: Path, result: dict) -> None:
    (Path(job_dir) / RESULT_FILE).write_text(json.dumps(result, indent=2), encoding="utf-8")


def read_result(job_dir: Path) -> dict:
    try:
        data = json.loads((Path(job_dir) / RESULT_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"ok": False, "error": "crashed"}
    return data if isinstance(data, dict) and "ok" in data else {"ok": False, "error": "crashed"}


TOUCH_MM = 1e-3  # bodies this close touch: the same value groups them and is the fuse's fuzzy value
BODIES_FILE = "bodies.json"  # the pairwise gaps between a STEP's bodies, measured once per study


def touch_groups(gaps: list[list[float]], touch: float = TOUCH_MM) -> list[list[int]]:
    """The bodies in groups that touch (gap <= `touch`, through any chain), each sorted, in order of first body."""
    n = len(gaps)
    group = list(range(n))

    def root(i: int) -> int:
        while group[i] != i:
            group[i] = group[group[i]]
            i = group[i]
        return i

    for i in range(n):
        for j in range(i + 1, n):
            if gaps[i][j] <= touch:
                group[root(i)] = root(j)
    out: dict[int, list[int]] = {}
    for i in range(n):
        out.setdefault(root(i), []).append(i)
    return sorted(out.values(), key=lambda g: g[0])


def pick_bodies(gaps: list[list[float]], volumes: list[float], body: str | None) -> tuple[str, list[int]]:
    """Which bodies to test: ("all", every body) when they all touch; with `body` "largest", ("largest", the
    touching group of the largest volume, a lone body being a group of one); else ("ask", [])."""
    groups = touch_groups(gaps)
    if len(groups) == 1:
        return "all", groups[0]
    if body == "largest":
        return "largest", max(groups, key=lambda g: sum(float(volumes[i]) for i in g))
    return "ask", []


def body_gaps(job_dir: Path, n: int, key: str, measure) -> list[list[float]]:
    """The n x n gaps between the STEP's bodies: read from the job folder when this study measured them already
    (the same `key`, the STEP's size), else `measure()`d and kept there. Every run of a study shares the folder."""
    path = Path(job_dir) / BODIES_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("n") == n and data.get("key") == key and len(data.get("gaps") or ()) == n:
            return [[float(c) for c in row] for row in data["gaps"]]
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    gaps = [[float(c) for c in row] for row in measure()]
    try:
        path.write_text(json.dumps({"n": n, "key": key, "gaps": gaps}), encoding="utf-8")
    except OSError:
        pass
    return gaps


SIG_FIGURES = 6


def sig(x, figures: int = SIG_FIGURES) -> float:
    """`x` kept to `figures` significant figures: a result is never rounded to fixed decimals, which turns a real
    tiny value (the hull's 4e-5 MPa) into 0. Zero, infinities and NaN come back as they are."""
    x = float(x)
    if x == 0 or not math.isfinite(x):
        return x
    return round(x, figures - 1 - math.floor(math.log10(abs(x))))


def _m(v) -> Vec:
    return tuple(float(c) / 1000 for c in v)  # type: ignore[return-value]


def face_info(plain: dict, handle) -> FaceInfo:
    """Plain face data from FreeCAD in mm -> a FaceInfo in metres."""
    normal = plain.get("normal")
    cyl_origin, cyl_axis = plain.get("cyl_origin"), plain.get("cyl_axis")
    return FaceInfo(
        handle=handle, planar=bool(plain.get("planar")),
        normal=None if normal is None else tuple(float(c) for c in normal),  # type: ignore[arg-type]
        box_min=_m(plain["box_min"]), box_max=_m(plain["box_max"]), area=float(plain.get("area_mm2", 0.0)) / 1e6,
        cyl_origin=None if cyl_origin is None else _m(cyl_origin),
        cyl_axis=None if cyl_axis is None else tuple(float(c) for c in cyl_axis),  # type: ignore[arg-type]
        cyl_radius=float(plain.get("cyl_radius_mm", 0.0)) / 1000, cyl_inward=bool(plain.get("cyl_inward")),
        cyl_span_deg=float(plain.get("cyl_span_deg", 0.0)))


def wall_mm(box_mm: tuple[Vec, Vec], hole_diameters_mm: list[float]) -> float:
    """The thinnest wall: the smaller of the box's smallest extent and the smallest hole diameter."""
    lo, hi = box_mm
    return min([hi[i] - lo[i] for i in range(3)] + [float(d) for d in hole_diameters_mm])


def first_mesh_mm(box_mm: tuple[Vec, Vec], hole_diameters_mm: list[float]) -> float:
    """First mesh: the smaller of a twentieth of the part's diagonal and half its thinnest wall or smallest hole."""
    lo, hi = box_mm
    diag = math.dist(lo, hi)
    return max(0.2, min(diag / 20, wall_mm(box_mm, hole_diameters_mm) / 2))


def _seg_dist(p: Vec, a: Vec, b: Vec) -> float:
    ab = [b[i] - a[i] for i in range(3)]
    len2 = sum(c * c for c in ab)
    t = 0.0 if len2 == 0 else max(0.0, min(1.0, sum((p[i] - a[i]) * ab[i] for i in range(3)) / len2))
    return math.dist(p, [a[i] + t * ab[i] for i in range(3)])


def _edge_dist(p: Vec, edges: list[list[Vec]]) -> float:
    best = math.inf
    for line in edges:
        if len(line) == 1:
            best = min(best, math.dist(p, line[0]))
        for a, b in zip(line, line[1:]):
            best = min(best, _seg_dist(p, a, b))
    return best


def near_edges(point: Vec, edges: list[list[Vec]], within: float) -> bool:
    return _edge_dist(point, edges) <= within


def peak_edge(point: Vec, kinds: list[tuple[str, list[list[Vec]]]], within: float) -> str | None:
    """Which kind of sharp edge ("support", "load", "corner") a peak at `point` sits at: the kind of the nearest
    edge within `within` (on a tie, the first kind listed); None when no edge is that near."""
    best: tuple[float, str] | None = None
    for name, edges in kinds:
        d = _edge_dist(point, edges)
        if d <= within and (best is None or d < best[0]):
            best = (d, name)
    return None if best is None else best[1]


def zone_max(coords: list[Vec], values: list[float], edges: list[list[Vec]], zone: float) -> float | None:
    """The largest value among nodes farther than `zone` from every edge polyline; None if none is. Nodes are
    tried from the highest value down, so a real mesh (tens of thousands of nodes) stops at the first far one."""
    for i in sorted(range(len(values)), key=lambda k: values[k], reverse=True):
        if _edge_dist(coords[i], edges) > zone:
            return values[i]
    return None


def band_max(coords: list[Vec], values: list[float], near_held: list[bool], edges: list[list[Vec]],
             zone: float) -> float | None:
    """The largest value among nodes that are not within the band of the held face (`near_held`) and farther than
    `zone` from every edge polyline in `edges`; None if none is. For a peak at the held face's edge: the stress a
    short way in from the hold, where a root's bending stress is, instead of the whole far part."""
    for i in sorted(range(len(values)), key=lambda k: values[k], reverse=True):
        if not near_held[i] and _edge_dist(coords[i], edges) > zone:
            return values[i]
    return None


def three_two_one(vertices: list[Vec]) -> list[tuple[int, tuple[bool, bool, bool]]]:
    """Three corners that stop rigid motion and nothing else: A holds x, y and z; B the two axes other than the
    A-B direction's dominant one; C the axis dominant in the normal of plane ABC. [(vertex index, (x, y, z))]."""
    if len(vertices) < 3:
        raise ValueError("three vertices are needed")
    a = min(range(len(vertices)), key=lambda i: tuple(vertices[i]))
    b = max(range(len(vertices)), key=lambda i: math.dist(vertices[i], vertices[a]))
    ab = [vertices[b][i] - vertices[a][i] for i in range(3)]
    ab_len = math.sqrt(sum(c * c for c in ab))

    def off_line(i: int) -> float:
        ap = [vertices[i][k] - vertices[a][k] for k in range(3)]
        cr = _cross(ab, ap)
        return math.sqrt(sum(c * c for c in cr)) / ab_len if ab_len else 0.0

    c = max((i for i in range(len(vertices)) if i not in (a, b)), key=off_line)
    ac = [vertices[c][i] - vertices[a][i] for i in range(3)]
    n = _cross(ab, ac)
    ab_axis = max(range(3), key=lambda i: abs(ab[i]))
    n_axis = max(range(3), key=lambda i: abs(n[i]))
    return [(a, (True, True, True)),
            (b, tuple(i != ab_axis for i in range(3))),  # type: ignore[list-item]
            (c, tuple(i == n_axis for i in range(3)))]  # type: ignore[list-item]


def _cross(u, v) -> list[float]:
    return [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]


def _dot(u, v) -> float:
    return sum(u[i] * v[i] for i in range(3))


def face_move(coords, disp, face_nodes: list[int], normal: Vec, held: bool) -> float:
    """Held face: the largest displacement along `normal` over its nodes. Free: how much the part's extent along
    `normal` grew (deformed minus undeformed)."""
    if held:
        return max((abs(_dot(disp[i], normal)) for i in face_nodes), default=0.0)
    before = [_dot(p, normal) for p in coords]
    after = [_dot(p, normal) + _dot(d, normal) for p, d in zip(coords, disp)]
    return (max(after) - min(after)) - (max(before) - min(before))


def _solve3(a: list[list[float]], b: list[float]) -> list[float] | None:
    """a x = b for a 3 x 3 system (Cramer); None when it is singular."""
    def det(m):
        return (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
                + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]))
    d = det(a)
    if abs(d) <= 1e-12 * (abs(a[0][0]) + abs(a[1][1]) + abs(a[2][2])) ** 3:
        return None
    out = []
    for k in range(3):
        m = [row[:] for row in a]
        for r in range(3):
            m[r][k] = b[r]
        out.append(det(m) / d)
    return out


def _unturn(points: list[list[float]], w: list[float], centre: list[float]) -> None:
    """Turn the points by minus the rotation vector `w` about `centre` (Rodrigues), in place."""
    angle = math.sqrt(_dot(w, w))
    if angle == 0.0:
        return
    k = [-c / angle for c in w]
    c, s = math.cos(angle), math.sin(angle)
    for p in points:
        r = [p[i] - centre[i] for i in range(3)]
        cr, dt = _cross(k, r), _dot(k, r)
        for i in range(3):
            p[i] = centre[i] + r[i] * c + cr[i] * s + k[i] * dt * (1 - c)


def bbox_growth(coords, disp) -> tuple[float, float, float]:
    """How much the part's bounding box grew along x, y and z, once its rigid motion is taken out: a part held at
    a few points may also turn a little, and a turned box is wider than the part grew. The motion is a least-squares
    translation and small rotation of the original nodes onto the displaced ones, removed in a few rounds."""
    n = len(coords)
    before = [list(map(float, p)) for p in coords]
    now = [[before[i][k] + float(disp[i][k]) for k in range(3)] for i in range(n)]
    if n >= 3:
        centre = [sum(p[k] for p in before) / n for k in range(3)]
        for _ in range(4):
            cn = [sum(p[k] for p in now) / n for k in range(3)]
            a = [[0.0] * 3 for _ in range(3)]
            b = [0.0, 0.0, 0.0]
            for p, q in zip(before, now):
                r = [p[k] - centre[k] for k in range(3)]
                u = [q[k] - cn[k] - r[k] for k in range(3)]
                rr = _dot(r, r)
                for i in range(3):
                    for j in range(3):
                        a[i][j] += (rr if i == j else 0.0) - r[i] * r[j]
                cu = _cross(r, u)
                b = [b[i] + cu[i] for i in range(3)]
            w = _solve3(a, b)
            if w is None or sum(c * c for c in w) < 1e-24:
                break
            _unturn(now, w, cn)
    out = []
    for k in range(3):
        after = [p[k] for p in now]
        was = [p[k] for p in before]
        out.append((max(after) - min(after)) - (max(was) - min(was)))
    return tuple(out)  # type: ignore[return-value]


ASK_ROUND_DIRECTION = ("Which way does the load on that round face push, sir: down, up, left, right, forward or "
                       "back? Into and out mean nothing on a curved face.")


def outward_normal(faces: list[FaceInfo]) -> Vec | None:
    """The faces' area-weighted outward normal (a unit vector, the part's frame), or None when any face is curved
    (a hole's or a round outside's normal goes all round) or the normals cancel."""
    total = [0.0, 0.0, 0.0]
    for f in faces:
        if not f.planar or f.normal is None:
            return None
        w = f.area if f.area > 0 else 1.0
        total = [total[i] + f.normal[i] * w for i in range(3)]
    size = math.sqrt(_dot(total, total))
    weight = sum(f.area if f.area > 0 else 1.0 for f in faces)
    if not faces or size < 1e-6 * weight:
        return None
    return tuple(c / size for c in total)  # type: ignore[return-value]


def force_vector(direction: str, outward: Vec | None, frame: str) -> Vec | None:
    """A force's direction in the part's frame: `into` the face is minus its outward normal, `out` plus it (L8: a
    force with no direction pulls); a word is the SolidWorks-frame vector mapped back. None: `into`/`out` on faces
    without one normal (ask ASK_ROUND_DIRECTION)."""
    if direction in ("into", "out"):
        if outward is None:
            return None
        sign = -1.0 if direction == "into" else 1.0
        return tuple(sign * c for c in outward)  # type: ignore[return-value]
    return pick.from_sw(pick.DIRECTION_VECTORS[direction], frame)


def pressure_pulls(direction: str, outward: Vec | None, frame: str) -> bool | None:
    """Whether a pressure pulls (FreeCAD's Reversed; a positive pressure pushes into the face, L8). A pressure acts
    square to the face, so a direction word only says push or pull: it pulls when the word points out of the face.
    None: a word on faces without one normal (ask ASK_ROUND_DIRECTION)."""
    if direction in ("into", "out"):
        return direction == "out"
    if outward is None:
        return None
    return _dot(outward, pick.from_sw(pick.DIRECTION_VECTORS[direction], frame)) > 0


def growth_in_sw(growth: Vec, frame: str) -> Vec:
    """A bounding-box growth (x, y, z in the part's frame) along the SolidWorks x, y, z. Growth is an extent:
    the axes swap with the frame, the sign (grew or shrank) stays."""
    out = [0.0, 0.0, 0.0]
    for k in range(3):
        unit = [0.0, 0.0, 0.0]
        unit[k] = 1.0
        mapped = to_sw(tuple(unit), frame)  # type: ignore[arg-type]
        out[max(range(3), key=lambda i: abs(mapped[i]))] = float(growth[k])
    return tuple(out)  # type: ignore[return-value]


def _box_dist(p: Vec, lo: Vec, hi: Vec) -> float:
    return math.sqrt(sum(max(lo[i] - p[i], 0.0, p[i] - hi[i]) ** 2 for i in range(3)))


def where_words(point: Vec, faces: list[FaceInfo], box_mm: tuple[Vec, Vec], concave: list[list[Vec]],
                within: float, frame: str) -> str:
    """Where a point is, in words: 'at the inside corner', 'at the 5 mm hole', 'on the top face' (the outermost
    one that way) or 'near the top face', else 'on the curved face'. Everything is mm, in the part's frame."""
    p = to_sw(point, frame)
    if near_edges(p, [[to_sw(v, frame) for v in line] for line in concave], within):
        return "at the inside corner"
    if not faces:
        return "on the curved face"
    lo, hi = pick.box_to_sw(box_mm, frame)
    words = {(axis, sign): w for w, (axis, sign) in pick.geometry.FACE_DIRS.items()}

    def dist(f: FaceInfo) -> float:
        if f.cyl_origin is not None and f.cyl_axis is not None and f.cyl_inward:
            d = [p[i] - f.cyl_origin[i] for i in range(3)]
            along = _dot(d, f.cyl_axis)
            radial = math.sqrt(max(0.0, sum((d[i] - along * f.cyl_axis[i]) ** 2 for i in range(3))))
            return math.hypot(radial - f.cyl_radius, _box_dist(p, f.box_min, f.box_max))
        return _box_dist(p, f.box_min, f.box_max)

    face = min((pick.in_sw(f, frame) for f in faces), key=dist)
    if face.cyl_origin is not None and face.cyl_inward and face.cyl_span_deg >= 170:
        return f"at the {2 * face.cyl_radius:g} mm hole"
    if face.planar and face.normal is not None:
        axis = max(range(3), key=lambda i: abs(face.normal[i]))
        if abs(face.normal[axis]) > 1 - 1e-6:
            sign = 1.0 if face.normal[axis] > 0 else -1.0
            word = words[(axis, sign)]
            edge = hi[axis] if sign > 0 else lo[axis]
            outermost = abs(face.box_max[axis] - edge) < 1e-3 if sign > 0 else abs(face.box_min[axis] - edge) < 1e-3
            return f"on the {word} face" if outermost else f"near the {word} face"
    return "on the curved face"


def outward_tris(tris, opposite, points) -> list[tuple[int, int, int]]:
    """The surface triangles wound so their normal ((b - a) x (c - a)) points out of the part: away from the corner
    of their tet that is not on them (`opposite`, one index per triangle)."""
    out = []
    for (a, b, c), d in zip(tris, opposite):
        pa, pb, pc, pd = points[a], points[b], points[c], points[d]
        n = _cross([pb[k] - pa[k] for k in range(3)], [pc[k] - pa[k] for k in range(3)])
        out.append((int(a), int(c), int(b)) if _dot(n, [pd[k] - pa[k] for k in range(3)]) > 0
                   else (int(a), int(b), int(c)))
    return out


def project_tris(points: list[Vec], tris: list[tuple[int, int, int]], values: list[float],
                 frame: str) -> list[tuple[list[tuple[float, float]], float]]:
    """Isometric view from the (+1, +1, +1) side in the part's up-frame; triangles back to front (nearest last).
    Each is ([three (screen x, screen y)], mean value of its nodes). Triangles wound outward (outward_tris) that
    turn away from the viewer are left out: the back of the part never shows through its front."""
    s2, s3, s6 = math.sqrt(2), math.sqrt(3), math.sqrt(6)
    screen, depth = [], []
    for q in points:
        x, y, z = to_sw(q, frame)
        screen.append(((x - z) / s2, (-x + 2 * y - z) / s6))
        depth.append((x + y + z) / s3)
    def facing(t) -> bool:  # counter-clockwise on screen: its outward normal points at the viewer
        (ax, ay), (bx, by), (cx, cy) = (screen[i] for i in t)
        return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax) > 0

    order = sorted((t for t in tris if facing(t)), key=lambda t: sum(depth[i] for i in t) / 3)
    return [([screen[i] for i in t], sum(values[i] for i in t) / 3) for t in order]
