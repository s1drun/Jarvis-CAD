"""cad_script's guard and checks: pure functions, no CadQuery (that lives in the CadQuery venv's child process).

The guard reads a script before it runs. The checks compare what the child measured (jarvis.cad.script_child:
solids, valid, bbox [x, y, z] mm, volume mm3, holes [{"d", "angle", ...}]) with what the model said the part should
be. Adapted from the bench's checker.py (C:\\Jarvis-CAD\\bench), whose defaults passed 30/30."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from itertools import permutations

from jarvis.cad.geometry import CadError
from jarvis.cad.units import present

DEFAULT_TOL = 1.0  # mm on each overall size
REL_TOL = 0.01  # ... or this share of the size, if more: a 3 m boat "about 1.2 m wide" may be 1205 mm (live 2026-12-17)
MAX_TOL = 50.0
HOLE_TOL = 0.3  # mm on a hole's diameter
ROUND_HOLE_DEG = 300.0  # degrees of a concave cylinder that make it a round hole (an inside fillet is ~90)
MAX_SIZE = 5000.0  # mm: nothing printed or modelled here is bigger

# The guard. A script that builds a part needs CadQuery and arithmetic, nothing else: no files, no processes, no
# introspection. This is a guard against mistakes and plain misuse, not a sandbox.
ALLOWED_IMPORTS = {"cadquery", "math", "numpy", "typing", "jarvis_cad"}  # jarvis_cad: the tested hull() helper
REFUSED_NAMES = {"open", "exec", "eval", "compile", "__import__", "getattr", "setattr", "delattr", "globals",
                 "locals", "vars", "input", "breakpoint", "exit", "quit", "memoryview", "__builtins__"}
REFUSED_ATTRIBUTES = {"exporters", "importers", "export", "exportStep", "exportStl", "exportBrep", "importStep",
                      "importBrep", "save", "system", "popen", "remove", "unlink", "rmtree"}


def guard(src: str) -> str | None:
    """Why the script may not run, as one sentence for the model; None when it may."""
    if not isinstance(src, str) or not src.strip():
        return "The script is empty: send the whole script."
    try:
        tree = ast.parse(src, filename="part.py")
    except SyntaxError as e:
        return f"SyntaxError: {e.msg} (line {e.lineno}). Send the whole script again, fixed."
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] not in ALLOWED_IMPORTS:
                    return _refused(f"import {alias.name}", node)
        elif isinstance(node, ast.ImportFrom):
            if node.level or (node.module or "").split(".")[0] not in ALLOWED_IMPORTS:
                return _refused(f"from {node.module or '.'} import", node)
        elif isinstance(node, ast.Name) and node.id in REFUSED_NAMES:
            return _refused(node.id, node)
        elif isinstance(node, ast.Attribute):
            if node.attr in REFUSED_ATTRIBUTES or (node.attr.startswith("__") and node.attr.endswith("__")):
                return _refused(node.attr, node)
    return None


def _refused(what: str, node: ast.AST) -> str:
    return (f"The script uses {what} (line {getattr(node, 'lineno', '?')}), which a part script may not: use only "
            "cadquery and math, and leave exporting to me.")


@dataclass(frozen=True)
class Expect:
    """What the model said the part should be: its overall size in mm (any order; None for a size left open),
    the tolerance on each, and holes as (diameter mm, count)."""
    size: tuple[float | None, float | None, float | None]
    tol: float = DEFAULT_TOL
    holes: tuple[tuple[float, int], ...] = ()


def _mm(value, what: str) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise CadError(f"{what} must be a number of millimetres.") from None
    if not 0 < v <= MAX_SIZE:
        raise CadError(f"{what} must be between 0 and {MAX_SIZE:g} mm.")
    return v


def parse_expect(a: dict) -> Expect:
    """The expectations in cad_script's arguments. CadError with a sentence naming the argument if one is wrong."""
    size = a.get("size_mm")
    if not isinstance(size, (list, tuple)) or len(size) != 3:
        raise CadError("size_mm must be the part's overall size: three numbers in mm, null for one the request "
                       "leaves open.")
    sizes = tuple(None if not present(v) else _mm(v, "Each number in size_mm") for v in size)
    if all(v is None for v in sizes):
        raise CadError("size_mm needs at least one size from the request.")
    tol = DEFAULT_TOL
    if present(a.get("size_tolerance_mm")):
        try:
            tol = float(a["size_tolerance_mm"])
        except (TypeError, ValueError):
            tol = -1.0
        if not 0 < tol <= MAX_TOL:
            raise CadError(f"size_tolerance_mm must be between 0 and {MAX_TOL:g} mm.")
    holes = []
    raw = a.get("holes")
    if present(raw):
        if not isinstance(raw, list):
            raise CadError("holes must be a list of {diameter_mm, count}.")
        for h in raw:
            if not isinstance(h, dict) or not present(h.get("diameter_mm")) or not present(h.get("count")):
                raise CadError("Each of the holes needs diameter_mm and count.")
            d = _mm(h["diameter_mm"], "A hole's diameter_mm")
            try:
                n = int(h["count"])
            except (TypeError, ValueError):
                n = 0
            if not 0 < n <= 500 or n != float(h["count"]):
                raise CadError("A hole's count in holes must be a whole number, at least 1.")
            holes.append((d, n))
    return Expect(size=sizes, tol=tol, holes=tuple(holes))  # type: ignore[arg-type]


def fmt(x: float) -> str:
    """12, 12.5, 12.35: as few decimals as the number needs (at most two)."""
    return f"{x:.2f}".rstrip("0").rstrip(".")


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    reason: str = ""  # one sentence, for the model and to say after "I couldn't finish the part, sir:"


def _size_fits(got: list[float], want: tuple, tol: float) -> tuple[bool, list[float | None]]:
    """Whether some orientation of the measured sizes fits the wanted ones; the wanted ones in the order that fits
    best (to show them beside the measured ones)."""
    best, best_err = list(want), None
    for perm in permutations(want):
        # how far past its tolerance the worst size is: max(tol, REL_TOL of the size) for each
        err = max((abs(g - w) - max(tol, REL_TOL * w) for g, w in zip(got, perm) if w is not None), default=-1.0)
        if best_err is None or err < best_err:
            best, best_err = list(perm), err
    return (best_err is not None and best_err <= 0), best


def check(expect: Expect, m: dict) -> list[Check]:
    """Every check, in order: valid, one solid, size, holes."""
    checks = [Check("valid", bool(m.get("valid")), "The part is not a valid solid (OpenCascade's check failed).")]
    n = int(m.get("solids") or 0)
    checks.append(Check("solids", n == 1, "The script made no solid." if n == 0 else
                        f"The part is {n} separate solids, not one."))
    got = [float(v) for v in m.get("bbox") or (0, 0, 0)]
    ok, want = _size_fits(got, expect.size, expect.tol)
    shown_want = " x ".join("any" if w is None else fmt(w) for w in want)
    checks.append(Check("size", ok, f"The part measured {' x '.join(fmt(g) for g in got)} mm, not {shown_want}."))
    for d, count in expect.holes:
        found = sum(1 for h in m.get("holes") or []
                    if abs(float(h["d"]) - d) <= HOLE_TOL and float(h["angle"]) >= ROUND_HOLE_DEG)
        checks.append(Check("holes", found == count, f"It has {found} round holes of {fmt(d)} mm, not {count}."))
    return checks


def mismatch(checks: list[Check]) -> str | None:
    """The first failed check's sentence, or None when the part passes."""
    return next((c.reason for c in checks if not c.passed), None)


def measured(m: dict) -> str:
    """What the child measured, as lines for the model (sizes along X, Y and Z, the round holes, the volume)."""
    x, y, z = (float(v) for v in m.get("bbox") or (0, 0, 0))
    lines = [f"- overall size X {fmt(x)} x Y {fmt(y)} x Z {fmt(z)} mm",
             f"- {int(m.get('solids') or 0)} solid(s), volume {fmt(float(m.get('volume') or 0))} mm3"]
    by_d: dict[float, int] = {}
    for h in m.get("holes") or []:
        if float(h["angle"]) >= ROUND_HOLE_DEG:
            by_d[float(h["d"])] = by_d.get(float(h["d"]), 0) + 1
    lines.append("- round holes: " + (", ".join(f"{n} x {fmt(d)} mm" for d, n in sorted(by_d.items()))
                                      if by_d else "none"))
    return "\n".join(lines)
