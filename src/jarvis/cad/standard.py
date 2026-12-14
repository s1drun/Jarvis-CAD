"""Stand-ins for bought parts (bearings, motors): cad_build step lists that build a simple body with the real outside
sizes, shaft and mounting holes, so the assembly's clash check sees them. Never exported for printing.

Built like every turning part: about the part's own Y axis through the origin. A bearing sits on Y = 0 and rises
by its width; a motor's mounting face is Y = 0, its body below, its shaft above."""

from __future__ import annotations

from jarvis.cad.mech import PrintSettings, bearing, motor


def bearing_steps(name, s: PrintSettings) -> tuple[str, list[dict]]:
    """(part name, steps): a plain ring, bore x outside x width."""
    b = bearing(name, s)
    part = f"{b['name']} bearing"
    return part, [
        {"action": "new_part", "name": part},
        {"action": "sketch", "plane": "top", "shapes": [
            {"type": "circle", "diameter": b["outside_mm"], "center": [0, 0]},
            {"type": "circle", "diameter": b["bore_mm"], "center": [0, 0]}]},
        {"action": "extrude", "depth": b["width_mm"]},
    ]


def motor_steps(name) -> tuple[str, list[dict]]:
    """(part name, steps): the body below the mounting face, its mounting holes, a boss if it has one, the shaft."""
    mo = motor(name)
    part = f"{mo['name']} motor"
    off = -float(mo["shaft_offset_mm"])  # the body centre, from the shaft
    steps: list[dict] = [{"action": "new_part", "name": part}]
    if mo["body"] == "box":
        w, d, length = mo["body_mm"]
        steps += [{"action": "sketch_rectangle", "plane": "top", "width": w, "height": d, "x": off, "y": 0},
                  {"action": "extrude", "depth": length, "reverse": True}]
    else:
        dia, length = mo["body_mm"]
        steps += [{"action": "sketch_circle", "plane": "top", "diameter": dia, "x": off, "y": 0},
                  {"action": "extrude", "depth": length, "reverse": True}]
    if "ears_mm" in mo:
        ew, el, et = mo["ears_mm"]
        steps += [{"action": "sketch_rectangle", "plane": "top", "width": ew, "height": el, "x": off, "y": 0},
                  {"action": "extrude", "depth": et, "reverse": True}]
    holes = mo["holes"]
    steps.append({"action": "hole", "plane": "top face", "diameter": holes["hole_mm"],
                  "positions": holes["positions_mm"], "through": True})
    if "boss_mm" in mo:
        bd, bh = mo["boss_mm"]
        steps += [{"action": "sketch_circle", "plane": "top", "diameter": bd}, {"action": "extrude", "depth": bh}]
    steps += [{"action": "sketch", "plane": "top", "shapes": [
                  {"type": "d_hole", "diameter": mo["shaft_mm"], "flat": mo["shaft_flat_mm"],
                   "flats": mo.get("shaft_flats", 1), "center": [0, 0]}]},
              {"action": "extrude", "depth": mo["shaft_length_mm"]}]
    return part, steps
