"""cad_script: a whole part from one CadQuery script (local mode's route for new parts).

The model writes one complete script and says what it expects (overall size, holes). The script is read by a
guard, run in the CadQuery venv's own process (jarvis.cad.script_run), measured and checked in code
(jarvis.cad.script_check). A good part is saved as STEP, STL, a picture and the script in its own folder under the
data folder, and opened in SolidWorks when it runs. A bad one comes back as a short reason, the run count and the
error, for the model to repair through the normal tool loop: MAX_SCRIPT_RUNS runs per part, which the brain
enforces (it counts the failed runs of the turn and passes the count in).

The prompt material (rules, cheat sheet, common errors, worked examples) is the bench's (C:\\Jarvis-CAD
bench/prompt.py, 30/30 with Qwen4-35B-A3B and thinking on), shaped as the tool's description."""

from __future__ import annotations

import ast
import json
import logging
import os
import re
import shutil
import uuid
from collections.abc import Callable
from pathlib import Path

from jarvis.cad.geometry import CadError
from jarvis.cad.project import clean_name
from jarvis.cad.script_check import Expect, check, fmt, guard, measured, mismatch, parse_expect
from jarvis.cad.script_run import DEFAULT_TIMEOUT_S, run_script
from jarvis.tools.outcome import Changed

log = logging.getLogger(__name__)

NAME = "cad_script"
MAX_SCRIPT_RUNS = 4  # the first run and 3 repair rounds, as in the bench
FOLDER_NAME = "cad_parts"  # under the data folder
CADQUERY_MISSING = "I can't run CadQuery scripts on this PC."
NOT_SET_UP = "CadQuery scripts aren't set up, sir."
# A run that made one valid solid but missed a size or a hole: the closest such attempt is kept (never opened in
# SolidWorks) in "<name> - not accepted", and the brain says where when the part can't be finished.
NOT_ACCEPTED = " - not accepted"
PREVIOUS = " - previous"  # an updated part's version before
CLOSEST_KEPT = "The closest attempt so far is kept in "
_SCORE_FILE = "closest.json"
# What Cad._show_step says; the model is then told to say the same (live 2026-12-17: with SolidWorks not running it
# still said the part was "open to view").
OPENED_IN_SW = " I opened it in SolidWorks."
AWAY_QUEUED = " It's in the files; I'll open it in SolidWorks when you're back at the PC."
STILL_OPENING = " I asked SolidWorks to open it; it hasn't finished (a dialog may be waiting there)."
SAY_OPEN = " Tell the user in a sentence what you built and its size, and that it is open in SolidWorks."
SAY_OPENING = (" Tell the user in a sentence what you built and its size, and that it is saved as files and "
               "SolidWorks is still opening it.")
SAY_FILES = (" Tell the user in a sentence what you built and its size, and that it is saved as files only: it is NOT "
             "open in SolidWorks.")
# A hull is said by Jarvis from its call, in words made here: the model's own description drifted from what was built
# (live 2026-12-17: "parallel over the aft fifth" for parallel_to=0.8). The model adds at most a remark.
SPOKEN_HEAD = "Jarvis says this to the user itself: "
SAY_REMARK = ("Your answer: at most one short sentence on which reading of the drawing you used, or nothing; don't "
              "describe the part again.")
_EXC = re.compile(r"^([A-Za-z_][\w.]*(?:Error|Exception|NotDone|Failure|Warning|Exit))\b", re.M)

RULES = """Rules for the script:
- ONE complete Python script using only cadquery (import cadquery as cq), math and jarvis_cad. No files, no \
exporting, no show_object, no input(), no printing.
- Boats and hulls: always use hull() from jarvis_cad, never a loft or shell of your own (they fail on hulls).
- The finished part goes in the variable result, and it must be ONE solid.
- Use the exact sizes from the request, in millimetres. Overall sizes mean outside sizes. Z is up.
- size_mm: the overall outside size the request gives (any order), null for one it leaves open; size_tolerance_mm \
only for loose sizes ("about 90 mm"). holes: only the round holes the request asks for.
- If it fails or the part is wrong you get the error or the measured sizes: fix the script and call again with the \
whole corrected script.
- CANNOT: a mechanism with moving parts, a multi-part assembly or machine (an engine, a bicycle), or a free-form \
sculpted or organic shape (faces, figures, animals) is not built with this tool: say plainly you can't make that \
reliably, and offer a simpler single part."""

CHEAT_SHEET = """CadQuery cheat sheet (import cadquery as cq; sizes in mm; Z is up)
- cq.Workplane("XY" | "XZ" | "YZ"); .workplane(offset=h) moves the workplane along its normal
- Solids: .box(x, y, z, centered=(True, True, False)), .cylinder(height, radius), .sphere(r)
- 2D then solid: .rect(w, h), .circle(r), .polygon(n_sides, circumscribed_diameter), .slot2D(length, width), \
.polyline([(x, y), ...]).close(), .moveTo(x, y).lineTo(x, y).threePointArc((x, y), (x, y)).close(), \
.spline([(x, y), ...], includeCurrent=True); then .extrude(d) (both=True for symmetric), \
.revolve(360, axisStart, axisEnd), .loft(), .sweep(path). Two nested closed shapes on one workplane extrude to a \
part with a hole: .circle(10).circle(4).extrude(5)
- Positions: .center(x, y) shifts the origin; .pushPoints([(x, y), ...]); .rarray(xs, ys, nx, ny); \
.polarArray(radius, start_angle, angle, count); .rect(w, h, forConstruction=True).vertices()
- Holes: .hole(d) through all, .hole(d, depth), .cboreHole(d, cbore_d, cbore_depth), .cskHole(d, csk_d, 82), \
.cutThruAll(), .cutBlind(-depth)
- Selectors: .faces(">Z") top, "<Z" bottom, ">X", "<Y" ...; .edges("|Z") vertical edges, .edges(">Z") top edges. \
.faces(">Z").workplane() puts a workplane on the top face, its origin at the projected global origin; \
.workplane(centerOption="CenterOfBoundBox") centres it on the face instead
- Finishing: .fillet(r), .chamfer(d), .faces(">Z").shell(-t) (hollow, removes the top face)
- Booleans: a.union(b), a.cut(b), a.intersect(b); move with .translate((x, y, z)), .rotate((0,0,0), (0,0,1), deg)
- Helix: cq.Wire.makeHelix(pitch, height, radius); sweep a circle along it with isFrenet=True
- Hulls: from jarvis_cad import hull; hull(length, beam, depth, bow="pointed"|"round", stern="transom"|"pointed", \
rocker=0 (mm the keel rises toward the bow, half that at a transom), rocker_bow=None, rocker_stern=None (each end \
on its own: rocker_stern=0 for a bottom rising only toward the bow; rocker_bow up to 0.85 of the depth), widest_at=0.45 (where the beam is widest; \
0 = widening all the way to a full-width transom), parallel_to=None (straight \
parallel sides: the full beam from the transom to that share of the length, then the taper to the bow; instead of \
widest_at), bilge=2.5 (2 round bottom, \
up to 6 flatter with a harder bilge), chine=None or 0.1-0.8 (a hard chine line along each side at that share of \
the height; with deadrise, where the V meets the side), deadrise=None or degrees 0-35 (a V bottom rising from a \
keel line on the centre), strakes=None or (count per side 1-4, start): lifting strakes under a V bottom from start \
to the transom, wall=None (solid) or mm (hollow), deck=None (open if hollow) or "closed", cockpit=None or (start, \
end, width, depth): an opening in the flat deck from start to end, width \
a share of the beam, depth in mm; seats=0 or a number (thwarts, open hulls) or [(x, width, thickness)], \
seat_height=None) -> a Workplane with one solid: x from 0 at the stern to length at the bow, y across centred, z up \
from 0 at the keel to depth at the gunwale (its box is exactly length x beam x depth). In a drawing of a hull's \
bottom, a line down the centre is the keel of a V bottom (deadrise, about 12-20); lines parallel to it are lifting \
strakes (strakes); a line along the side is a chine. Every hull() fraction (widest_at, parallel_to, strakes' \
start, cockpit's start and end) is a share of the length measured from the stern (the square end, x = 0), never \
from the bow: strakes=(1, 0.6) is one strake each side from 0.6 of the length (from the stern) back to the transom. \
Sizes: a model boat with no size given is 500 mm long, the beam and depth from the drawing's proportions."""

ERROR_FIXES = """Common errors and their fixes
- "BRep_API: command not done" or StdFail_NotDone on fillet/chamfer: the radius is too large for an edge, or the \
selector picked the wrong edges. Use a smaller radius, select fewer edges, fillet before cutting holes.
- "If multiple objects selected, they all must be planar faces": the selector picked several faces before \
.workplane(); use one face, e.g. .faces(">Z"), or start a new cq.Workplane.
- "No pending wires present" / "Cannot find a solid on the stack": extrude/revolve/loft need a closed 2D shape \
drawn just before them, and hole/fillet need a solid before them.
- 2 or more solids: the pieces do not touch. Make them overlap, then .union() them.
- Loft or sweep fails: every profile must be a closed wire; loft profiles go on parallel workplanes in order.
- Holes in the wrong place: after .faces(">Z").workplane() the origin is the projected global origin, not the \
face's centre (use centerOption="CenterOfBoundBox"); points are in the workplane's own x/y."""

EXAMPLES = (
    ("A flange: 80 mm across, 10 mm thick, a 25 mm centre hole and six 6 mm bolt holes on a 60 mm circle.",
     'result = (cq.Workplane("XY").circle(40).extrude(10)\n'
     '          .faces(">Z").workplane().hole(25)\n'
     '          .faces(">Z").workplane().polarArray(30, 0, 360, 6).hole(6))  # radius 30 = 60 mm circle'),
    ("A base plate 120 x 70 x 6 mm, corners rounded 8 mm, four 6 mm counterbored holes (11 mm, 3 mm deep) 10 mm "
     "in from each side.",
     'result = (cq.Workplane("XY").box(120, 70, 6).edges("|Z").fillet(8)  # round corners first\n'
     '          .faces(">Z").workplane().rect(100, 50, forConstruction=True).vertices().cboreHole(6, 11, 3))'),
    ("A corner bracket: two 4 mm legs at 90 degrees, 50 and 35 mm long outside, 30 mm wide, a 5 mm hole in the "
     "middle of each leg.",
     '# centered=False: every corner at a known place, the corner of the L at the origin\n'
     'floor = cq.Workplane("XY").box(50, 30, 4, centered=(False, False, False))\n'
     'wall = cq.Workplane("XY").box(4, 30, 35, centered=(False, False, False))\n'
     'bracket = floor.union(wall)  # the legs overlap at the corner: one solid\n'
     'hole_floor = cq.Workplane("XY").center(27, 15).circle(2.5).extrude(4)\n'
     'hole_wall = cq.Workplane("YZ").center(15, 19.5).circle(2.5).extrude(4)\n'
     'result = bracket.cut(hole_floor).cut(hole_wall)'),
    ("A round lamp shade: 2 mm wall, 100 mm across at the bottom, 50 mm at the top, 80 mm tall, open at both ends.",
     '# a closed profile on XZ (x = radius, z = height), revolved about Z (the workplane\'s local Y)\n'
     'result = (cq.Workplane("XZ").polyline([(48, 0), (50, 0), (25, 80), (23, 80)]).close()\n'
     '          .revolve(360, (0, 0, 0), (0, 1, 0)))'),
    ("A storage tray 150 x 100 x 30 mm, open at the top, 2 mm walls, outside vertical edges rounded 5 mm.",
     'result = (cq.Workplane("XY").box(150, 100, 30, centered=(True, True, False))\n'
     '          .edges("|Z").fillet(5).faces(">Z").shell(-2))  # remove the top face, 2 mm walls inwards'),
    ("A dinghy 2.4 m long, 1.1 m wide, 40 cm deep, pointed bow, transom, some rocker, hollow, 6 mm walls, one seat.",
     'from jarvis_cad import hull\n'
     'result = hull(2400, 1100, 400, bow="pointed", stern="transom", rocker=60, wall=6, seats=1)'),
    ("A model race boat 500 mm long, 160 mm wide, 60 mm deep: pointed bow, widening all the way to a wide flat "
     "transom, a closed flat deck with a long narrow cockpit a little aft of the middle, the bottom rising only "
     "toward the bow, a hard chine along each side.",
     'from jarvis_cad import hull\n'
     '# cockpit from 25 % to 60 % of the length from the stern, 30 % of the beam wide, 25 mm deep\n'
     'result = hull(500, 160, 60, bow="pointed", stern="transom", widest_at=0, rocker_bow=25, rocker_stern=0,\n'
     '              bilge=3.5, chine=0.4, deck="closed", cockpit=(0.25, 0.6, 0.3, 25))'),
    ("A transition: a 40 x 40 mm square at the bottom becoming a 30 mm circle 50 mm higher, solid.",
     'result = cq.Workplane("XY").rect(40, 40).workplane(offset=50).circle(15).loft(combine=True)'),
)


def _description() -> str:
    parts = ["Make a new part as one CadQuery script: it runs, is measured and checked, is saved as STEP and STL "
             "in Jarvis's CAD parts folder, and opens in SolidWorks if it is running. Use it for every new part; "
             "cad_build is for changing the part open in SolidWorks. Think the part through first: every size and "
             "position from the request.", RULES, CHEAT_SHEET, ERROR_FIXES,
             "Worked examples (each script starts with import cadquery as cq):"]
    for i, (req, code) in enumerate(EXAMPLES, 1):
        parts.append(f"{i}. {req}\n{code}")
    return "\n\n".join(parts)


DESCRIPTION = _description()

TOOL = {
    "name": NAME,
    "description": DESCRIPTION,
    "input_schema": {
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "The part's name, a few words, e.g. 'Wall hook'."},
            "script": {"type": "string", "description": "The whole CadQuery script; the part in result."},
            "size_mm": {"type": "array", "items": {"type": ["number", "null"]},
                        "description": "The overall size from the request: three numbers in mm, any order; null "
                                       "for a size the request leaves open."},
            "size_tolerance_mm": {"type": ["number", "null"],
                                  "description": "How far each size may be off; null for the default (1 mm, or 1 % of the size "
                                                 "if more)."},
            "holes": {"type": ["array", "null"], "items": {"type": "object"},
                      "description": "The round holes asked for: [{diameter_mm, count}], or null."},
        },
        "required": ["name", "script", "size_mm"],
        "additionalProperties": False,
    },
}


def _miss(expect: Expect, m: dict, checks) -> float:
    """How far a part that ran is from what was asked: the worst size's share off (best orientation), plus 1 for
    a hole count that is wrong. Smaller is closer."""
    from itertools import permutations
    got = [float(v) for v in m.get("bbox") or (0, 0, 0)]
    worst = min(max((abs(g - w) / w for g, w in zip(got, perm) if w is not None), default=0.0)
                for perm in permutations(expect.size))
    return worst + (1.0 if any(c.name == "holes" and not c.passed for c in checks) else 0.0)


def _exception_name(error: str) -> str | None:
    """The exception type on the error text's last line that names one ('NameError', 'StdFail_NotDone')."""
    names = _EXC.findall(error or "")
    return names[-1].rsplit(".", 1)[-1] if names else None


_HULL_DEFAULTS = dict(bow="pointed", stern="transom", rocker=0.0, bilge=2.5, wall=None, seats=0, deck=None,
                      cockpit=None, widest_at=None, rocker_bow=None, rocker_stern=None, chine=None, deadrise=None,
                      strakes=None, parallel_to=None)


def _value(node):
    """A literal or simple arithmetic in a script (numbers, strings, tuples, None, + - * /), else ValueError."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.Tuple, ast.List)):
        return tuple(_value(e) for e in node.elts)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _value(node.operand)
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
        a, b = _value(node.left), _value(node.right)
        if isinstance(node.op, ast.Add):
            return a + b
        if isinstance(node.op, ast.Sub):
            return a - b
        return a * b if isinstance(node.op, ast.Mult) else a / b
    raise ValueError("not a literal")


def _pct(v: float) -> str:
    return f"{round(float(v) * 100)} %"


def _mm(v: float) -> str:
    return fmt(round(float(v), 1))


def _hull_args(src: str) -> dict | None:
    """The arguments of a script's hull() call (the last call wins), defaults filled in; None when there is none or
    its arguments aren't plain values."""
    try:
        tree = ast.parse(src or "")
    except SyntaxError:
        return None
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and
             (getattr(n.func, "id", None) == "hull" or getattr(n.func, "attr", None) == "hull")]
    if not calls:
        return None
    call = calls[-1]
    try:
        pos = [_value(a) for a in call.args]
        kw = {k.arg: _value(k.value) for k in call.keywords if k.arg}
    except (ValueError, TypeError, ZeroDivisionError):
        return None
    a = dict(_HULL_DEFAULTS)
    a.update(dict(zip(("length", "beam", "depth"), pos)))
    a.update(kw)
    try:
        a["length"], a["beam"], a["depth"] = float(a["length"]), float(a["beam"]), float(a["depth"])
    except (KeyError, TypeError, ValueError):
        return None
    return a


def _rockers(a: dict) -> tuple[float, float]:
    r_bow = float(a["rocker"] if a["rocker_bow"] is None else a["rocker_bow"])
    r_stern = (r_bow * (0.5 if a["stern"] == "transom" else 1.0)) if a["rocker_stern"] is None \
        else float(a["rocker_stern"])
    return r_bow, r_stern


_COUNT = {1: "one", 2: "two", 3: "three", 4: "four"}


def hull_spoken(src: str, bbox, shown: str) -> str:
    """What Jarvis says of a hull it built: the measured size and the hull() call's features in a sentence, and
    where the part is. "" when the script has no readable hull() call."""
    a = _hull_args(src)
    if a is None:
        return ""
    pc = lambda v: f"{round(float(v) * 100)} percent"
    mm = lambda v: say_mm(float(v))
    parts = [" by ".join(mm(v) for v in bbox) + " millimetres" if bbox else
             f"{mm(a['length'])} by {mm(a['beam'])} by {mm(a['depth'])} millimetres"]
    parts.append(f"{a['bow'] if a['bow'] in ('pointed', 'round') else 'pointed'} bow")
    if a["parallel_to"] is not None:
        parts.append(f"full-width square transom, sides parallel over the back {pc(a['parallel_to'])}")
    else:
        w = 0.45 if a["widest_at"] is None else float(a["widest_at"])
        if a["stern"] == "pointed":
            parts.append(f"pointed stern, widest at {pc(w)} of the length from the stern")
        elif w <= 0.005:
            parts.append("widening all the way to a full-width square transom")
        else:
            parts.append(f"square transom {pc(1 - 0.22 * min(w / 0.45, 1))} of the beam wide, widest at {pc(w)} of "
                         "the length from the stern")
    bottom = "V bottom with a keel line" if a["deadrise"] else "rounded bottom"
    if a["chine"] is not None:
        bottom += " and a hard chine"
    parts.append(bottom)
    if a["strakes"]:
        n, start = int(a["strakes"][0]), a["strakes"][1]
        parts.append(f"{_COUNT.get(n, n)} strake{'s' if n != 1 else ''} each side along the back {pc(start)}")
    r_bow, r_stern = _rockers(a)
    if r_bow and r_stern:
        parts.append(f"the bottom rising {mm(r_bow)} millimetres toward the bow and {mm(r_stern)} toward the stern")
    elif r_bow or r_stern:
        parts.append(f"the bottom rising {mm(r_bow or r_stern)} millimetres toward the {'bow' if r_bow else 'stern'}")
    else:
        parts.append("straight keel")
    deck = a["deck"] == "closed" or (a["wall"] is None and a["cockpit"])
    if a["cockpit"]:
        x0, x1 = a["cockpit"][0], a["cockpit"][1]
        parts.append(f"{'closed deck with a' if deck else 'a'} cockpit from {round(float(x0) * 100)} to "
                     f"{pc(x1)} of the length from the stern")
    elif deck:
        parts.append("closed deck")
    parts.append(f"hollow with {mm(a['wall'])} millimetre walls" if a["wall"] else "solid")
    where = {OPENED_IN_SW: "It's open in SolidWorks.", STILL_OPENING: "SolidWorks is still opening it.",
             AWAY_QUEUED: AWAY_QUEUED.strip()}.get(
        shown, "It's in the files, not open in SolidWorks.")
    return "Done, sir: " + ", ".join(parts) + ". " + where


def hull_summary(src: str) -> str:
    """What a script's hull() call makes, in words from its arguments (the last call wins); "" when the script has
    none or its arguments aren't plain values."""
    a = _hull_args(src)
    if a is None:
        return ""
    length, beam, depth = a["length"], a["beam"], a["depth"]
    parts = [f"a boat hull {_mm(length)} long, {_mm(beam)} wide and {_mm(depth)} deep"]
    bow = a["bow"] if a["bow"] in ("pointed", "round") else "pointed"
    if a["parallel_to"] is not None:
        parts.append(f"full beam from the transom to {_pct(a['parallel_to'])} of the length, then tapering to a "
                     f"{bow} bow; the transom is the full beam wide")
    else:
        w = 0.45 if a["widest_at"] is None else float(a["widest_at"])
        parts.append(f"widest at {_pct(w)} of the length from the stern, tapering to a {bow} bow")
        if a["stern"] == "pointed":
            parts.append("a pointed stern")
        else:
            share = 1 - 0.22 * min(w / 0.45, 1)
            parts.append("the transom is the full beam wide" if share > 0.995 else
                         f"the transom is {_pct(share)} of the beam wide")
    parts.append(f"a V bottom ({fmt(float(a['deadrise']))} degrees) with a keel line" if a["deadrise"]
                 else "a rounded bottom")
    r_bow, r_stern = _rockers(a)
    if r_bow or r_stern:
        aft = f"{_mm(r_stern)} mm toward the stern" if r_stern else "stays flat aft"
        parts.append(f"the bottom rises {_mm(r_bow)} mm toward the bow and {aft}")
    else:
        parts.append("a straight keel")
    if a["chine"] is not None:
        parts.append("a hard chine along each side " + ("where the V meets the side" if a["deadrise"] else
                                                        f"at {_pct(a['chine'])} of the height"))
    if a["strakes"]:
        n, start = a["strakes"]
        parts.append(f"{int(n)} lifting strake{'s' if int(n) != 1 else ''} each side from {_pct(start)} of the "
                     "length back to the transom")
    if a["deck"] == "closed" or (a["wall"] is None and a["cockpit"]):
        parts.append("a closed flat deck")
    if a["cockpit"]:
        x0, x1, wf, cd = a["cockpit"]
        parts.append(f"a cockpit opening from {_pct(x0)} to {_pct(x1)} of the length, {_pct(wf)} of the beam wide, "
                     f"{_mm(cd)} mm deep")
    parts.append(f"hollow, {_mm(a['wall'])} mm walls" if a["wall"] else "solid")
    if a["wall"] and a["deck"] != "closed" and a["seats"]:
        n = a["seats"] if isinstance(a["seats"], int) else len(a["seats"])
        parts.append(f"{n} seat{'s' if n != 1 else ''}")
    return "; ".join(parts)


def say_mm(v: float) -> str:
    """A measured size as said: whole millimetres from 20 mm up, else to a tenth."""
    return fmt(round(v)) if v >= 20 else fmt(round(v, 1))


def _a(word: str) -> str:
    return f"an {word}" if word[:1].lower() in "aeiou" else f"a {word}"


class CadScript:
    """cad_script over a runner (jarvis.cad.script_run.run_script; a fake in tests). `folder` gives the parts
    folder (the data folder's cad_parts); `show(step_path)` opens a finished part in SolidWorks and says how that
    went, as a sentence starting with a space."""

    def __init__(self, folder: Callable[[], Path], python: Path, runner: Callable = run_script,
                 show: Callable[[Path], str] | None = None, timeout: float = DEFAULT_TIMEOUT_S,
                 realpath: Callable[[str], str] = os.path.realpath) -> None:
        self._folder, self.python, self._runner = folder, Path(python), runner
        self.show = show
        # saves parts open in SolidWorks first, given the new part's name (set by Cad)
        self.before_keep: Callable[[str], str] | None = None
        # The folder of the open Jarvis project's CAD project, or None for no project (set by Cad); and who is told
        # of each part kept in it (stem, its STEP), so the CAD project records it.
        self.project_root: Callable[[], Path | None] | None = None
        self.on_kept: Callable[[str, Path], None] | None = None
        # Whether a part name is already a record in the open CAD project (set by Cad): a new script part then
        # takes the next free name, like a taken folder name does.
        self.name_taken: Callable[[str], bool] | None = None
        self.timeout = timeout
        self._realpath = realpath

    def run(self, a: dict, failed_before: int = 0, last_part: str | None = None) -> str:
        """A Changed with what was built, or the reason it wasn't, for the model to repair. `last_part`: the folder
        of the part built last in this conversation; the same name again is an update of it (see _keep)."""
        a = a if isinstance(a, dict) else {}
        run_no = max(0, int(failed_before)) + 1
        try:
            name = clean_name(a.get("name") or "Part")
        except CadError:
            name = "Part"
        try:
            expect = parse_expect(a)
        except CadError as e:
            return self._failed(str(e), "", run_no)
        src = a.get("script")
        problem = guard(src if isinstance(src, str) else "")
        if problem is not None:
            return self._failed(problem, "", run_no)
        root = self._root()
        work = root / f".work-{uuid.uuid4().hex[:12]}"
        try:
            res = self._runner(src, work, python=self.python, timeout=self.timeout)
            if res.get("setup"):
                return f"{CADQUERY_MISSING} {res.get('error', '')} Tell the user; don't try again.".strip()
            if not res.get("ok"):
                error = str(res.get("error") or "")
                exc = _exception_name(error)
                first = error.strip().splitlines()[0] if error.strip() else "The script failed."
                reason = f"The script stopped with {_a(exc)}." if exc and not first.startswith("The script") \
                    else first.rstrip(".") + "."
                return self._failed(reason, "The error:\n" + error, run_no)
            m = res.get("metrics") or {}
            checks = check(expect, m)
            reason = mismatch(checks)
            if reason is not None:
                kept = None
                if int(m.get("solids") or 0) == 1 and m.get("valid"):
                    kept = self._keep_closest(name, work, root, _miss(expect, m, checks))
                return self._failed(reason, "Measured on your part:\n" + measured(m) + "\nCheck every size against "
                                    "the request (and size_mm and holes too).", run_no, kept)
            shutil.rmtree(root / f"{name}{NOT_ACCEPTED}", ignore_errors=True)  # a good part: the near miss is gone
            return self._keep(name, work, root, m, last_part, src)
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _root(self) -> Path:
        """Where parts are saved: the open project's CAD folder, else the shared parts folder (also when asking
        for the project's folder fails)."""
        if self.project_root is not None:
            try:
                folder = self.project_root()
                if folder is not None:
                    return Path(folder)
            except Exception:  # noqa: BLE001 - never a lost part: the shared folder takes it
                log.exception("cad_script: the project's CAD folder isn't available; using the parts folder")
        return self._folder()

    def _failed(self, reason: str, details: str, run_no: int, kept: Path | None = None) -> str:
        said = f"{reason} Run {run_no} of {MAX_SCRIPT_RUNS}."
        if run_no >= MAX_SCRIPT_RUNS:
            said += (" That was the last run: stop now and tell the user plainly that the part couldn't be made, "
                     "and why.")
        else:
            said += " Fix the script and call cad_script again with the whole corrected script."
        if kept is not None:
            said += f" {CLOSEST_KEPT}{kept}."
        return f"{said}\n{details}".rstrip()

    def _keep_closest(self, name: str, work: Path, root: Path, miss: float) -> Path | None:
        """Keep this near miss in "<name> - not accepted" if it is closer than the one kept there (its files
        replace the old ones); the folder's real path, or None when nothing is kept."""
        folder = root / f"{name}{NOT_ACCEPTED}"
        stem = folder.name
        try:
            old = json.loads((folder / _SCORE_FILE).read_text(encoding="utf-8"))["miss"]
        except (OSError, ValueError, KeyError, TypeError):
            old = None
        if old is None or miss < old:
            folder.mkdir(parents=True, exist_ok=True)  # its files are replaced, never the folder (Windows may
            for ext in ("step", "stl", "png", "py"):    # still be deleting a removed folder when it is made again)
                target = folder / f"{stem}.{ext}"
                target.unlink(missing_ok=True)
                src = work / f"part.{ext}"
                if src.exists():
                    shutil.move(str(src), str(target))
            (folder / _SCORE_FILE).write_text(json.dumps({"miss": miss}), encoding="utf-8")
        if not (folder / f"{stem}.step").exists():
            return None
        return Path(os.path.dirname(self._realpath(str(folder / f"{stem}.step"))))

    def _keep(self, name: str, work: Path, root: Path, m: dict, last_part: str | None = None,
              src: str = "") -> Changed:
        previous = None
        update = bool(last_part and (name == last_part or re.fullmatch(re.escape(name) + r" \(\d+\)", last_part))
                      and (root / last_part).is_dir())
        if update:
            folder, stem = root / last_part, last_part
        else:
            folder, stem, n = root / name, name, 1
            taken = self.name_taken if root != self._folder() and self.name_taken is not None else (lambda _: False)
            while folder.exists() or taken(stem):  # never overwrite: a new name instead
                n += 1
                stem = f"{name} ({n})"
                folder = root / stem
        saved_first = self.before_keep(stem) if self.before_keep is not None else ""  # before any folder moves
        if update:
            # An update of the part built last in this conversation: it keeps its folder and name, and the
            # version before goes to "<name> - previous" (replacing an older one there), so nothing is lost.
            previous = root / f"{stem}{PREVIOUS}"
            if previous.exists():
                old = root / f".old-{uuid.uuid4().hex[:12]}"
                previous.rename(old)
                shutil.rmtree(old, ignore_errors=True)
            folder.rename(previous)
        folder.mkdir(parents=True)
        for ext in ("step", "stl", "png", "py"):
            made = work / f"part.{ext}"
            if made.exists():
                shutil.move(str(made), str(folder / f"{stem}.{ext}"))
        step = folder / f"{stem}.step"
        if self.on_kept is not None and root != self._folder():  # kept in a project's folder: its record gets it
            try:
                self.on_kept(stem, step)
            except Exception:  # noqa: BLE001 - the part is saved either way
                log.exception("cad_script: could not record %s in the CAD project", stem)
        where = os.path.dirname(self._realpath(str(step)))  # the Store-Python redirect: the path others see
        size = " x ".join(fmt(float(v)) for v in m.get("bbox") or ())
        holes: dict[float, int] = {}
        for h in m.get("holes") or []:
            if float(h["angle"]) >= 300:
                holes[float(h["d"])] = holes.get(float(h["d"]), 0) + 1
        hole_text = "".join(f", {k} round hole{'s' if k != 1 else ''} of {fmt(d)} mm" for d, k in sorted(holes.items()))
        said = f"Built {stem}: {size} mm, one solid{hole_text}. Saved as STEP and STL in {where}."
        if m.get("bbox"):  # the measured size, as it is to be said (the model's own numbers can drift: live 2026-12-17)
            said += f" Say the size as: {' by '.join(say_mm(float(v)) for v in m['bbox'])} millimetres."
        summary = hull_summary(src)
        if summary:
            said += f" What was built (describe the part only from this): {summary}."
        if previous is not None:
            said += f" It replaces the version before, which is kept as {previous.name}."
        shown = self.show(step) if self.show is not None else ""
        said += shown + saved_first
        png = folder / f"{stem}.png"
        if png.exists():
            said += f" Its picture: {os.path.join(where, png.name)}."
        spoken = hull_spoken(src, m.get("bbox"), shown) if summary else ""
        if spoken:
            said += f"\n{SPOKEN_HEAD}{spoken}\n{SAY_REMARK}"
        else:
            said += (SAY_OPEN if shown == OPENED_IN_SW else SAY_OPENING if shown == STILL_OPENING else SAY_FILES)
        said += " Don't read out the folder."
        return Changed(said)
