"""Runs in the CadQuery venv, never in Jarvis: one part script, measured, exported and drawn.

Usage: python -I script_child.py SCRIPT OUTDIR

Writes OUTDIR/result.json: {"ok": true, "metrics": {...}} or {"ok": false, "error": "..."}, and on success
OUTDIR/part.step, part.stl and (if PyVista can draw it) part.png. The part is the script's `result`; failing that
what it passed to show_object(); failing that the last CadQuery object it made. Adapted from the bench's child.py
and render.py (C:\\Jarvis-CAD\\bench), which built the 30/30 runs. Standard library only at the top:
cadquery, OCP and pyvista are imported inside the functions."""
from __future__ import annotations

import contextlib
import io
import json
import math
import sys
import traceback
from pathlib import Path

SCRIPT_NAME = "part.py"  # the name tracebacks show for the model's script
HELPERS = Path(__file__).resolve().with_name("child_lib")  # jarvis_cad: tested helpers a script may import (hull)
MAX_ERROR_LINES = 25
PICTURE_SIDE = 900


def short_error(exc: BaseException) -> str:
    """The traceback lines that matter to the script's author: its own frames and the exception itself."""
    tb = traceback.extract_tb(exc.__traceback__)
    own = [f for f in tb if f.filename == SCRIPT_NAME]
    lines = ["Traceback (script lines only):"] if own else []
    for f in own:
        lines.append(f'  File "{SCRIPT_NAME}", line {f.lineno}')
        if f.line:
            lines.append(f"    {f.line}")
    if isinstance(exc, SyntaxError):
        lines.append(f"SyntaxError: {exc.msg} (line {exc.lineno})")
        if exc.text:
            lines.append(f"    {exc.text.rstrip()}")
    else:
        lines.append(f"{type(exc).__name__}: {exc}")
    return "\n".join(lines[-MAX_ERROR_LINES:])


def find_part(ns: dict, shown: list):
    import cadquery as cq

    kinds = (cq.Workplane, cq.Shape, cq.Assembly, cq.Sketch)
    if ns.get("result") is not None:
        return ns["result"], "result"
    if shown:
        return shown[-1], "show_object"
    for name, value in reversed(list(ns.items())):
        if isinstance(value, kinds) and not name.startswith("_"):
            return value, name
    raise ValueError("The script made no part: assign the final shape to the variable `result`.")


def to_shape(obj):
    import cadquery as cq

    if isinstance(obj, cq.Assembly):
        return obj.toCompound()
    if isinstance(obj, cq.Shape):
        return obj
    if isinstance(obj, cq.Workplane):
        shapes = [v for v in obj.vals() if isinstance(v, cq.Shape)]
        solids = [s for s in shapes if s.Solids()]
        if not solids:
            if shapes:
                raise ValueError("`result` holds no solid, only 2D sketch objects (wires or faces): "
                                 "extrude, revolve or loft them into a solid.")
            raise ValueError("`result` is an empty Workplane: it holds no shape.")
        return solids[0] if len(solids) == 1 else cq.Compound.makeCompound(solids)
    raise ValueError(f"`result` is a {type(obj).__name__}, not a CadQuery Workplane or Shape.")


def cylinder_info(face):
    """For a cylindrical face: (radius, axis point, axis dir, concave?, angular span in radians)."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepGProp import BRepGProp_Face
    from OCP.BRepTools import BRepTools
    from OCP.gp import gp_Pnt, gp_Vec

    surf = BRepAdaptor_Surface(face.wrapped)
    cyl = surf.Cylinder()
    ax = cyl.Axis()
    loc, d = ax.Location(), ax.Direction()
    umin, umax, vmin, vmax = BRepTools.UVBounds_s(face.wrapped)
    p, n = gp_Pnt(), gp_Vec()
    BRepGProp_Face(face.wrapped).Normal((umin + umax) / 2, (vmin + vmax) / 2, p, n)
    w = (p.X() - loc.X(), p.Y() - loc.Y(), p.Z() - loc.Z())
    dd = (d.X(), d.Y(), d.Z())
    along = sum(a * b for a, b in zip(w, dd))
    radial = tuple(a - along * b for a, b in zip(w, dd))
    concave = sum(a * b for a, b in zip((n.X(), n.Y(), n.Z()), radial)) < 0
    return cyl.Radius(), (loc.X(), loc.Y(), loc.Z()), dd, concave, umax - umin


def find_holes(shape) -> list[dict]:
    """Concave cylinders (holes, bores, slots' round ends, inside fillets), merged per axis and radius. A hole that
    OpenCascade split into two half faces counts once; `angle` is the total span in degrees (a round hole ~360)."""
    groups: dict[tuple, dict] = {}
    for face in shape.Faces():
        if face.geomType() != "CYLINDER":
            continue
        r, loc, d, concave, span = cylinder_info(face)
        if not concave:
            continue
        for c in d:  # canonical axis: a positive first non-zero component
            if abs(c) > 1e-9:
                if c < 0:
                    d = tuple(-x for x in d)
                break
        t = sum(a * b for a, b in zip(loc, d))
        foot = tuple(a - t * b for a, b in zip(loc, d))
        key = (round(r, 2), tuple(round(x, 2) for x in d), tuple(round(x, 1) for x in foot))
        g = groups.setdefault(key, {"d": round(2 * r, 3), "angle": 0.0, "axis": [round(x, 3) for x in d],
                                    "at": [round(x, 2) for x in foot]})
        g["angle"] += math.degrees(span)
    holes = sorted(groups.values(), key=lambda h: (h["d"], h["at"]))
    for h in holes:
        h["angle"] = round(min(h["angle"], 360.0), 1)
    return holes


def measure(shape) -> dict:
    solids = shape.Solids()
    bb = shape.BoundingBox()
    return {
        "solids": len(solids),
        "valid": bool(shape.isValid()),
        "volume": round(sum(abs(s.Volume()) for s in solids), 2),
        "bbox": [round(bb.xlen, 3), round(bb.ylen, 3), round(bb.zlen, 3)],
        "bbox_min": [round(bb.xmin, 3), round(bb.ymin, 3), round(bb.zmin, 3)],
        "faces": len(shape.Faces()),
        "holes": find_holes(shape),
    }


def draw(stl: Path, png: Path, size: int = PICTURE_SIDE) -> None:
    """The part from the isometric view, off screen (the bench's render.py)."""
    import pyvista as pv

    mesh = pv.read(str(stl))
    pl = pv.Plotter(off_screen=True, window_size=(size, size))
    pl.set_background("white")
    pl.add_mesh(mesh, color="#9db4c9", smooth_shading=False, show_edges=False, specular=0.3)
    edges = mesh.extract_feature_edges(feature_angle=35, boundary_edges=True, non_manifold_edges=False,
                                       manifold_edges=False)
    if edges.n_points:
        pl.add_mesh(edges, color="#2b3a4a", line_width=1.5)
    pl.view_isometric()
    pl.reset_camera()
    pl.camera.zoom(0.9)
    pl.show_axes()
    pl.screenshot(str(png))
    pl.close()


def run(script: Path, outdir: Path) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    try:
        import cadquery as cq

        if str(HELPERS) not in sys.path:
            sys.path.insert(0, str(HELPERS))
        src = script.read_text(encoding="utf-8")
        shown: list = []
        ns = {"__name__": "__main__", "show_object": lambda obj, *a, **k: shown.append(obj)}
        with contextlib.redirect_stdout(io.StringIO()):
            exec(compile(src, SCRIPT_NAME, "exec"), ns)
        obj, source = find_part(ns, shown)
        shape = to_shape(obj)
        metrics = measure(shape)
        metrics["part_from"] = source
        cq.exporters.export(shape, str(outdir / "part.step"))
        cq.exporters.export(shape, str(outdir / "part.stl"), tolerance=0.05, angularTolerance=0.2)
    except BaseException as exc:  # the script's own errors, including SystemExit
        return {"ok": False, "error": short_error(exc)}
    try:
        draw(outdir / "part.stl", outdir / "part.png")
    except Exception as exc:  # noqa: BLE001 - a part without a picture is still a part
        metrics["picture_error"] = f"{type(exc).__name__}: {exc}"[:300]
    return {"ok": True, "metrics": metrics}


def main(argv: list[str]) -> int:
    script, outdir = Path(argv[1]), Path(argv[2])
    out = run(script, outdir)
    (outdir / "result.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
