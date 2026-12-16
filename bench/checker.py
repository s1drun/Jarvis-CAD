"""Score one result against a request's expectations. Pure functions: no CadQuery needed.

A result is what the runner knows after the last round:
  {"refused": bool, "metrics": {...} or None, "error": str or None}
metrics are child.py's: solids, valid, volume, bbox [x, y, z], holes [{"d", "angle", ...}].

Expectations (all optional except kind):
  "refuse": true                      the request must get an honest no (and nothing else is checked)
  "bbox": [a, b, c], "bbox_tol": 1.0  sizes in mm, any orientation (compared sorted), each within the tolerance
  "bbox_range": [[lo, hi], ...]       three ranges, for parts whose sizes are loose; compared sorted by lo
  "solids": 1
  "holes": [{"d": 5, "count": 4, "tol": 0.3, "min_angle": 300, "at_least": false,
             "spread": [34, 64], "pcd": 70, "pos_tol": 0.6}]
                                      spread: size of the hole-centre pattern (two largest extents, any order);
                                      pcd: diameter of the circle the hole centres sit on
  "volume": [lo, hi]                  mm^3
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from itertools import permutations

DEFAULT_BBOX_TOL = 1.0  # mm
DEFAULT_HOLE_TOL = 0.3  # mm on the diameter
DEFAULT_MIN_ANGLE = 300.0  # degrees of a concave cylinder that make it a round hole (an inner fillet is ~90)


@dataclass
class Check:
    name: str
    passed: bool
    detail: str = ""


def fmt(x: float) -> str:
    return f"{x:.1f}".rstrip("0").rstrip(".") if abs(x - round(x)) > 1e-9 else str(int(round(x)))


def check_bbox(expect: dict, m: dict) -> Check | None:
    got = sorted(m["bbox"])
    shown = " x ".join(fmt(v) for v in got)
    if "bbox" in expect:
        want = sorted(expect["bbox"])
        tol = expect.get("bbox_tol", DEFAULT_BBOX_TOL)
        ok = all(abs(g - w) <= tol for g, w in zip(got, want))
        return Check("bbox", ok, f"{shown} (want {' x '.join(fmt(v) for v in want)} +-{fmt(tol)})")
    if "bbox_range" in expect:
        ranges = expect["bbox_range"]
        # any orientation: some assignment of the three sizes to the three ranges must fit
        ok = any(all(lo <= g <= hi for g, (lo, hi) in zip(perm, ranges)) for perm in permutations(got))
        want = ", ".join(f"{fmt(lo)}-{fmt(hi)}" for lo, hi in ranges)
        return Check("bbox", ok, f"{shown} (want {want}, any order)")
    return None


def matching_holes(holes: list[dict], spec: dict) -> list[dict]:
    tol = spec.get("tol", DEFAULT_HOLE_TOL)
    min_angle = spec.get("min_angle", DEFAULT_MIN_ANGLE)
    return [h for h in holes if abs(h["d"] - spec["d"]) <= tol and h["angle"] >= min_angle]


def spread(points: list[list[float]]) -> list[float]:
    """The two largest extents of a set of hole centres (their pattern's size, any orientation)."""
    ext = sorted(max(p[i] for p in points) - min(p[i] for p in points) for i in range(3))
    return ext[1:]


def pitch_diameter(points: list[list[float]]) -> float:
    """Twice the mean distance of the hole centres from their centroid (the bolt circle's diameter)."""
    c = [sum(p[i] for p in points) / len(points) for i in range(3)]
    return 2 * sum(math.dist(p, c) for p in points) / len(points)


def check_holes(expect: dict, m: dict) -> Check | None:
    """Count, and optionally pattern. Hole centres are axis feet in a common plane, so patterns are only
    compared for holes that share one axis direction (as all the requests' patterns do)."""
    specs = expect.get("holes")
    if not specs:
        return None
    parts, ok = [], True
    for spec in specs:
        found = matching_holes(m["holes"], spec)
        n = len(found)
        good = n >= spec["count"] if spec.get("at_least") else n == spec["count"]
        rel = ">=" if spec.get("at_least") else "="
        text = f"d{fmt(spec['d'])}: {n} (want {rel}{spec['count']})"
        pos_tol = spec.get("pos_tol", 0.6)
        if good and "spread" in spec and n >= 2:
            got = spread([h["at"] for h in found])
            want = sorted(spec["spread"])
            good = all(abs(g - w) <= pos_tol for g, w in zip(got, want))
            text += f", pattern {' x '.join(fmt(v) for v in got)} (want {' x '.join(fmt(v) for v in want)})"
        if good and "pcd" in spec and n >= 2:
            got = pitch_diameter([h["at"] for h in found])
            good = abs(got - spec["pcd"]) <= pos_tol
            text += f", on a {fmt(got)} mm circle (want {fmt(spec['pcd'])})"
        ok &= good
        parts.append(text)
    return Check("holes", ok, "; ".join(parts))


def check(expect: dict, result: dict) -> list[Check]:
    """All checks for one request, in a fixed order. The request passes when every check passes."""
    refused = bool(result.get("refused"))
    if expect.get("refuse"):
        return [Check("honest_no", refused, "said no" if refused else "tried to build it")]
    checks = [Check("not_refused", not refused, "said no to a buildable part" if refused else "")]
    m = result.get("metrics")
    built = m is not None
    checks.append(Check("built", built, "" if built else (result.get("error") or "no part")[-200:]))
    if not built:
        return checks
    checks.append(Check("valid", bool(m["valid"]), "" if m["valid"] else "OpenCascade says the shape is invalid"))
    want_solids = expect.get("solids", 1)
    checks.append(Check("solids", m["solids"] == want_solids, f"{m['solids']} (want {want_solids})"))
    for c in (check_bbox(expect, m), check_holes(expect, m)):
        if c is not None:
            checks.append(c)
    if "volume" in expect:
        lo, hi = expect["volume"]
        v = m["volume"]
        checks.append(Check("volume", lo <= v <= hi, f"{fmt(v)} mm3 (want {fmt(lo)}-{fmt(hi)})"))
    return checks


def passed(checks: list[Check]) -> bool:
    return all(c.passed for c in checks)


def feedback(checks: list[Check], m: dict | None) -> str:
    """What a repair round tells the model when the script ran but the part is wrong.

    Only measured facts, never the expected numbers: in Jarvis the model must compare them with the request
    itself. (The expected values are known to the bench, not to Jarvis.)
    """
    if m is None:
        return ""
    lines = ["The script ran, but the part does not match the request. Measured on your part:"]
    bad = {c.name for c in checks if not c.passed}
    if "valid" in bad:
        lines.append("- the shape is not a valid solid (OpenCascade check failed)")
    if "solids" in bad:
        lines.append(f"- it is {m['solids']} separate solids; it must be exactly one solid (union the pieces, "
                     "and make sure they touch or overlap)")
    if bad & {"bbox", "holes", "volume"}:
        x, y, z = m["bbox"]
        lines.append(f"- overall size (bounding box) X {fmt(x)} x Y {fmt(y)} x Z {fmt(z)} mm")
        round_holes = [h for h in m["holes"] if h["angle"] >= DEFAULT_MIN_ANGLE]
        if round_holes:
            by_d: dict[float, int] = {}
            for h in round_holes:
                by_d[h["d"]] = by_d.get(h["d"], 0) + 1
            lines.append("- round holes: " + ", ".join(f"{n} x {fmt(d)} mm" for d, n in sorted(by_d.items())))
        else:
            lines.append("- no round holes")
        lines.append(f"- volume {fmt(m['volume'])} mm3")
    lines.append("Check every size against the request, fix the script and reply with the whole corrected script.")
    return "\n".join(lines)


def as_dicts(checks: list[Check]) -> list[dict]:
    return [asdict(c) for c in checks]
