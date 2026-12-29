"""The script FreeCADCmd runs: one FEM study on the STEP in a job folder.

Runs inside FreeCAD's own Python (freecad.run_job's boot code puts `src` on sys.path and the job folder in
sys.argv[1]); never imported by Jarvis or its unit tests. Reads job.json, writes result.json and the picture named
in the job. The FreeCAD calls are the ones the plan's Ledger (L1-L10) recorded on FreeCAD 26.3. This is the only
module that may import FreeCAD, numpy or matplotlib; everything decidable on plain data lives in fc_pure and pick.

Every number is mm, N, MPa, K inside FreeCAD; temperatures leave as degrees C. Face words, `near` points,
directions, face centres and growth are in the SolidWorks frame (Y up); the part's own frame is `job.frame`."""

from __future__ import annotations

import math
import os
import shutil
import sys
import traceback
from pathlib import Path

from jarvis.cad import geometry
from jarvis.cad.geometry import CadError, FaceInfo
from jarvis.sim import fc_pure, pick

KIND_WORDS = {"static": "strength", "thermomech": "heat", "frequency": "vibration", "buckling": "buckling"}
EPS_MM = 0.01  # offset for the concave-edge test (Ledger L3)
TANGENT_COS = math.cos(math.radians(5))  # faces meeting within 5 degrees of flat: a fillet seam, never sharp
PICTURE_PX = 1080


class Failure(Exception):
    """A failure with its error word for result.json ("step", "bodies", "faces", "mesh", "solve") and anything
    more result.json should carry about it (`extra`)."""

    def __init__(self, error: str, message: str, extra: dict | None = None):
        super().__init__(message)
        self.error, self.message, self.extra = error, message, dict(extra or {})


def _k(c: float) -> str:
    """Degrees C as a FreeCAD temperature: only K parses ("20 degC" is a syntax error, "20 C" a coulomb; L4)."""
    return f"{float(c) + 273.15} K"


def _vec(v) -> tuple[float, float, float]:
    return (float(v[0]), float(v[1]), float(v[2]))


# --- the part -----------------------------------------------------------------------------------------------------

def _mid_normal(face):
    """The face's outward normal at the middle of its parameter range (orientation-aware, Ledger L2)."""
    u0, u1, v0, v1 = face.ParameterRange
    um, vm = (u0 + u1) / 2, (v0 + v1) / 2
    return face.normalAt(um, vm), face.valueAt(um, vm)


def plain_face(face, Part) -> dict:
    """A face as plain data in mm (fc_pure.face_info turns it into a FaceInfo in metres)."""
    n, p = _mid_normal(face)
    bb = face.BoundBox
    d = {"planar": isinstance(face.Surface, Part.Plane), "box_min": [bb.XMin, bb.YMin, bb.ZMin],
         "box_max": [bb.XMax, bb.YMax, bb.ZMax], "area_mm2": face.Area}
    if d["planar"]:
        d["normal"] = [n.x, n.y, n.z]
    if isinstance(face.Surface, Part.Cylinder):
        s = face.Surface
        c, ax = s.Center, s.Axis
        r = p - c
        r = r - ax * r.dot(ax)
        u0, u1, _, _ = face.ParameterRange
        d.update(cyl_origin=[c.x, c.y, c.z], cyl_axis=[ax.x, ax.y, ax.z], cyl_radius_mm=s.Radius,
                 cyl_inward=n.dot(r) < 0, cyl_span_deg=math.degrees(u1 - u0))
    return d


def face_in_mm(plain: dict, handle: int) -> FaceInfo:
    """The same face as a FaceInfo in mm, for fc_pure.where_words."""
    o, ax = plain.get("cyl_origin"), plain.get("cyl_axis")
    n = plain.get("normal")
    return FaceInfo(handle=handle, planar=plain["planar"], normal=None if n is None else _vec(n),
                    box_min=_vec(plain["box_min"]), box_max=_vec(plain["box_max"]), area=plain["area_mm2"],
                    cyl_origin=None if o is None else _vec(o), cyl_axis=None if ax is None else _vec(ax),
                    cyl_radius=float(plain.get("cyl_radius_mm", 0.0)), cyl_inward=bool(plain.get("cyl_inward")),
                    cyl_span_deg=float(plain.get("cyl_span_deg", 0.0)))


def polyline(edge, step_mm: float) -> list[tuple[float, float, float]]:
    """An edge as points: its two ends when straight, else about every `step_mm`."""
    import Part
    if isinstance(edge.Curve, Part.Line):
        pts = [edge.valueAt(edge.FirstParameter), edge.valueAt(edge.LastParameter)]
    else:
        pts = edge.discretize(Number=max(3, int(math.ceil(edge.Length / max(step_mm, 0.05))) + 1))
    return [(p.x, p.y, p.z) for p in pts]


def concave_edges(shape, solid, step_mm: float) -> list[list[tuple[float, float, float]]]:
    """The sharp inside edges as polylines. Concave iff the point offset along n1 - n2 lies in the solid (Ledger L3:
    never the n1 + n2 offset); a tangent edge (a fillet's seam) is never sharp; a seam with one face is skipped."""
    import Part
    out = []
    for e in shape.Edges:
        faces = shape.ancestorsOfType(e, Part.Face)
        if len(faces) != 2:
            continue
        p = e.valueAt((e.FirstParameter + e.LastParameter) / 2)
        n1, n2 = (f.normalAt(*f.Surface.parameter(p)) for f in faces)
        if n1.dot(n2) > TANGENT_COS:
            continue
        if solid.isInside(p + (n1 - n2) * EPS_MM, 1e-7, True):
            out.append(polyline(e, step_mm))
    return out


def near_faces(xyz, handles: list[int], faces_mm: list[FaceInfo], shape, within: float) -> list[bool]:
    """For each node (rows of xyz, mm): is it within `within` of one of the faces `handles` (1-based). A flat face's
    band is its box grown by `within` (it has no thickness); a round face (part of a cylinder) is measured exactly
    by its axis, radius, span and trimmed boundary; any other curved face by FreeCAD (about 0.2 ms a node), for the
    nodes in its grown box only."""
    import numpy as np
    import Part
    near = np.zeros(len(xyz), dtype=bool)
    for h in handles:
        f = faces_mm[h - 1]
        lo, hi = np.array(f.box_min) - within, np.array(f.box_max) + within
        inside = np.all((xyz >= lo) & (xyz <= hi), axis=1)
        if f.planar:  # an axis-aligned face (pick only gives those): its box has no thickness, so this is its band
            near |= inside
            continue
        face = shape.Faces[h - 1]
        todo = np.nonzero(inside & ~near)[0]
        if isinstance(face.Surface, Part.Cylinder):
            dist, foot = _cylinder_distance(face, xyz[todo])
            close = dist <= within
            # the distance is to the face's whole UV rectangle: exact when the nearest point there is on the face
            # itself. A face trimmed inside its rectangle (an end cut at an angle, a cross-hole) can lack that
            # point: FreeCAD measures those nodes, and the ones whose point is within a hair of the face's
            # boundary (only nodes already within the band of the rectangle)
            on_face = _on_trimmed_face(face, foot[close], float(face.Surface.Radius), hair=max(0.01, within / 100))
            near[todo[close][on_face]] = True
            todo = todo[close][~on_face]
        for i in todo:
            if face.distToShape(Part.Vertex(*[float(c) for c in xyz[i]]))[0] <= within:
                near[i] = True
    return near.tolist()


def _uv_boundary(face, radius: float):
    """The face's boundary in the UV plane, scaled to mm (u * radius, v), as segments [(a, b)] from each edge's curve
    on the face; the seam of a face that goes all the way round is no boundary and is left out. None when the face
    is its whole UV rectangle (every edge a straight piece of the rectangle's sides)."""
    import numpy as np
    u0, u1, v0, v1 = face.ParameterRange
    full = u1 - u0 >= 2 * math.pi - 1e-9
    trimmed = False
    segs = []
    for edge in face.Edges:
        c2d, first, last = face.curveOnSurface(edge)
        straight = type(c2d).__name__ == "Line2d"
        n = 1 if straight else max(8, min(4000, int(math.ceil(edge.Length / 0.2))))
        pts = [c2d.value(first + (last - first) * k / n) for k in range(n + 1)]
        uv = np.array([(p.x, p.y) for p in pts])
        on_side = straight and all(min(abs(x - u0), abs(x - u1)) < 1e-9 or min(abs(y - v0), abs(y - v1)) < 1e-9
                                   for x, y in uv) and (np.allclose(uv[:, 0], uv[0, 0]) or
                                                        np.allclose(uv[:, 1], uv[0, 1]))
        trimmed |= not on_side
        if full and straight and np.allclose(uv[:, 0], uv[0, 0]) and min(abs(uv[0, 0] - u0), abs(uv[0, 0] - u1)) < 1e-9:
            continue  # the seam
        mm = np.column_stack([uv[:, 0] * radius, uv[:, 1]])
        segs.append((mm[:-1], mm[1:]))
    if not trimmed:
        return None
    return np.concatenate([a for a, _ in segs]), np.concatenate([b for _, b in segs])


def _on_trimmed_face(face, foot, radius: float, hair: float):
    """For each (u, v): it lies on the face and more than `hair` mm from its boundary. On the face: an odd number of
    boundary crossings on the way from it towards +v (the seam and the sides along v are never crossed that way, so
    the edges need no order). The UV polylines are fine enough (0.2 mm a step) that `hair` covers their chord
    error; a point within it is left to FreeCAD."""
    import numpy as np
    boundary = _uv_boundary(face, radius)
    if boundary is None or len(foot) == 0:
        return np.ones(len(foot), dtype=bool)
    a, b = boundary
    ax, ay, bx, by = a[:, 0], a[:, 1], b[:, 0], b[:, 1]
    d = b - a
    len2 = np.maximum((d ** 2).sum(axis=1), 1e-30)
    q = np.column_stack([foot[:, 0] * radius, foot[:, 1]])
    out = np.zeros(len(q), dtype=bool)
    for start in range(0, len(q), 2000):  # in chunks: points x segments stays small
        p = q[start:start + 2000]
        px, py = p[:, 0:1], p[:, 1:2]
        straddles = (ax <= px) != (bx <= px)
        y_at = ay + (by - ay) * (px - ax) / np.where(bx == ax, 1.0, bx - ax)
        inside = (np.count_nonzero(straddles & (y_at > py), axis=1) % 2).astype(bool)
        t = np.clip(((px - ax) * d[:, 0] + (py - ay) * d[:, 1]) / len2, 0.0, 1.0)
        gap = np.hypot(px - (ax + t * d[:, 0]), py - (ay + t * d[:, 1])).min(axis=1)
        out[start:start + 2000] = inside & (gap > hair)
    return out


def _cylinder_distance(face, pts):
    """Each point's distance (mm) to the UV rectangle (ParameterRange) of a face lying on a cylinder, exactly, and the
    (u, v) of its nearest point there: for a point at radius rho, `past` beyond the ends along the axis and an
    angle `turn` outside the span (0 within it; the nearest point is then on the nearer side edge),
    sqrt(past^2 + rho^2 + R^2 - 2 rho R cos(turn)). A face trimmed inside its rectangle is never nearer than this."""
    import numpy as np
    s = face.Surface
    c, a, radius = np.array(_vec(s.Center)), np.array(_vec(s.Axis)), float(s.Radius)
    x = (np.array(_vec(s.value(0.0, 0.0))) - c) / radius  # u = 0 and u = 90 degrees: the angle's own frame
    y = (np.array(_vec(s.value(math.pi / 2, 0.0))) - c) / radius
    u0, u1, v0, v1 = face.ParameterRange
    d = pts - c
    t = d @ a
    radial = d - np.outer(t, a)
    rho = np.linalg.norm(radial, axis=1)
    past = np.maximum(0.0, np.maximum(v0 - t, t - v1))  # along the axis, beyond the face's ends
    span = u1 - u0
    angle = np.mod(np.arctan2(radial @ y, radial @ x) - u0, 2 * math.pi)  # from u0, 0 .. 2 pi
    turn = np.zeros(len(pts))
    u = u0 + angle
    if span < 2 * math.pi - 1e-9:  # not all the way round: how far the point's angle is outside the span
        outside = angle > span
        to_end, to_start = angle - span, 2 * math.pi - angle
        turn = np.where(outside, np.minimum(to_end, to_start), 0.0)
        u = np.where(outside, np.where(to_end <= to_start, u0 + span, u0), u)
    foot = np.column_stack([u, np.clip(t, v0, v1)])
    dist = np.sqrt(np.maximum(0.0, past ** 2 + rho ** 2 + radius ** 2 - 2 * rho * radius * np.cos(turn)))
    return dist, foot


def _fused(solids):
    """The solids fused into one (gaps up to fc_pure.TOUCH_MM closed by the fuzzy value), or None when that is not
    one valid solid (bodies touching only along an edge or at a point stay apart)."""
    if len(solids) == 1:
        return solids[0]
    try:
        fused = solids[0].fuse(solids[1:], fc_pure.TOUCH_MM).removeSplitter()
    except Exception:  # noqa: BLE001 - a fuse that fails is bodies that can't be joined
        traceback.print_exc()
        return None
    if len(fused.Solids) != 1 or not fused.isValid():
        return None
    return fused


def one_body(shape, frame: str, body: str | None, job_dir: Path, key: str):
    """The one solid to test and what result.json says about how it was got ({} for a single solid).

    Bodies that all touch or overlap are joined into one ("fused": how many). Otherwise, with `body` "largest", the
    touching group of the largest volume, joined ("body", "bodies_total", and "fused" for a group of several); a
    group that can't be joined leaves the biggest body alone. Else a "bodies" Failure listing each body (box in the
    SolidWorks frame, mm; volume mm³; whether it touches another) - never "couldn't read". The pairwise gaps are
    measured on the study's first run only (fc_pure.body_gaps; `key` names the STEP)."""
    solids = list(shape.Solids)
    if len(solids) == 1:
        return shape, {}
    n = len(solids)

    def measure() -> list[list[float]]:
        gaps = [[0.0] * n for _ in range(n)]
        for i in range(n):
            for j in range(i + 1, n):
                gaps[i][j] = gaps[j][i] = float(solids[i].distToShape(solids[j])[0])
        return gaps

    gaps = fc_pure.body_gaps(job_dir, n, key, measure)
    volumes = [float(s.Volume) for s in solids]
    how, group = fc_pure.pick_bodies(gaps, volumes, body)
    if how != "ask":
        joined = _fused([solids[i] for i in group])
        if joined is not None and how == "all":
            return joined, {"fused": n}
        if joined is not None:
            return joined, {"body": "largest", "bodies_total": n, **({"fused": len(group)} if len(group) > 1 else {})}
    if body == "largest":
        return max(solids, key=lambda s: s.Volume), {"body": "largest", "bodies_total": n}
    info = []
    for i, s in enumerate(solids):
        bb = s.BoundBox
        size = pick.to_sw((bb.XLength, bb.YLength, bb.ZLength), frame)
        info.append({"box_mm": [round(abs(c), 3) for c in size], "volume_mm3": round(volumes[i], 3),
                     "touches": any(gaps[i][j] <= fc_pure.TOUCH_MM for j in range(n) if j != i)})
    info.sort(key=lambda d: d["volume_mm3"], reverse=True)
    raise Failure("bodies", f"The STEP file holds {n} bodies that can't be joined into one.",
                  {"bodies": info, "touching": how == "all"})


# --- the analysis -------------------------------------------------------------------------------------------------

class Builder:
    """The FreeCAD document with the part, the analysis and its objects."""

    def __init__(self, shape, job: fc_pure.JobSpec):
        import FreeCAD
        import ObjectsFem
        self.FreeCAD, self.Fem, self.job = FreeCAD, ObjectsFem, job
        self.doc = FreeCAD.newDocument("job")
        self.part = self.doc.addObject("Part::Feature", "Part")
        self.part.Shape = shape
        self.shape = shape
        self.analysis = ObjectsFem.makeAnalysis(self.doc, "Analysis")
        self.solver = self.add(ObjectsFem.makeSolverCalculiXCcxTools(self.doc, "CalculiX"))

    def add(self, obj):
        self.analysis.addObject(obj)
        return obj

    def refs(self, handles: list[int]) -> list:
        return [(self.part, f"Face{h}") for h in handles]

    def material(self, m: dict) -> None:
        mat = self.add(self.Fem.makeMaterialSolid(self.doc, "Material"))
        d = mat.Material
        d.update({"Name": str(m.get("name") or "material"),  # required (Ledger L4)
                  "YoungsModulus": f"{float(m['e_mpa'])} MPa", "PoissonRatio": str(float(m["nu"])),
                  "Density": f"{float(m['density_kg_m3'])} kg/m^3",
                  "ThermalExpansionCoefficient": f"{float(m['alpha_per_k']) * 1e6} um/m/K",
                  "ThermalConductivity": f"{float(m['k_w_mk'])} W/m/K",
                  "SpecificHeat": f"{float(m['cp_j_kgk'])} J/kg/K",
                  "ThermalExpansionReferenceTemperature": _k(self.job.ref_temp_c)})
        mat.Material = d

    def fixed(self, handles: list[int]) -> None:
        o = self.add(self.Fem.makeConstraintFixed(self.doc, "Fixed"))
        o.References = self.refs(handles)

    def force(self, handles: list[int], newton: float, vec) -> None:
        """A total force along `vec` (part frame). The direction is a line object: setting DirectionVector is
        overwritten on recompute (Ledger L4)."""
        import Part
        V = self.FreeCAD.Vector
        o = self.add(self.Fem.makeConstraintForce(self.doc, "Force"))
        o.References = self.refs(handles)
        o.Force = f"{float(newton)} N"
        line = self.doc.addObject("Part::Feature", "Dir_" + o.Name)
        line.Shape = Part.makeLine(V(0, 0, 0), V(*vec))
        o.Direction = (line, ["Edge1"])
        o.Reversed = False

    def pressure(self, handles: list[int], mpa: float, pull: bool) -> None:
        o = self.add(self.Fem.makeConstraintPressure(self.doc, "Pressure"))
        o.References = self.refs(handles)
        o.Pressure = f"{float(mpa)} MPa"  # positive pushes into the face (Ledger L8)
        o.Reversed = bool(pull)

    def temperature(self, handles: list[int], c: float) -> None:
        o = self.add(self.Fem.makeConstraintTemperature(self.doc, "Temperature"))
        o.References = self.refs(handles)
        o.ConstraintType = "Temperature"
        o.Temperature = _k(c)

    def heat(self, handles: list[int], watts: float, area_mm2: float) -> None:
        """Watts spread evenly over the faces: a distributed flux in W/m² (exact, unlike the lumpy CFLUX; L4)."""
        o = self.add(self.Fem.makeConstraintHeatflux(self.doc, "HeatFlux"))
        o.References = self.refs(handles)
        o.ConstraintType = "Flux"
        o.DistributedHeatFlux = f"{float(watts) / (area_mm2 * 1e-6)} W/m^2"

    def film(self, handles: list[int], h: float, air_c: float) -> None:
        o = self.add(self.Fem.makeConstraintHeatflux(self.doc, "Film"))
        o.References = self.refs(handles)
        o.ConstraintType = "Convection"
        o.FilmCoef = f"{float(h)} W/m^2/K"
        o.AmbientTemp = _k(air_c)

    def initial_temperature(self, c: float) -> None:
        o = self.add(self.Fem.makeConstraintInitialTemperature(self.doc, "InitialTemperature"))
        o.InitialTemperature = _k(c)

    def hold_321(self) -> None:
        """Three corners that stop rigid motion and add no stress (fc_pure.three_two_one, Ledger L4)."""
        verts = [(v.X, v.Y, v.Z) for v in self.shape.Vertexes]
        for n, (i, axes) in enumerate(fc_pure.three_two_one(verts)):
            o = self.add(self.Fem.makeConstraintDisplacement(self.doc, f"Hold{n}"))
            o.References = [(self.part, f"Vertex{i + 1}")]
            for ax, held in zip("xyz", axes):
                if held:
                    setattr(o, ax + "Free", False)
                    setattr(o, ax + "Displacement", "0 mm")

    def gravity(self, frame: str) -> None:
        o = self.add(self.Fem.makeConstraintSelfWeight(self.doc, "Gravity"))
        o.GravityDirection = self.FreeCAD.Vector(*pick.from_sw((0.0, -1.0, 0.0), frame))

    def mesh(self, mesh_mm: float):
        """Netgen in process, second order, at mesh_mm (Ledger L5; Gmsh doesn't run on this install)."""
        try:
            mesh = self.add(self.Fem.makeMeshNetgenLegacy(self.doc, "Mesh"))
            mesh.Shape = self.part
            mesh.Fineness = "UserDefined"
            mesh.MaxSize = float(mesh_mm)
            mesh.SecondOrder = True
            mesh.Optimize = True
            self.doc.recompute()
            fm = mesh.FemMesh
            count = fm.NodeCount
        except Exception as e:  # noqa: BLE001 - any mesher failure is a mesh failure
            traceback.print_exc()
            raise Failure("mesh", f"Netgen failed: {type(e).__name__}: {e}") from None
        if count == 0:
            raise Failure("mesh", "Netgen made no nodes.")
        return fm

    def solve(self, work: Path) -> str:
        """Run CalculiX (Ledger L7): the .frd file's path."""
        from femtools import ccxtools
        self.doc.recompute()
        fea = ccxtools.FemToolsCcx(self.analysis, self.solver)
        fea.update_objects()
        work.mkdir(parents=True, exist_ok=True)  # setup_working_dir does not create it (L7)
        fea.setup_working_dir(str(work))
        msg = fea.check_prerequisites()
        if msg:
            raise Failure("solve", f"The analysis is incomplete: {msg}".strip())
        try:
            fea.write_inp_file()
            fea.setup_ccx()
            rc = fea.ccx_run()
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            raise Failure("solve", f"CalculiX failed: {type(e).__name__}: {e}") from None
        frd = str(fea.inp_file_name)[:-4] + ".frd"
        if rc != 0 or not os.path.isfile(frd):
            raise Failure("solve", f"CalculiX ended with code {rc}" + ("" if os.path.isfile(frd) else ", no results"))
        return frd


# --- results ------------------------------------------------------------------------------------------------------

def von_mises(s):
    import numpy as np
    sxx, syy, szz, sxy, syz, szx = s.T
    return np.sqrt(0.5 * ((sxx - syy) ** 2 + (syy - szz) ** 2 + (szz - sxx) ** 2)
                   + 3 * (sxy ** 2 + syz ** 2 + szx ** 2))


def _set_with(results: list[dict], key: str) -> dict | None:
    found = [r for r in results if r.get(key)]
    return found[-1] if found else None


def _per_node(ids, values: dict, width: int):
    import numpy as np
    zero = (0.0,) * width if width > 1 else 0.0
    return np.array([tuple(values.get(n, zero)) if width > 1 else float(values.get(n, zero)) for n in ids],
                    dtype=float)


def surface_triangles(tets, index, points):
    """The outer triangles: tet corner faces that occur once (Ledger L7), wound to face out of the part
    (fc_pure.outward_tris, from each face's opposite tet corner), so the picture can leave out the back."""
    import numpy as np
    corners = np.array([[index[n] for n in t[:4]] for t in tets])
    faces = np.concatenate([corners[:, [0, 1, 2]], corners[:, [0, 1, 3]], corners[:, [0, 2, 3]],
                            corners[:, [1, 2, 3]]])
    opposite = np.concatenate([corners[:, 3], corners[:, 2], corners[:, 1], corners[:, 0]])
    _, inv, cnt = np.unique(np.sort(faces, axis=1), axis=0, return_inverse=True, return_counts=True)
    once = cnt[inv.ravel()] == 1
    return fc_pure.outward_tris(faces[once].tolist(), opposite[once].tolist(), points.tolist())


def draw(png: Path, title: str, frame: str, tris, panels: list[tuple]) -> None:
    """The picture: one panel per (points, values per node, colour-bar label, note), isometric from the part's
    (+1, +1, +1) side in its up-frame, 1080 px wide. Big type so a phone shows the numbers without zooming; panels
    are laid out by hand to fill the width: stacked (colour bar under each) for a part that looks wider than tall,
    side by side for a tall one, and the height follows the part's shape, so no blank margin."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import PolyCollection
    from matplotlib.ticker import MaxNLocator
    tri_list = [tuple(int(i) for i in t) for t in tris]
    views = [fc_pure.project_tris([tuple(p) for p in points], tri_list, [float(v) for v in values], frame)
             for points, values, _, _ in panels]
    xs = [x for v, _ in views[0] for x, _ in v]
    ys = [y for v, _ in views[0] for _, y in v]
    aspect = max((max(xs) - min(xs)) / max(max(ys) - min(ys), 1e-12), 1e-3)
    n, w = len(panels), PICTURE_PX
    head, text = 100, 280              # px: the title row; a panel's note above and colour bar below it
    stacked = aspect >= 0.8
    if stacked:
        model_w = w - 40
        model_h = min(model_w / aspect, 560)
        h = int(head + n * (model_h + text))
        cell_w, cell_h = w, model_h + text
    else:
        cell_w = w / n
        model_h = min((cell_w - 20) / aspect, 800)
        h = int(head + model_h + text)
        cell_h = model_h + text
    fig = plt.figure(figsize=(w / 100, h / 100), dpi=100)
    fig.text(0.5, 1 - 45 / h, title, ha="center", va="center", fontsize=34)
    for i, (drawn, (_, _, label, note)) in enumerate(zip(views, panels)):
        x0 = 0 if stacked else i * cell_w
        top = h - head - (i * cell_h if stacked else 0)        # px from the bottom of the picture
        bottom = top - cell_h              # px from the bottom of the picture to this panel's bottom edge
        ax = fig.add_axes([(x0 + 10) / w, (bottom + text - 70) / h, (cell_w - 20) / w, model_h / h])
        coll = PolyCollection([v for v, _ in drawn], array=[c for _, c in drawn], cmap="turbo",
                              edgecolors="face", linewidths=0.2)
        ax.add_collection(coll)
        ax.autoscale_view()
        ax.set_aspect("equal")
        ax.axis("off")
        if note:
            fig.text((x0 + cell_w / 2) / w, (top - 25) / h, note, ha="center", va="center", fontsize=28)
        cax = fig.add_axes([(x0 + 90) / w, (bottom + 150) / h, (cell_w - 180) / w, 34 / h])
        bar = fig.colorbar(coll, cax=cax, orientation="horizontal")
        bar.ax.tick_params(labelsize=28)
        bar.ax.xaxis.set_major_locator(MaxNLocator(nbins=3 if not stacked and n > 1 else 5))
        fig.text((x0 + cell_w / 2) / w, (bottom + 40) / h, label, ha="center", va="center", fontsize=28)
    fig.savefig(png, dpi=100)
    plt.close(fig)


def _scaled(xyz, disp, diag: float):
    """The deformed shape, the largest move drawn as 5 % of the part's diagonal; (points, factor)."""
    import numpy as np
    biggest = float(np.linalg.norm(disp, axis=1).max()) if len(disp) else 0.0
    factor = 0.05 * diag / biggest if biggest > 0 else 1.0
    return xyz + disp * factor, factor


# --- the job ------------------------------------------------------------------------------------------------------

def _version() -> str:
    try:
        import FreeCAD
        return ".".join(FreeCAD.Version()[:3])
    except Exception:  # noqa: BLE001
        return "unknown"


def _step_path(job_dir: Path, step: str) -> Path:
    """The STEP in the job folder: a file named elsewhere is copied in first, so his file is never held open."""
    path = Path(step)
    if not path.is_absolute():
        path = job_dir / path
    if path.resolve().parent != job_dir.resolve():
        local = job_dir / ("part" + (path.suffix or ".step"))
        shutil.copyfile(path, local)
        path = local
    return path


def run(job_dir: Path) -> dict:
    import numpy as np
    import Part
    job = fc_pure.read_job(job_dir)
    if job.analysis not in fc_pure.ANALYSES:
        raise ValueError(f"unknown analysis {job.analysis!r}")
    if not job.mesh_only:  # a count leaves the last run's picture for the run that follows it
        fc_pure.clear_old_outputs(job_dir, job)  # nothing of an earlier run passes for this one's
    frame = job.frame

    step = _step_path(job_dir, job.step)
    try:
        shape = Part.read(str(step))
    except Exception as e:  # noqa: BLE001
        raise Failure("step", f"The STEP file couldn't be read: {type(e).__name__}: {e}") from None
    if shape.isNull() or not shape.Solids:
        raise Failure("step", "The STEP file holds no solid.")
    shape, how = one_body(shape, frame, job.body, job_dir, str(step.stat().st_size))
    solid = shape.Solids[0]

    plains = [plain_face(f, Part) for f in shape.Faces]
    faces_m = [fc_pure.face_info(d, i) for i, d in enumerate(plains, start=1)]
    faces_mm = [face_in_mm(d, i) for i, d in enumerate(plains, start=1)]
    bb = shape.BoundBox
    box_mm = ((bb.XMin, bb.YMin, bb.ZMin), (bb.XMax, bb.YMax, bb.ZMax))
    box_m = (tuple(c / 1000 for c in box_mm[0]), tuple(c / 1000 for c in box_mm[1]))
    hole_ds = [h.diameter_mm for h in geometry.holes(faces_m, box_m)]
    mesh_mm = float(job.mesh_mm) if job.mesh_mm else fc_pure.first_mesh_mm(box_mm, hole_ds)
    if job.mesh_only:  # how many nodes this size really gives (converge's count): no analysis, no CalculiX
        fm = Builder(shape, job).mesh(mesh_mm)
        return {"ok": True, "mesh_only": True, "mesh_mm": mesh_mm, "nodes": int(fm.NodeCount), **how}

    lacking: list[tuple[str, pick.NoFace]] = []  # (role, the face word that names no face), asked all at once

    def picked(spec: dict, role: str = "") -> list[int]:
        try:
            return [f.handle for f in pick.pick_faces(faces_m, box_m, spec, frame)]
        except pick.NoFace as e:
            lacking.append((role, e))
            return []
        except CadError as e:
            raise Failure("faces", str(e)) from None

    # every face is looked up here, before any mesh or solve: a word that names none is the question, nothing runs
    supports = [picked(s, "held") for s in job.supports]
    loads = [] if job.analysis == "frequency" else [(ld, picked(ld, "loaded")) for ld in job.loads]
    gap = picked(job.gap_face) if job.gap_face else None
    if lacking:
        words = [e.word for _, e in lacking]
        raise Failure("faces", pick.no_face_text(job.part_name or "part", words, lacking[0][1].have,
                                                 [r for r, _ in lacking if r]))

    def area(handles: list[int]) -> float:
        return sum(shape.Faces[h - 1].Area for h in handles)

    def outward(handles: list[int]):
        """The faces' outward normal (part frame), or None when they have no single one (fc_pure.outward_normal)."""
        return fc_pure.outward_normal([faces_m[h - 1] for h in handles])

    def face_line(role: str, handles: list[int]) -> dict:
        fs = [shape.Faces[h - 1] for h in handles]
        a = sum(f.Area for f in fs)
        c = [sum(f.CenterOfMass[k] * f.Area for f in fs) / a for k in range(3)] if a > 0 else [0.0, 0.0, 0.0]
        return {"role": role, "text": pick.describe([faces_m[h - 1] for h in handles], frame),
                "centre_mm": [round(v, 3) for v in pick.to_sw(tuple(c), frame)], "area_mm2": round(a, 3)}

    face_lines = ([face_line("support", s) for s in supports] + [face_line("load", h) for _, h in loads]
                  + ([face_line("gap", gap)] if gap else []))

    b = Builder(shape, job)
    b.material(job.material)
    for s in supports:
        b.fixed(s)
    heated: set[int] = set()
    for ld, handles in loads:
        direction = str(ld.get("direction") or "into")
        if ld.get("force_n") is not None:
            vec = fc_pure.force_vector(direction, outward(handles), frame)
            if vec is None:
                raise Failure("faces", fc_pure.ASK_ROUND_DIRECTION)
            b.force(handles, float(ld["force_n"]), vec)
        if ld.get("pressure_mpa") is not None:
            pull = fc_pure.pressure_pulls(direction, outward(handles), frame)
            if pull is None:
                raise Failure("faces", fc_pure.ASK_ROUND_DIRECTION)
            b.pressure(handles, float(ld["pressure_mpa"]), pull)
        if ld.get("temp_c") is not None:
            b.temperature(handles, float(ld["temp_c"]))
            heated.update(handles)
        if ld.get("heat_w") is not None:
            b.heat(handles, float(ld["heat_w"]), area(handles))
            heated.update(handles)
    if job.gravity:
        b.gravity(frame)

    held_mech = bool(supports) or job.free_hold
    if job.analysis == "thermomech":
        b.solver.AnalysisType = "thermomech"
        b.solver.ThermoMechSteadyState = True
        b.solver.ThermoMechType = "coupled" if held_mech else "pure heat transfer"
        b.initial_temperature(job.ref_temp_c)
        if job.film:
            cooled = [i for i in range(1, len(shape.Faces) + 1) if i not in heated]
            if cooled:
                b.film(cooled, float(job.film["h_w_m2k"]), float(job.film.get("air_c", job.ref_temp_c)))
    elif job.analysis == "frequency":
        b.solver.AnalysisType = "frequency"
        b.solver.EigenmodesCount = int(job.modes)
        b.solver.EigenmodeLowLimit = 0.0
        b.solver.EigenmodeHighLimit = 1000000.0
    elif job.analysis == "buckling":
        b.solver.AnalysisType = "buckling"
        b.solver.BucklingFactors = 1
        b.solver.BucklingAccuracy = 0.01
    if job.free_hold:
        b.hold_321()

    fm = b.mesh(mesh_mm)
    frd = b.solve(job_dir / fc_pure.SOLVER_DIR)

    from feminout.importCcxFrdResults import read_frd_result
    try:
        m = read_frd_result(frd)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        raise Failure("solve", f"The results couldn't be read: {type(e).__name__}: {e}") from None
    sets = m.get("Results") or []
    tets = list((m.get("Tetra10Elem") or m.get("Tetra4Elem") or {}).values())
    if not sets or not m.get("Nodes") or not tets:
        raise Failure("solve", "CalculiX gave no results.")
    ids = sorted(m["Nodes"])
    index = {n: i for i, n in enumerate(ids)}
    xyz = np.array([tuple(m["Nodes"][n]) for n in ids], dtype=float)
    coords = [tuple(p) for p in xyz.tolist()]
    tris = surface_triangles(tets, index, xyz)
    diag = math.dist(*box_mm)

    concave = concave_edges(shape, solid, mesh_mm / 2)
    support_edges = [polyline(e, mesh_mm / 2) for hs in supports for h in hs for e in shape.Faces[h - 1].Edges]
    load_edges = [polyline(e, mesh_mm / 2) for _, hs in loads for h in hs for e in shape.Faces[h - 1].Edges]
    face_edges = support_edges + load_edges

    def where(i: int) -> str:
        return fc_pure.where_words(coords[i], faces_mm, box_mm, concave, mesh_mm, frame)

    out: dict = {"ok": True, "analysis": job.analysis, "mesh_mm": mesh_mm, "nodes": int(fm.NodeCount),
                 "elements": int(fm.VolumeCount), "wall_mm": round(fc_pure.wall_mm(box_mm, hole_ds), 3),
                 "faces": face_lines, **how}
    panels: list[tuple] = []
    vm = disp = temp = None

    if job.analysis in ("static", "thermomech"):
        s_disp, s_stress, s_temp = _set_with(sets, "disp"), _set_with(sets, "stress"), _set_with(sets, "temp")
        if job.analysis == "thermomech":
            if s_temp is None:
                raise Failure("solve", "CalculiX gave no temperatures.")
            temp = _per_node(ids, s_temp["temp"], 1) - 273.15
            hot = int(np.argmax(temp))
            out.update(max_temp_c=fc_pure.sig(temp[hot]), min_temp_c=fc_pure.sig(temp.min()),
                       temp_where=where(hot))
        mechanical = job.analysis == "static" or held_mech
        if mechanical:
            if s_disp is None or s_stress is None:
                raise Failure("solve", "CalculiX gave no displacements or stresses.")
            disp = _per_node(ids, s_disp["disp"], 3)
            vm = von_mises(_per_node(ids, s_stress["stress"], 6))
            move = np.linalg.norm(disp, axis=1)
            peak, far = int(np.argmax(vm)), int(np.argmax(move))
            edges = concave + face_edges
            zone = fc_pure.zone_max(coords, vm.tolist(), edges, 2 * mesh_mm)
            at = fc_pure.peak_edge(coords[peak], [("support", support_edges), ("load", load_edges),
                                                  ("corner", concave)], mesh_mm)
            basis = "edges"  # what the zone value means; converge settles only runs of the same kind
            if at == "support" and supports:
                basis = "band"
                # a peak at the held face's edge: the answer is the stress a short way in from the hold (a root's
                # bending stress lives there), not the rest of the part; the band is one first-mesh size or one wall
                # thickness (the smaller) from the held face, fixed for the whole study
                band = min(fc_pure.first_mesh_mm(box_mm, hole_ds), fc_pure.wall_mm(box_mm, hole_ds))
                held = near_faces(xyz, [h for hs in supports for h in hs], faces_mm, shape, band)
                zone = fc_pure.band_max(coords, vm.tolist(), held, concave + load_edges, 2 * mesh_mm)
            out.update(max_stress_mpa=fc_pure.sig(vm[peak]), stress_where=where(peak),
                       max_disp_mm=fc_pure.sig(move[far]), disp_where=where(far),
                       peak_near_edge=fc_pure.near_edges(coords[peak], edges, mesh_mm),
                       peak_edge=at, zone_basis=basis,
                       zone_max_stress_mpa=None if zone is None else fc_pure.sig(zone),
                       zone_empty=zone is None,  # no node to measure instead of the peak: said as the reason
                       zone_band_mm=fc_pure.sig(band) if basis == "band" else None)  # said: "5 mm in from"
            if job.analysis == "thermomech":
                g = fc_pure.bbox_growth(coords, disp.tolist())
                out["growth_mm"] = [fc_pure.sig(c) for c in fc_pure.growth_in_sw(g, frame)]
            if gap:
                out["gap_move_mm"] = fc_pure.sig(_gap_move(fm, shape, gap, coords, disp, index, outward(gap),
                                                          held=not job.free_hold))
        if job.probes:
            out["probes"] = _probes(job.probes, frame, xyz, disp, vm, temp)
        if job.analysis == "static":
            points, factor = _scaled(xyz, disp, diag)
            panels = [(xyz, vm, "von Mises stress (MPa)", "Stress"),
                      (points, np.linalg.norm(disp, axis=1), "displacement (mm)",
                       f"Displacement (shape x{factor:.3g})")]
        else:
            panels = [(xyz, temp, "temperature (°C)", "Temperature")]
    else:
        modes = sorted((s for s in sets if s.get("disp")), key=lambda s: s.get("number", 0))
        if job.analysis == "frequency":
            freqs = [float(s["time"]) for s in modes]
            if not freqs:
                raise Failure("solve", "CalculiX gave no natural frequencies.")
            out["frequencies_hz"] = [fc_pure.sig(f) for f in sorted(freqs)]
            first = modes[0]
            note = f"First mode, {freqs[0]:.4g} Hz"
        else:
            shapes = modes[1:] if len(modes) > 1 else modes  # the first set is the static load step (L7)
            factors = [float(s["time"]) for s in shapes]
            if not factors:
                raise Failure("solve", "CalculiX gave no buckling factor.")
            out["buckling_factors"] = [fc_pure.sig(f) for f in factors]
            first = shapes[0]
            note = f"First buckling mode, factor {factors[0]:.4g}"
        disp = _per_node(ids, first["disp"], 3)
        points, factor = _scaled(xyz, disp, diag)
        panels = [(points, np.linalg.norm(disp, axis=1), "relative mode amplitude", f"{note} (shape x{factor:.3g})")]

    out["picture"] = None
    if job.picture:
        title = f"{job.part_name or Path(job.step).stem} - {KIND_WORDS[job.analysis]}"
        try:
            draw(job_dir / job.picture, title, frame, tris, panels)
            out["picture"] = job.picture
        except Exception as e:  # noqa: BLE001 - a picture that fails leaves the numbers standing
            traceback.print_exc()
            out["picture_error"] = f"{type(e).__name__}: {e}"
    return out


def _gap_move(fm, shape, handles: list[int], coords, disp, index, normal, held: bool) -> float:
    """How far the gap's face moves towards the gap (fc_pure.face_move) along its outward normal."""
    nodes: list[int] = []
    for h in handles:
        nodes += [index[n] for n in fm.getNodesByFace(shape.Faces[h - 1]) if n in index]
    if normal is None:
        raise Failure("faces", "The gap's face has no single direction, sir; name a flat face for the gap.")
    return fc_pure.face_move(coords, [tuple(d) for d in disp.tolist()], nodes, normal, held)


def _probes(points, frame: str, xyz, disp, vm, temp) -> list[dict]:
    """The values at the node nearest each probe point (SolidWorks frame, mm; the move also as x, y, z there)."""
    import numpy as np
    out = []
    for p in points:
        q = np.array(pick.from_sw(tuple(float(c) for c in p), frame))
        i = int(np.argmin(np.linalg.norm(xyz - q, axis=1)))
        d = {"at": [float(c) for c in p]}
        if disp is not None:
            d["disp_mm"] = fc_pure.sig(np.linalg.norm(disp[i]))
            d["disp_xyz_mm"] = [fc_pure.sig(c) for c in pick.to_sw(tuple(float(c) for c in disp[i]), frame)]
        if vm is not None:
            d["stress_mpa"] = fc_pure.sig(vm[i])
        if temp is not None:
            d["temp_c"] = fc_pure.sig(temp[i])
        out.append(d)
    return out


def main(job_dir: Path) -> None:
    try:
        result = run(job_dir)
    except Failure as f:
        result = {**f.extra, "ok": False, "error": f.error, "message": f.message}
    except BaseException as e:  # noqa: BLE001 - whatever happened, result.json says it
        traceback.print_exc()
        result = {"ok": False, "error": "internal", "message": f"{type(e).__name__}: {e}"}
    result["schema"] = fc_pure.SCHEMA
    result["freecad_version"] = _version()
    fc_pure.write_result(job_dir, result)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
