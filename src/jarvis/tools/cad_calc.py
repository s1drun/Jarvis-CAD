"""cad_calc: the planner's numbers (gears, fits, bearings, screws, motors, what prints). Pure Python: it works with
SolidWorks closed. Every answer is JSON for the model, with the printing gaps in it so Jarvis can say them."""

from __future__ import annotations

import json

from jarvis.cad import mech
from jarvis.cad.geometry import CadError
from jarvis.cad.units import present as _present

ACTIONS = ("gear_pair", "gear_train", "fit", "bearing", "screw", "motor", "printable")


def _num(a: dict, key: str, label: str, default=None) -> float | None:
    v = a.get(key)
    if not _present(v):
        return default
    try:
        return float(str(v).replace(",", ".")) if not isinstance(v, bool) else None
    except ValueError:
        raise CadError(f"I couldn't read the {label} as a number, sir.") from None


def _teeth(a: dict, key: str) -> int:
    try:
        v = float(str(a.get(key)).strip())
    except ValueError:
        v = 0.0
    if v != int(v) or not mech.MIN_TEETH <= v <= mech.MAX_TEETH:
        raise CadError(f"A gear needs a whole number of teeth from {mech.MIN_TEETH} to {mech.MAX_TEETH}, sir.")
    return int(v)


def calc(a: dict, s: mech.PrintSettings) -> str:
    action = str(a.get("action") or "").strip().lower()
    module = _num(a, "module", "module", s.module)
    if action == "gear_pair":
        out = mech.gear_pair(_teeth(a, "teeth_a"), _teeth(a, "teeth_b"), module,
                             direction=_num(a, "direction", "direction", 0.0), phase_a=_num(a, "phase_a", "phase", 0.0),
                             s=s)
    elif action == "gear_train":
        ratio = _num(a, "ratio", "ratio")
        if ratio is None:
            raise CadError("What ratio should the gears make, sir?")
        out = mech.gear_train(ratio, module, min_teeth=int(_num(a, "min_teeth", "smallest tooth count", 15)),
                              max_stage_ratio=_num(a, "max_stage_ratio", "largest stage ratio", 5.0), s=s)
    elif action == "fit":
        nominal = _num(a, "nominal", "shaft size")
        out = mech.fit(str(a.get("kind") or ""), nominal if nominal is not None else 0, s)
    elif action == "bearing":
        out = mech.bearing(a.get("name"), s)
    elif action == "screw":
        out = mech.screw(a.get("size") or a.get("name"), s)
    elif action == "motor":
        out = mech.motor(a.get("name"))
    elif action == "printable":
        out = mech.printable(s, module=_num(a, "module", "module"), wall=_num(a, "wall", "wall"),
                             hole=_num(a, "hole", "hole"))
    else:
        raise CadError("I can work out gear pairs, gear trains, fits, bearings, screws, motors and what prints, sir.")
    out = dict(out)
    out["gaps"] = {"moving_mm": s.gap, "backlash_mm": s.backlash, "press_mm": s.press}
    return json.dumps(out, ensure_ascii=False)
