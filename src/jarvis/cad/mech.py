"""Mechanism numbers for 3D-printed parts: printing gaps, standard bought parts (bearings, screws, motors) and gear
maths. Pure Python, millimetres, no SolidWorks: the planner (cad_calc) and the part builders take every size that must
fit from here, so Jarvis never guesses one.

The table values are common FDM practice (0.4 mm nozzle, PLA/PETG); they are starting points to tune for a printer,
which is why the gaps live in config.toml (cad_print_gap_mm, cad_press_fit_mm, cad_gear_backlash_mm)."""

from __future__ import annotations

import itertools
import math
import re
from dataclasses import dataclass

from jarvis.cad.geometry import CadError

PRESSURE_ANGLE_DEG = 20.0
MIN_TEETH, MAX_TEETH = 8, 200
UNDERCUT_TEETH = 17  # below this a 20 degree gear without profile shift is undercut (weaker roots)


@dataclass(frozen=True)
class PrintSettings:
    gap: float = 0.3  # added to a moving fit's hole RADIUS (mm)
    backlash: float = 0.3  # total gear backlash along the pitch circle; each gear's teeth are thinned by half
    press: float = 0.1  # added to a press-fit hole's DIAMETER (printed holes come out small)
    nozzle: float = 0.4
    module: float = 1.5  # the default gear module

    @classmethod
    def from_config(cls, config) -> "PrintSettings":
        return cls(gap=config.cad_print_gap_mm, backlash=config.cad_gear_backlash_mm, press=config.cad_press_fit_mm,
                   nozzle=config.cad_nozzle_mm, module=config.cad_default_module)

    @property
    def smallest_module(self) -> float:
        return round(2.5 * self.nozzle, 3)  # a tooth tip narrower than ~2 nozzle widths doesn't print

    @property
    def thinnest_wall(self) -> float:
        return round(2 * self.nozzle, 3)


# Bearings: bore, outside, width (mm).
BEARINGS: dict[str, tuple[float, float, float]] = {
    "623": (3, 10, 4), "625": (5, 16, 5), "688": (8, 16, 5), "608": (8, 22, 7), "6000": (10, 26, 8),
    "6001": (12, 28, 8),
}

# Metric screws: clearance hole, self-tapping hole into plastic, nut across flats, nut thickness, heat-set insert
# hole diameter and depth, socket head diameter and height (mm).
SCREWS: dict[str, tuple[float, ...]] = {
    "M2.5": (2.9, 2.2, 5.0, 2.0, 3.6, 4.5, 4.5, 2.5),
    "M3": (3.4, 2.7, 5.5, 2.4, 4.0, 5.7, 5.5, 3.0),
    "M4": (4.5, 3.6, 7.0, 3.2, 5.6, 8.1, 7.0, 4.0),
    "M5": (5.5, 4.5, 8.0, 4.0, 6.4, 9.5, 8.5, 5.0),
}

# Motors, as their stand-ins are built: the shaft axis is the motor's Y axis, the mounting face at Y = 0, the body
# below it (negative Y) and the shaft above it. Positions are [x, z] from the shaft; the 28BYJ-48's body centre is
# 8 mm from its shaft (towards -x) and its ears cross the body centre.
MOTORS: dict[str, dict] = {
    # box bodies: [x, z, length below the face]
    "N20": {"body": "box", "body_mm": [12, 10, 24], "shaft_mm": 3, "shaft_flat_mm": 2.5, "shaft_length_mm": 10,
            "shaft_offset_mm": 0, "holes": {"size": "M1.6", "hole_mm": 1.6, "positions_mm": [[-4.5, 0], [4.5, 0]]}},
    "28BYJ-48": {"body": "round", "body_mm": [28, 19], "shaft_mm": 5, "shaft_flat_mm": 3.0, "shaft_flats": 2,
                 "shaft_length_mm": 10, "shaft_offset_mm": 8, "ears_mm": [7, 42, 1],
                 "holes": {"size": "M4", "hole_mm": 4.2, "positions_mm": [[-8, -17.5], [-8, 17.5]]}},
    "NEMA 17": {"body": "box", "body_mm": [42.3, 42.3, 40], "boss_mm": [22, 2], "shaft_mm": 5, "shaft_flat_mm": 4.5,
                "shaft_length_mm": 24, "shaft_offset_mm": 0,
                "holes": {"size": "M3", "hole_mm": 3.4,
                          "positions_mm": [[-15.5, -15.5], [15.5, -15.5], [15.5, 15.5], [-15.5, 15.5]]}},
}

FITS = ("press", "sliding", "loose")


def _key(text) -> str:
    """'NEMA-17 motor' -> 'nema17': for forgiving name matching."""
    t = re.sub(r"\b(?:bearing|motor|stepper|screw|bolt)s?\b", "", str(text or "").lower())
    return re.sub(r"[\s\-_]", "", t)


def _find(table: dict, name, what: str):
    k = _key(name)
    for real in table:
        if _key(real) == k:
            return real
    raise CadError(f"I don't know the {what} {name or 'without a name'}, sir; I know {', '.join(table)}.")


def _r(v: float) -> float:
    return round(v + 0.0, 3)


def fit(kind: str, nominal: float, s: PrintSettings) -> dict:
    """The printed hole for a shaft of `nominal` mm. press: + press on the diameter; sliding: + gap on the diameter
    (half the moving gap each side); loose: + gap on the radius."""
    k = str(kind or "").strip().lower()
    if k not in FITS:
        raise CadError("A fit is press, sliding or loose, sir.")
    if not isinstance(nominal, (int, float)) or isinstance(nominal, bool) or nominal <= 0:
        raise CadError("The fit needs the shaft's size in millimetres, sir.")
    extra = {"press": s.press, "sliding": s.gap, "loose": 2 * s.gap}[k]
    return {"fit": k, "shaft_mm": _r(nominal), "hole_mm": _r(nominal + extra), "added_mm": _r(extra)}


def bearing(name, s: PrintSettings) -> dict:
    real = _find(BEARINGS, name, "bearing")
    bore, outside, width = BEARINGS[real]
    return {"name": real, "bore_mm": bore, "outside_mm": outside, "width_mm": width,
            "seat_mm": _r(outside + s.press), "shaft_mm": bore,
            "note": "The seat is a press fit for the outer ring; the shaft is the bearing's bore."}


def screw(size, s: PrintSettings) -> dict:
    real = _find(SCREWS, size, "screw size")
    clear, tap, nut, nut_t, ins_d, ins_depth, head, head_h = SCREWS[real]
    return {"size": real, "clearance_mm": clear, "self_tap_mm": tap,
            "nut_pocket_across_flats_mm": _r(nut + s.gap), "nut_pocket_depth_mm": _r(nut_t + s.gap),
            "insert_hole_mm": ins_d, "insert_depth_mm": ins_depth,
            "head_counterbore_mm": _r(head + 2 * s.gap), "head_depth_mm": _r(head_h + s.gap)}


def motor(name) -> dict:
    real = _find(MOTORS, name, "motor")
    return {"name": real, **MOTORS[real]}


# --- gears -----------------------------------------------------------------------------------------------------


def _check_module(module: float, s: PrintSettings) -> float:
    if isinstance(module, bool) or not isinstance(module, (int, float)) or module <= 0:
        raise CadError("The gear module needs to be a number of millimetres, sir.")
    if module < s.smallest_module - 1e-9:
        raise CadError(f"A module of {module:g} won't print with a {s.nozzle:g} mm nozzle, sir; the smallest is "
                       f"{s.smallest_module:.1f}.")
    return float(module)


def _check_teeth(z) -> int:
    if isinstance(z, bool) or not isinstance(z, (int, float)) or int(z) != z or not MIN_TEETH <= z <= MAX_TEETH:
        raise CadError(f"A gear needs a whole number of teeth from {MIN_TEETH} to {MAX_TEETH}, sir.")
    return int(z)


def gear(teeth: int, module: float) -> dict:
    """Standard 20 degree spur gear sizes (mm): pitch d = m z, outside d = m (z + 2), root d = m (z - 2.5)."""
    z = _check_teeth(teeth)
    m = float(module)
    pitch = m * z
    return {"teeth": z, "module": m, "pitch_mm": _r(pitch), "outside_mm": _r(m * (z + 2)),
            "root_mm": _r(m * (z - 2.5)), "base_mm": round(pitch * math.cos(math.radians(PRESSURE_ANGLE_DEG)), 4)}


def _wrap(v: float, p: float) -> float:
    """v reduced to (-p/2, p/2]."""
    r = math.fmod(v, p)
    if r > p / 2:
        r -= p
    elif r <= -p / 2:
        r += p
    return r


def gear_pair(teeth_a: int, teeth_b: int, module: float, direction: float = 0.0, phase_a: float = 0.0,
              s: PrintSettings = PrintSettings()) -> dict:
    """Two meshing gears. `direction`: the angle (degrees, the sketch's shape sense) from a's centre to b's;
    `phase_a`: the angle a tooth of a is centred on. Returns the centre distance (exact: m (za + zb) / 2) and the
    angle to centre a tooth of b on (`phase_b_deg`) so a tooth of a sits in a gap of b."""
    m = _check_module(module, s)
    za, zb = _check_teeth(teeth_a), _check_teeth(teeth_b)
    a, b = gear(za, m), gear(zb, m)
    alpha = math.radians(PRESSURE_ANGLE_DEG)
    centre = m * (za + zb) / 2
    ra1, ra2 = a["outside_mm"] / 2, b["outside_mm"] / 2
    rb1, rb2 = a["base_mm"] / 2, b["base_mm"] / 2
    contact = (math.sqrt(ra1 ** 2 - rb1 ** 2) + math.sqrt(ra2 ** 2 - rb2 ** 2) - centre * math.sin(alpha)) \
        / (math.pi * m * math.cos(alpha))
    pa, pb = 360.0 / za, 360.0 / zb
    delta = _wrap(float(direction) - float(phase_a), pa)
    phase_b = round(math.fmod(direction + 180 + pb / 2 + delta * za / zb, pb) % pb, 4)
    if abs(phase_b - pb) < 1e-6:
        phase_b = 0.0
    warnings = []
    for z in (za, zb):
        if z < UNDERCUT_TEETH:
            warnings.append(f"{z} teeth is below {UNDERCUT_TEETH}: the tooth roots are undercut and weaker.")
    if contact < 1.2:
        warnings.append(f"The contact ratio is only {contact:.2f}; it may run rough.")
    return {"teeth": [za, zb], "module": m, "ratio": round(zb / za, 4), "centre_distance_mm": _r(centre),
            "contact_ratio": round(contact, 4), "phase_b_deg": phase_b, "a": a, "b": b, "warnings": warnings}


def gear_train(ratio: float, module: float, min_teeth: int = 15, max_stage_ratio: float = 5.0,
               s: PrintSettings = PrintSettings()) -> dict:
    """Stages (driver, driven) whose ratios multiply to `ratio` (a reduction > 1): the fewest stages with each at
    most max_stage_ratio; drivers from min_teeth to min_teeth + 10, driven up to MAX_TEETH; the smallest error,
    then the fewest teeth."""
    m = _check_module(module, s)
    if isinstance(ratio, bool) or not isinstance(ratio, (int, float)) or not 1 < ratio <= 1000:
        raise CadError("The ratio has to be more than 1 (a slow-down) and at most 1000, sir.")
    min_teeth = _check_teeth(min_teeth)
    n = 1
    while ratio ** (1 / n) > max_stage_ratio + 1e-9:
        n += 1
    options = []
    for driver in range(min_teeth, min_teeth + 11):
        for driven in range(driver + 1, min(MAX_TEETH, int(driver * max_stage_ratio)) + 1):
            options.append((driven / driver, driver, driven))
    target_stage = ratio ** (1 / n)
    near = sorted(options, key=lambda o: abs(math.log(o[0] / target_stage)))[:60]  # keep the search small
    best = None
    for combo in itertools.combinations_with_replacement(near, n):
        total = math.prod(o[0] for o in combo)
        err = abs(total - ratio) / ratio
        teeth = sum(o[1] + o[2] for o in combo)
        key = (round(err, 9), teeth)
        if best is None or key < best[0]:
            best = (key, combo, total)
    _, combo, total = best
    stages = sorted([(o[1], o[2]) for o in combo], key=lambda st: (st[1] / st[0], st))
    return {"stages": stages, "ratio": round(total, 4), "error_pct": round(abs(total - ratio) / ratio * 100, 3),
            "module": m, "centre_distances_mm": [_r(m * (a + b) / 2) for a, b in stages]}


def printable(s: PrintSettings, module: float | None = None, wall: float | None = None,
              hole: float | None = None) -> dict:
    """Whether a module, a wall or a hole prints with the nozzle, and the smallest that does."""
    smallest = {"module": s.smallest_module, "wall_mm": s.thinnest_wall}
    if module is not None and module < s.smallest_module - 1e-9:
        return {"ok": False, "smallest": smallest, "reason": f"A module of {module:g} is below the smallest that "
                                                             f"prints with a {s.nozzle:g} mm nozzle, {s.smallest_module:.1f}."}
    if wall is not None and wall < s.thinnest_wall - 1e-9:
        return {"ok": False, "smallest": smallest, "reason": f"A {wall:g} mm wall is thinner than two nozzle widths, "
                                                             f"{s.thinnest_wall:g} mm."}
    if hole is not None and hole < 2 * s.nozzle - 1e-9:
        return {"ok": False, "smallest": smallest, "reason": f"A {hole:g} mm hole closes up when printed; drill it "
                                                             f"or make it at least {2 * s.nozzle:g} mm."}
    return {"ok": True, "smallest": smallest, "reason": "It prints."}
