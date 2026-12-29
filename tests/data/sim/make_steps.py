"""Make the textbook STEP files for the simulation tests (a FreeCAD script).

Run with FreeCAD's own Python, from any folder:
    freecadcmd.exe -c "import runpy; runpy.run_path(r'<this file>', run_name='__main__')"
It writes the files beside itself and overwrites them (they are test data).

Coordinates (mm):
- beam_200x20x10: along +X from x=0 (fixed end at x=0), 20 high in Z, 10 deep in Y (load along -Y).
- plate_hole_300x100x5_d20: 300 along X, 100 along Y, 5 thick in Z, a 20 mm hole through Z on the centre (150, 50).
- column_10x10x300: along +Y from y=0, 10 x 10 in X and Z.
- bar_100x10x10: along +X from x=0, 10 x 10 in Y and Z.
- bracket_L: 60 along X; a foot 40 along Y and 5 thick (z 0..5); an upright wall 5 thick
  (y 0..5) and 30 high (z 0..30); the inside corner (y=5, z=5) left sharp; two 5 mm holes
  through the foot along Z at (15, 22.5) and (45, 22.5).
- channel_U_40x30x20: a U channel open upwards along +Y: a base 40 along X, 5 high (y 0..5), 20 deep in Z, and
  two 5 mm arms (x 0..5 and 35..40) 30 high, so its two arm tops tie as the outermost top face (Y up).
- tube_20x100x20: an upright tube along +Y from y=0 to 100, OD 20 / ID 10, centred on x=0, z=0; its only flat faces
  are the two annular ends (top, normal +Y at y=100; bottom, normal -Y at y=0).
- square_bar_30x200x30_h10: a 30 x 30 mm square bar standing along +Y from y=0 to 200 (x and z from -15 to 15) with
  a 10 mm hole along its length on the axis; held at the bottom and pushed sideways at the top it is a cantilever
  with I = 30^4/12 - pi 10^4/64 = 67009 mm4 and c = 15 mm.
- two_boxes_apart (two solids): a 100 x 10 x 20 box from x=0 and a 30 x 10 x 20 box from x=150, 50 mm apart.
- two_boxes_touching (two solids): a 100 x 10 x 20 box from x=0 and a 20 x 10 x 20 box from x=100 sharing its
  end face; joined they are a 120 x 10 x 20 beam.
- three_boxes_mixed (three solids): a 100 x 10 x 20 box from x=0 and a 60 x 10 x 20 box from x=100 touching it (a
  160 mm beam, 32000 mm3), and a 140 x 10 x 20 box from x=300 apart: the biggest single body (28000 mm3) is not the
  biggest touching group.
- two_boxes_edge (two solids): 10 mm cubes at the origin and at (10, 10, 0), sharing only the edge x=10, y=10.
- two_boxes_tiny_gap (two solids): as two_boxes_touching, the second box 0.0005 mm further out (under TOUCH_MM).

Run with file names (no .step) after the script path in sys.argv to make only those.
"""
import os
import sys

import FreeCAD
import Part

HERE = os.path.dirname(os.path.abspath(__file__))
V = FreeCAD.Vector


def beam():
    return Part.makeBox(200, 10, 20)


def plate_hole():
    plate = Part.makeBox(300, 100, 5)
    hole = Part.makeCylinder(10, 5, V(150, 50, 0), V(0, 0, 1))
    return plate.cut(hole)


def column():
    return Part.makeBox(10, 300, 10)


def bar():
    return Part.makeBox(100, 10, 10)


def bracket():
    foot = Part.makeBox(60, 40, 5)
    wall = Part.makeBox(60, 5, 30)
    body = foot.fuse(wall).removeSplitter()
    for x in (15, 45):
        body = body.cut(Part.makeCylinder(2.5, 5, V(x, 22.5, 0), V(0, 0, 1)))
    return body


def channel():
    base = Part.makeBox(40, 5, 20)
    left = Part.makeBox(5, 30, 20)
    right = Part.makeBox(5, 30, 20, V(35, 0, 0))
    return base.fuse([left, right]).removeSplitter()


def tube():
    outer = Part.makeCylinder(10, 100, V(0, 0, 0), V(0, 1, 0))
    return outer.cut(Part.makeCylinder(5, 100, V(0, 0, 0), V(0, 1, 0)))


def square_bar():
    bar = Part.makeBox(30, 200, 30, V(-15, 0, -15))
    return bar.cut(Part.makeCylinder(5, 200, V(0, 0, 0), V(0, 1, 0)))


def two_apart():
    return Part.makeCompound([Part.makeBox(100, 10, 20), Part.makeBox(30, 10, 20, V(150, 0, 0))])


def two_touching():
    return Part.makeCompound([Part.makeBox(100, 10, 20), Part.makeBox(20, 10, 20, V(100, 0, 0))])


def three_mixed():
    return Part.makeCompound([Part.makeBox(100, 10, 20), Part.makeBox(60, 10, 20, V(100, 0, 0)),
                              Part.makeBox(140, 10, 20, V(300, 0, 0))])


def two_edge():
    return Part.makeCompound([Part.makeBox(10, 10, 10), Part.makeBox(10, 10, 10, V(10, 10, 0))])


def two_tiny_gap():
    return Part.makeCompound([Part.makeBox(100, 10, 20), Part.makeBox(20, 10, 20, V(100.0005, 0, 0))])


SHAPES = {
    "beam_200x20x10": beam,
    "plate_hole_300x100x5_d20": plate_hole,
    "column_10x10x300": column,
    "bar_100x10x10": bar,
    "bracket_L": bracket,
    "channel_U_40x30x20": channel,
    "tube_20x100x20": tube,
    "square_bar_30x200x30_h10": square_bar,
}

# STEP files of several solids (name: (maker, how many solids))
MULTI = {
    "two_boxes_apart": (two_apart, 2),
    "two_boxes_touching": (two_touching, 2),
    "three_boxes_mixed": (three_mixed, 3),
    "two_boxes_edge": (two_edge, 2),
    "two_boxes_tiny_gap": (two_tiny_gap, 2),
}


def main():
    makers = {name: (make, 1) for name, make in SHAPES.items()} | MULTI
    only = set(sys.argv[1:])
    for name, (make, solids) in makers.items():
        if only and name not in only:
            continue
        shape = make()
        if not shape.isValid() or len(shape.Solids) != solids:
            raise RuntimeError(f"{name}: not {solids} valid solid(s)")
        path = os.path.join(HERE, name + ".step")
        shape.exportStep(path)
        print(f"{name}: volume {shape.Volume:.1f} mm3, faces {len(shape.Faces)}, "
              f"{os.path.getsize(path)} bytes")


if __name__ == "__main__":
    main()
