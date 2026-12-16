"""The prompts the bench sends. Three styles:

full   cheat sheet, worked examples, error fixes and the honest-no rule (what Jarvis would send);
yuvit  the exact system prompt yuvit-batra/qwen2.5-coder-7b-cadquery was trained with (its model card);
cadcoder  CAD-Coder's own instruction from its inference example (think in <think>, code in \\boxed{});
bare   no system prompt, just the request (CAD-Coder's model card's quick start).

The worked examples are different parts from the test requests, and each one runs (tests/test_prompt.py).
"""
from __future__ import annotations

EXAMPLES: list[tuple[str, str]] = [
    ("A flange: 80 mm across, 10 mm thick, a 25 mm centre hole and six 6 mm bolt holes on a 60 mm circle.",
     '''import cadquery as cq

result = (
    cq.Workplane("XY").circle(40).extrude(10)
    .faces(">Z").workplane().hole(25)
    .faces(">Z").workplane().polarArray(30, 0, 360, 6).hole(6)  # radius 30 = 60 mm circle
)'''),
    ("A base plate 120 x 70 x 6 mm with rounded corners (8 mm radius) and four 6 mm counterbored holes "
     "(11 mm across, 3 mm deep) 10 mm in from each side.",
     '''import cadquery as cq

result = (
    cq.Workplane("XY").box(120, 70, 6)
    .edges("|Z").fillet(8)                      # round the 4 vertical corners first
    .faces(">Z").workplane()
    .rect(100, 50, forConstruction=True)        # hole centres: 10 mm in from each side
    .vertices().cboreHole(6, 11, 3)
)'''),
    ("A corner bracket: two 4 mm thick legs at 90 degrees, 50 mm and 35 mm long on the outside, 30 mm wide, "
     "a 5 mm hole in the middle of each leg.",
     '''import cadquery as cq

# lay out with centered=False so every corner is at a known place: the corner of the L is at the origin
floor = cq.Workplane("XY").box(50, 30, 4, centered=(False, False, False))
wall = cq.Workplane("XY").box(4, 30, 35, centered=(False, False, False))
bracket = floor.union(wall)                     # the legs overlap at the corner, so they fuse into one solid
# holes: a hole cuts straight through the solid along the workplane's normal
hole_floor = cq.Workplane("XY").center(27, 15).circle(2.5).extrude(4)
hole_wall = cq.Workplane("YZ").center(15, 19.5).circle(2.5).extrude(4)
result = bracket.cut(hole_floor).cut(hole_wall)'''),
    ("A round lamp shade: 2 mm wall, 100 mm across at the bottom, 50 mm at the top, 80 mm tall, open at both ends.",
     '''import cadquery as cq

# a closed 2D profile on the XZ plane (x = radius, z = height), revolved about the Z axis
profile = (
    cq.Workplane("XZ")
    .polyline([(48, 0), (50, 0), (25, 80), (23, 80)]).close()
)
result = profile.revolve(360, (0, 0, 0), (0, 1, 0))  # revolve axis is given in the workplane's local coordinates'''),
    ("A storage tray 150 x 100 x 30 mm, open at the top, 2 mm walls, with the outside vertical edges rounded 5 mm.",
     '''import cadquery as cq

result = (
    cq.Workplane("XY").box(150, 100, 30, centered=(True, True, False))
    .edges("|Z").fillet(5)
    .faces(">Z").shell(-2)                      # remove the top face, keep 2 mm walls inwards
)'''),
    ("A transition piece: a 40 x 40 mm square at the bottom becoming a 30 mm circle 50 mm higher, solid.",
     '''import cadquery as cq

result = (
    cq.Workplane("XY").rect(40, 40)
    .workplane(offset=50).circle(15)
    .loft(combine=True)
)'''),
]

CHEAT_SHEET = '''CadQuery cheat sheet (import cadquery as cq; all sizes in mm; Z is up)
- cq.Workplane("XY" | "XZ" | "YZ"); .workplane(offset=h) moves the workplane along its normal
- Solids: .box(x, y, z, centered=(True, True, False)), .cylinder(height, radius), .sphere(r)
- 2D then solid: .rect(w, h), .circle(r), .polygon(n_sides, circumscribed_diameter), .slot2D(length, width),
  .polyline([(x, y), ...]).close(), .moveTo(x, y).lineTo(x, y).threePointArc((x, y), (x, y)).close(),
  .spline([(x, y), ...], includeCurrent=True)
  then .extrude(d) (both=True for symmetric), .revolve(360, axisStart, axisEnd), .loft(), .sweep(path)
  Two nested closed shapes on one workplane extrude to a part with a hole: .circle(10).circle(4).extrude(5)
- Positions: .center(x, y) shifts the origin; .pushPoints([(x, y), ...]); .rarray(xs, ys, nx, ny);
  .polarArray(radius, start_angle, angle, count); .rect(w, h, forConstruction=True).vertices()
- Holes: .hole(d) through all, .hole(d, depth), .cboreHole(d, cbore_d, cbore_depth), .cskHole(d, csk_d, 82),
  .cutThruAll(), .cutBlind(-depth)
- Selectors: .faces(">Z") top, "<Z" bottom, ">X", "<Y" ...; .edges("|Z") vertical edges, .edges(">Z") top edges
  .faces(">Z").workplane() puts a workplane on the top face, its origin at the projected global origin;
  .workplane(centerOption="CenterOfBoundBox") centres it on the face instead
- Finishing: .fillet(r), .chamfer(d), .faces(">Z").shell(-t) (hollow, removes the top face)
- Booleans: a.union(b), a.cut(b), a.intersect(b); move with .translate((x, y, z)), .rotate((0,0,0), (0,0,1), deg)
- Helix: cq.Wire.makeHelix(pitch, height, radius); sweep a circle along it with isFrenet=True
'''

ERROR_FIXES = '''Common errors and their fixes
- "BRep_API: command not done" or StdFail_NotDone on fillet/chamfer: the radius is too large for an edge, or
  the selector picked the wrong edges. Use a smaller radius, select fewer edges, fillet before cutting holes.
- "If multiple objects selected, they all must be planar faces": the selector picked several faces before
  .workplane(); use one face, e.g. .faces(">Z"), or start a new cq.Workplane.
- "No pending wires present" / "Cannot find a solid on the stack": extrude/revolve/loft need a closed 2D shape
  drawn just before them, and hole/fillet need a solid before them.
- The part comes out as 2 or more solids: the pieces do not touch. Make them overlap, then .union() them.
- Loft or sweep fails: every profile must be a closed wire; loft profiles go on parallel workplanes in order.
- Holes in the wrong place: after .faces(">Z").workplane() the origin is the projected global origin, not the
  face's centre (use centerOption="CenterOfBoundBox"); points are in the workplane's own x/y.
- NameError: name 'cq' is not defined: start with import cadquery as cq.
'''

RULES = '''Rules
- Write ONE complete Python script that uses only cadquery (import cadquery as cq) and math.
- Put the finished part in a variable named result. It must be ONE solid.
- Use the exact sizes from the request, in millimetres. Overall sizes mean outside sizes.
- No file export, no show_object, no input(), no printing needed.
- Think briefly, then reply with exactly one ```python code block holding the whole script.
- If the request is a mechanism with moving parts, a multi-part assembly, or a free-form sculpted or organic
  shape (faces, figures, animals), do not write code: reply with one line that starts with CANNOT: and says
  why, and which simpler single part you could make instead.
'''

YUVIT_SYSTEM = ("You are a CAD design assistant. Given a description of a mechanical part, respond with a complete "
                "CadQuery (Python) script that builds it. Use millimeters. The script must import cadquery as cq and "
                "assign the final single-solid model to a variable named `result`. Respond with only the code.")

# CAD-Coder's own prompt, copied from its inference example (https://github.com/gudo7208/CAD-Coder,
# inference.py), so the model sees what it was trained on. Its script names the part r, not result.
CADCODER_TEMPLATE = "Please create a CadQuery Python code to generate a model based on the following description. The reasoning process MUST BE enclosed within <think> </think> tags. The final CadQuery code MUST BE put in \\boxed{```python\ncode\n```} with ONLY the executable code inside the box, nothing else.The final model is represented by r.\n\nIn the <think> section, simulate the thought process of an engineer converting text descriptions into a CAD model. Follow these steps:\n\n1. **Description Analysis**:\n   - Break down the description into different parts or components\n   - Identify key parameters for each part (coordinate systems, Euler angles, translation vectors)\n   - Understand the spatial relationships and assembly sequence between parts\n\n2. **Coordinate System Planning**:\n   - Determine the coordinate systems used for each part\n   - Parse how Euler angle rotations and translation vectors are applied\n   - Ensure understanding of local-to-global coordinate system transformations\n\n3. **Sketch Construction Strategy**:\n   - Analyze how to create each 2D sketch (loops, lines, points)\n   - Determine scaling factors for each sketch\n   - Plan how to transform sketches into 3D space\n\n4. **Extrusion Operation Planning**:\n   - Identify extrusion parameters for each part (direction, distance)\n   - Understand how to add extrusions to existing solids (new or merge)\n   - Verify dimensions after extrusion match the description\n\n5. **Code Implementation Strategy**:\n   - Plan the sequence of CadQuery operations\n   - Determine necessary CadQuery functions and methods\n   - Consider how to organize code for clarity and readability\n\n6. **When scaling in CadQuery:**:\n   - Directly scale the size, define a scaling factor variable, and apply the scaling factor directly to all coordinates and dimensions\n   - Don't try to use a non-existent `.scale()` method on Workplane objects\n\nAfter your thinking process, provide clean, working CadQuery Python code to create the 3D model.\nThink step by step, but only keep a minimum draft for each thinking step, with 50 words at most.\ndescription:\n"

STYLES = ("full", "yuvit", "cadcoder", "bare")


def full_system() -> str:
    parts = ["You write CadQuery scripts that build 3D parts for a 3D printer and for SolidWorks.", "",
             RULES, CHEAT_SHEET, ERROR_FIXES, "Worked examples"]
    for i, (req, code) in enumerate(EXAMPLES, 1):
        parts.append(f"\nExample {i}. Request: {req}\n```python\n{code}\n```")
    return "\n".join(parts)


def first_messages(style: str, request: str) -> list[dict]:
    if style == "full":
        return [{"role": "system", "content": full_system()}, {"role": "user", "content": request}]
    if style == "yuvit":
        return [{"role": "system", "content": YUVIT_SYSTEM}, {"role": "user", "content": request}]
    if style == "cadcoder":
        return [{"role": "user", "content": CADCODER_TEMPLATE + request}]
    if style == "bare":
        return [{"role": "user", "content": request}]
    raise ValueError(f"unknown prompt style {style!r}; use one of {STYLES}")


def repair_message(problem: str) -> str:
    return (f"{problem}\n\nFix the script. Reply with the whole corrected script in one ```python block, "
            "with the finished part in the variable result.")
