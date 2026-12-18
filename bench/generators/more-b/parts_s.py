ITEMS = []


def P(id, text, exp, code, vol=0.012):
    ITEMS.append(dict(id=id, text=text, exp=exp, code=code, vol=vol))


B = lambda *d, tol=0.5: {"bbox": list(d), "bbox_tol": tol}


def H(exp, *holes):
    e = dict(exp)
    e["holes"] = list(holes)
    return e


P("S401", "spacer for my bike wheel axle, a tube 14 outside 10.2 inside, 22 long",
  H(B(14, 14, 22), {"d": 10.2, "count": 1, "tol": 0.2}), """
import cadquery as cq
result = cq.Workplane("XY").circle(7).circle(5.1).extrude(22)
""")

P("S402", "nose cone for a model rocket, just a plain cone, 24 dia and 60 long",
  B(24, 24, 60), """
import cadquery as cq
result = cq.Workplane("XZ").polyline([(0, 0), (12, 0), (0, 60)]).close().revolve(360, (0, 0, 0), (0, 1, 0))
""")

P("S403", "hex standoff 5.5 across flats 10 long, 2.5 hole through",
  H(B(6.35, 5.5, 10, tol=0.3), {"d": 2.5, "count": 1, "tol": 0.15}), """
import cadquery as cq
result = cq.Workplane("XY").polygon(6, 5.5 / 0.8660254).extrude(10).faces(">Z").workplane().hole(2.5)
""", 0.02)

P("S404", "wooden dowel replacement, 8mm round 40 long, chamfer both ends 1mm",
  B(8, 8, 40, tol=0.3), """
import cadquery as cq
result = cq.Workplane("XY").circle(4).extrude(40).edges().chamfer(1)
""")

P("S405", "fishing sinker: a ball 20mm with a 2 mm hole straight through the middle",
  H(B(20, 20, 20), {"d": 2, "count": 1, "tol": 0.15}), """
import cadquery as cq
result = cq.Workplane("XY").sphere(10).cut(cq.Workplane("XY").circle(1).extrude(12, both=True))
""")

P("S406", "round stepping stone for the garden, 30cm across, 4cm thick, top edge rounded 10mm",
  B(300, 300, 40), """
import cadquery as cq
result = cq.Workplane("XY").circle(150).extrude(40).faces(">Z").edges().fillet(10)
""")

P("S407", "handlebar end plug: 18 dia 20 long going in the bar, with a flange 24 dia 3 thick on the outer end",
  B(24, 24, 23), """
import cadquery as cq
result = cq.Workplane("XY").circle(12).extrude(3).union(cq.Workplane("XY").workplane(offset=3).circle(9).extrude(20))
""")

P("S408", "test block for heat set inserts, 20x20x10 with a 4mm hole 8 deep in the top middle",
  H(B(20, 20, 10), {"d": 4, "count": 1}), """
import cadquery as cq
result = cq.Workplane("XY").box(20, 20, 10, centered=(True, True, False)).cut(cq.Workplane("XY").workplane(offset=2).circle(2).extrude(8))
""")

P("S409", "rectangle tube 30 by 15 outside, wall 2, 120 long",
  B(30, 15, 120), """
import cadquery as cq
result = cq.Workplane("XY").rect(30, 15).rect(26, 11).extrude(120)
""")

P("S410", "angle profile 30 x 30, 3mm thick, 200 long, sharp corners",
  B(30, 30, 200), """
import cadquery as cq
result = cq.Workplane("XY").polyline([(0, 0), (30, 0), (30, 3), (3, 3), (3, 30), (0, 30)]).close().extrude(200)
""")

P("S411", "T profile for the workbench edge: top 30 wide 4 thick, the stem under it 20 tall 4 thick, 100 long",
  B(30, 24, 100), """
import cadquery as cq
top = cq.Workplane("XY").center(0, 22).rect(30, 4).extrude(100)
stem = cq.Workplane("XY").center(0, 10).rect(4, 20).extrude(100)
result = top.union(stem)
""")

P("S412", "pyramid with a hexagon base, 40 across the corners, 30 high, pointy",
  {"bbox": [40, 34.64, 30], "bbox_tol": 0.5}, """
import cadquery as cq
result = cq.Workplane("XY").polygon(6, 40).workplane(offset=30).polygon(6, 0.02).loft()
""", 0.015)

P("S413", "turntable disc for painting my minis, 120 across, 4 thick, 8 holes of 10mm on a 90 circle",
  H(B(120, 120, 4, tol=0.3), {"d": 10, "count": 8, "pcd": 90}), """
import cadquery as cq
result = cq.Workplane("XY").circle(60).extrude(4).faces(">Z").workplane().polarArray(45, 0, 360, 8).hole(10)
""")

P("S414", "wheel chock for my trailer. side is a right triangle, 150 along the ground and 80 high with the back vertical, 100 wide",
  B(150, 80, 100), """
import cadquery as cq
result = cq.Workplane("XZ").polyline([(0, 0), (150, 0), (0, 80)]).close().extrude(50, both=True)
""")

P("S415", "cylinder 40 dia 60 tall with a 20 hole 30 deep from the top only",
  H(B(40, 40, 60), {"d": 20, "count": 1}), """
import cadquery as cq
result = cq.Workplane("XY").circle(20).extrude(60).cut(cq.Workplane("XY").workplane(offset=30).circle(10).extrude(30))
""")

P("S416", "pedal spacer ring for 9/16 inch thread, so 14.3 inside, 25 outside and 4 thick",
  H(B(25, 25, 4, tol=0.3), {"d": 14.3, "count": 1, "tol": 0.2}), """
import cadquery as cq
result = cq.Workplane("XY").circle(12.5).circle(7.15).extrude(4)
""")

P("S417", "octagon bar 30 across flats, 50 long, 10mm hole down the middle",
  H(B(30, 30, 50), {"d": 10, "count": 1}), """
import cadquery as cq
import math
r = cq.Workplane("XY").polygon(8, 30 / math.cos(math.pi / 8)).extrude(50).rotate((0, 0, 0), (0, 0, 1), 22.5)
result = r.faces(">Z").workplane().hole(10)
""")

P("S418", "gutter piece, half of a tube 100 outside with 3 wall, 200 long",
  B(100, 50, 200), """
import cadquery as cq
tube = cq.Workplane("XY").circle(50).circle(47).extrude(200)
result = tube.intersect(cq.Workplane("XY").box(110, 60, 200, centered=(True, False, False)))
""")

P("S419", "spacer to go behind the license plate, 520 x 110, 3mm thick, corners rounded 10",
  B(520, 110, 3, tol=0.5), """
import cadquery as cq
result = cq.Workplane("XY").box(520, 110, 3).edges("|Z").fillet(10)
""")

P("S420", "o-ring shape, 30 inside, round cord 3mm",
  B(36, 36, 3, tol=0.3), """
import cadquery as cq
result = cq.Workplane("XY").add(cq.Solid.makeTorus(16.5, 1.5))
""", 0.015)

P("S421", "ball 50mm but cut flat on the bottom, take off 5mm so it sits on the table",
  B(50, 50, 45), """
import cadquery as cq
result = cq.Workplane("XY").sphere(25).intersect(cq.Workplane("XY").box(60, 60, 60, centered=(True, True, False)).translate((0, 0, -20)))
""")

P("S422", "disc 60 dia 5 thick with a slot 3 wide from the edge in to the centre",
  B(60, 60, 5), """
import cadquery as cq
result = cq.Workplane("XY").circle(30).extrude(5).cut(cq.Workplane("XY").box(31, 3, 5, centered=(False, True, False)))
""")

P("S423", "arrow sign for the garden path, 3mm thick. shaft 60 long 10 wide and a triangle head 30 wide 20 long",
  B(80, 30, 3, tol=0.3), """
import cadquery as cq
pts = [(0, -5), (60, -5), (60, -15), (80, 0), (60, 15), (60, 5), (0, 5)]
result = cq.Workplane("XY").polyline(pts).close().extrude(3)
""")

P("S424", "cone, cut off on top: 60 at the bottom 30 at the top and 40 high, with a 10mm hole through the middle",
  H(B(60, 60, 40), {"d": 10, "count": 1}), """
import cadquery as cq
result = cq.Workplane("XZ").polyline([(5, 0), (30, 0), (15, 40), (5, 40)]).close().revolve(360, (0, 0, 0), (0, 1, 0))
""")

P("S425", "closed hollow cube, 50mm outside, 2mm walls on all sides",
  B(50, 50, 50), """
import cadquery as cq
result = cq.Workplane("XY").box(50, 50, 50).cut(cq.Workplane("XY").box(46, 46, 46))
""")

P("S426", "weight insert: solid cylinder 50 dia 50 tall but with a closed hollow ball 40 dia hidden in the middle, so i can fill it with sand later",
  B(50, 50, 50), """
import cadquery as cq
result = cq.Workplane("XY").circle(25).extrude(50).cut(cq.Workplane("XY").sphere(20).translate((0, 0, 25)))
""")

P("S427", "rod 25 dia 100 long but with 4 flats so it is 20 across the flats both ways",
  B(20, 20, 100), """
import cadquery as cq
result = cq.Workplane("XY").circle(12.5).extrude(100).intersect(cq.Workplane("XY").rect(20, 20).extrude(100))
""")

P("S428", "plate 150 x 100 x 5, 15 holes of 8mm in a grid, 5 by 3, 25 apart",
  H(B(150, 100, 5), {"d": 8, "count": 15, "spread": [100, 50]}), """
import cadquery as cq
result = cq.Workplane("XY").box(150, 100, 5).faces(">Z").workplane().rarray(25, 25, 5, 3).hole(8)
""")

P("S429", "oval cylinder, 60 by 30 and 50 tall",
  B(60, 30, 50), """
import cadquery as cq
result = cq.Workplane("XY").ellipse(30, 15).extrude(50)
""")

P("S430", "half a ball, solid, 6cm across",
  B(60, 60, 30), """
import cadquery as cq
result = cq.Workplane("XY").sphere(30).intersect(cq.Workplane("XY").box(70, 70, 40, centered=(True, True, False)))
""")

P("S431", "jump for my rc car, 100 wide: goes up a slope over 50mm to 30 high, flat on top for 50, then down again over 50",
  B(150, 30, 100), """
import cadquery as cq
result = cq.Workplane("XZ").polyline([(0, 0), (150, 0), (100, 30), (50, 30)]).close().extrude(50, both=True)
""")

P("S432", "a 40mm cube with all 8 corners cut off, each cut 10mm along the edges",
  B(40, 40, 40), """
import cadquery as cq
import math
r = cq.Workplane("XY").box(40, 40, 40)
for sx in (-1, 1):
    for sy in (-1, 1):
        for sz in (-1, 1):
            n = cq.Vector(sx, sy, sz).normalized()
            cut = cq.Workplane("XY").box(100, 100, 100).translate((0, 0, 50 + 50 / math.sqrt(3)))
            axis = cq.Vector(0, 0, 1).cross(n)
            r = r.cut(cut.rotate((0, 0, 0), axis.toTuple(), math.degrees(math.acos(n.z))))
result = r
""")

P("S433", "spacer cylinder 30 dia 40 tall with a cross hole 8mm, 10 down from the top",
  H(B(30, 30, 40), {"d": 8, "count": 1}), """
import cadquery as cq
r = cq.Workplane("XY").circle(15).extrude(40)
result = r.cut(cq.Workplane("XY").cylinder(40, 4, direct=(1, 0, 0)).translate((0, 0, 30)))
""")

P("S434", "ring 50 outside 40 inside, 20 tall, with a 5mm hole across going through both walls, halfway up",
  H(B(50, 50, 20), {"d": 5, "count": 1}), """
import cadquery as cq
r = cq.Workplane("XY").circle(25).circle(20).extrude(20)
result = r.cut(cq.Workplane("XY").cylinder(60, 2.5, direct=(1, 0, 0)).translate((0, 0, 10)))
""")

P("S435", "dice blank: a 30 cube rounded by cutting it with a 40 ball, both centred",
  B(30, 30, 30), """
import cadquery as cq
result = cq.Workplane("XY").box(30, 30, 30).intersect(cq.Workplane("XY").sphere(20))
""")

P("S436", "meccano style strip, 200 x 20 x 2, 9 holes of 4mm on the centre line, 20 apart",
  H(B(200, 20, 2, tol=0.3), {"d": 4, "count": 9, "spread": [0, 160]}), """
import cadquery as cq
result = cq.Workplane("XY").box(200, 20, 2).faces(">Z").workplane().rarray(20, 1, 9, 1).hole(4)
""")

P("S437", "square frustum: base 60x60, top 30x30, 40 high",
  B(60, 60, 40), """
import cadquery as cq
result = cq.Workplane("XY").rect(60, 60).workplane(offset=40).rect(30, 30).loft()
""")

P("S438", "pin 16 dia 120 long, both ends chamfer 2mm and a groove in the middle 2 wide 1 deep all around",
  B(16, 16, 120), """
import cadquery as cq
r = cq.Workplane("XY").circle(8).extrude(120).edges().chamfer(2)
result = r.cut(cq.Workplane("XY").workplane(offset=59).circle(8).circle(7).extrude(2))
""")

P("S439", "block 100 x 50 x 30 with a half round channel 40 wide along the top, the full 100 length",
  B(100, 50, 30), """
import cadquery as cq
r = cq.Workplane("XY").box(100, 50, 30, centered=(True, True, False))
result = r.cut(cq.Workplane("XY").cylinder(100, 20, direct=(1, 0, 0)).translate((0, 0, 30)))
""")

P("S440", "plate 100x100x4 with a square hole 60 x 60 in the middle but turned 45 degrees, like a diamond",
  B(100, 100, 4, tol=0.3), """
import cadquery as cq
result = cq.Workplane("XY").box(100, 100, 4).cut(cq.Workplane("XY").box(60, 60, 4).rotate((0, 0, 0), (0, 0, 1), 45))
""")

P("S441", "extension tube for the pole saw, 32 outside 28 inside, 1 meter long",
  H(B(32, 32, 1000), {"d": 28, "count": 1}), """
import cadquery as cq
result = cq.Workplane("XY").circle(16).circle(14).extrude(1000)
""")

P("S442", "triangle plate, all sides 80, 5 thick, 6mm hole in the centre",
  H(B(80, 69.28, 5), {"d": 6, "count": 1}), """
import cadquery as cq
result = cq.Workplane("XY").polygon(3, 80 / 0.8660254).extrude(5).faces(">Z").workplane().hole(6)
""")

P("S443", "disc 100 dia 10 thick and a boss on top 50 dia 20 tall",
  B(100, 100, 30), """
import cadquery as cq
result = cq.Workplane("XY").circle(50).extrude(10).union(cq.Workplane("XY").circle(25).extrude(30))
""")

P("S444", "gear shift knob, ball 40 dia with an 8 mm hole 20 deep for the stick",
  H(B(40, 40, 40), {"d": 8, "count": 1}), """
import cadquery as cq
result = cq.Workplane("XY").sphere(20).cut(cq.Workplane("XY").workplane(offset=-20).circle(4).extrude(20))
""")

P("S445", "pentagon plate 60 across the corners, 5 thick",
  {"bbox": [57.06, 54.27, 5], "bbox_tol": 0.5}, """
import cadquery as cq
result = cq.Workplane("XY").polygon(5, 60).extrude(5)
""")

P("S446", "cylinder 60 dia 30 tall, two slots 6 wide 5 deep across the top, crossing in the middle",
  B(60, 60, 30), """
import cadquery as cq
r = cq.Workplane("XY").circle(30).extrude(30)
r = r.cut(cq.Workplane("XY").box(70, 6, 5).translate((0, 0, 27.5))).cut(cq.Workplane("XY").box(6, 70, 5).translate((0, 0, 27.5)))
result = r
""")

P("S447", "marker post for the garden, square and tapered, 30x30 at the bottom, 20x20 at the top, 150 tall",
  B(30, 30, 150), """
import cadquery as cq
result = cq.Workplane("XY").rect(30, 30).workplane(offset=150).rect(20, 20).loft()
""")

P("S448", "plate 120 x 80 x 10 with a pocket 100 x 60, 5 deep, the pocket corners rounded 8",
  B(120, 80, 10), """
import cadquery as cq
r = cq.Workplane("XY").box(120, 80, 10, centered=(True, True, False))
pocket = cq.Workplane("XY").workplane(offset=5).rect(100, 60).extrude(5).edges("|Z").fillet(8)
result = r.cut(pocket)
""")

P("S449", "box 60x40x30, the 4 vertical edges rounded 5 and the top edges 2",
  B(60, 40, 30), """
import cadquery as cq
result = cq.Workplane("XY").box(60, 40, 30).edges("|Z").fillet(5).faces(">Z").edges().fillet(2)
""")

P("S450", "round plate 80 with one side cut flat, the flat is 10 in from the edge, 4 thick",
  B(80, 70, 4), """
import cadquery as cq
result = cq.Workplane("XY").circle(40).extrude(4).cut(cq.Workplane("XY").box(20, 100, 4, centered=(False, True, False)).translate((30, 0, 0)))
""")

P("S451", "block 1 by 2 by 3 inches with a half inch hole through it the long way, centred",
  H(B(25.4, 50.8, 76.2, tol=0.3), {"d": 12.7, "count": 1, "tol": 0.2}), """
import cadquery as cq
result = cq.Workplane("XY").box(25.4, 50.8, 76.2).faces(">Z").workplane().hole(12.7)
""")

P("S452", "piece of 2 by 4 wood, one foot long. use real inches, 2 x 4 x 12",
  B(50.8, 101.6, 304.8), """
import cadquery as cq
result = cq.Workplane("XY").box(50.8, 101.6, 304.8)
""")

P("S453", "plate 60 x 30 x 6 with two 8.5 holes 40 apart and a 4mm hole between them in the middle",
  H(B(60, 30, 6), {"d": 8.5, "count": 2, "spread": [0, 40], "tol": 0.2}, {"d": 4, "count": 1}), """
import cadquery as cq
r = cq.Workplane("XY").box(60, 30, 6).faces(">Z").workplane().pushPoints([(-20, 0), (20, 0)]).hole(8.5)
result = r.faces(">Z").workplane().hole(4)
""")

P("S454", "rod 15 dia 30 long with a slot 3 wide cut across one end, 10 deep, like a big screwdriver tip",
  B(15, 15, 30), """
import cadquery as cq
result = cq.Workplane("XY").circle(7.5).extrude(30).cut(cq.Workplane("XY").box(20, 3, 10).translate((0, 0, 25)))
""")

P("S455", "float for my fishing, a hollow ball 100 outside, 2mm wall, closed",
  B(100, 100, 100), """
import cadquery as cq
result = cq.Workplane("XY").sphere(50).cut(cq.Workplane("XY").sphere(48))
""")

P("S456", "pipe 40 outside 34 inside, one end cut square and the other cut at 45 degrees, 100 long on the long side",
  B(40, 40, 100), """
import cadquery as cq
r = cq.Workplane("XY").circle(20).circle(17).extrude(100)
cutter = cq.Workplane("XY").box(200, 200, 200, centered=(True, True, False)).rotate((0, 0, 0), (0, 1, 0), 45).translate((-20, 0, 100))
result = r.cut(cutter)
""")

P("S457", "frame 200 x 150 outside, the border 20 wide, 5 thick",
  B(200, 150, 5), """
import cadquery as cq
result = cq.Workplane("XY").rect(200, 150).rect(160, 110).extrude(5)
""")

P("S458", "moon shape: disc 60mm minus a disc 50mm moved 15 to the side, 5 thick",
  {"bbox_range": [[44, 49], [59.5, 60.5], [4.8, 5.2]]}, """
import cadquery as cq
result = cq.Workplane("XY").circle(30).extrude(5).cut(cq.Workplane("XY").center(15, 0).circle(25).extrude(5))
""")

P("S459", "dome, 100 across the bottom and 30 high, a piece of a ball, solid",
  B(100, 100, 30), """
import cadquery as cq
R = (50 ** 2 + 30 ** 2) / 60
result = cq.Workplane("XY").sphere(R).translate((0, 0, 30 - R)).intersect(cq.Workplane("XY").box(120, 120, 40, centered=(True, True, False)))
""")

P("S460", "block 80x40x20 with a 10 mm 45 degree chamfer on one of the top long edges",
  B(80, 40, 20), """
import cadquery as cq
result = cq.Workplane("XY").box(80, 40, 20).edges("|X and >Z and >Y").chamfer(10)
""")

P("S461", "round block 40 dia 40 tall with a hex hole 10 across flats through it",
  B(40, 40, 40), """
import cadquery as cq
result = cq.Workplane("XY").circle(20).extrude(40).cut(cq.Workplane("XY").polygon(6, 10 / 0.8660254).extrude(40))
""")

P("S462", "plate 100x40x5 with 3 slots side by side, 30 long 6 wide with round ends, 20 apart, going across the 40",
  B(100, 40, 5), """
import cadquery as cq
r = cq.Workplane("XY").box(100, 40, 5)
result = r.cut(cq.Workplane("XY").pushPoints([(-20, 0), (0, 0), (20, 0)]).slot2D(30, 6, 90).extrude(2.5, both=True))
""")

P("S463", "solid tee fitting: a 20 dia rod 60 long lying down and a 20 dia rod going up from its middle, 40 from the axis",
  B(60, 20, 50), """
import cadquery as cq
a = cq.Workplane("XY").cylinder(60, 10, direct=(1, 0, 0))
b = cq.Workplane("XY").circle(10).extrude(40)
result = a.union(b)
""")

P("S464", "joystick stick: rod 10 dia 50 tall with a ball 20 on top, the ball centre on the rod end",
  B(20, 20, 60), """
import cadquery as cq
result = cq.Workplane("XY").circle(5).extrude(50).union(cq.Workplane("XY").sphere(10).translate((0, 0, 50)))
""")

P("S465", "half a washer, flat ring 40 out 30 in, 3 thick, cut in half",
  B(40, 20, 3, tol=0.3), """
import cadquery as cq
r = cq.Workplane("XY").circle(20).circle(15).extrude(3)
result = r.intersect(cq.Workplane("XY").box(50, 30, 3, centered=(True, False, False)))
""")

P("S466", "regular tetrahedron with 50mm edges",
  {"bbox": [50, 43.3, 40.82], "bbox_tol": 0.5}, """
import cadquery as cq
import math
h = 50 * math.sqrt(2 / 3)
pts = [cq.Vector(0, 0, 0), cq.Vector(50, 0, 0), cq.Vector(25, 43.30127, 0), cq.Vector(25, 14.43376, h)]
faces = [cq.Face.makeFromWires(cq.Wire.makePolygon([pts[a], pts[b], pts[c]], close=True))
         for a, b, c in [(0, 1, 2), (0, 1, 3), (1, 2, 3), (2, 0, 3)]]
result = cq.Workplane("XY").add(cq.Solid.makeSolid(cq.Shell.makeShell(faces)))
""")

P("S467", "3 stairs for my model railway, each step 20 high and 20 deep, 60 wide",
  B(60, 60, 60), """
import cadquery as cq
pts = [(0, 0), (60, 0), (60, 20), (40, 20), (40, 40), (20, 40), (20, 60), (0, 60)]
result = cq.Workplane("XZ").polyline(pts).close().extrude(30, both=True)
""")

P("S468", "spinner for the plane prop, cone 30 at the base 35 long, with a 5mm hole 20 deep up from the base for the shaft",
  H(B(30, 30, 35), {"d": 5, "count": 1}), """
import cadquery as cq
cone = cq.Workplane("XZ").polyline([(0, 0), (15, 0), (0, 35)]).close().revolve(360, (0, 0, 0), (0, 1, 0))
result = cone.cut(cq.Workplane("XY").circle(2.5).extrude(20))
""", 0.015)

P("S469", "disc 70 dia 15 thick with a cross shaped hole through it, the arms 30 long and 6 wide",
  B(70, 70, 15), """
import cadquery as cq
r = cq.Workplane("XY").circle(35).extrude(15)
result = r.cut(cq.Workplane("XY").rect(30, 6).extrude(15)).cut(cq.Workplane("XY").rect(6, 30).extrude(15))
""")

P("S470", "grip disc 50 across 8 thick with 12 round scallops in the edge, 8 dia, centred on the edge",
  B(50, 50, 8, tol=1.2), """
import cadquery as cq
r = cq.Workplane("XY").circle(25).extrude(8)
result = r.cut(cq.Workplane("XY").polarArray(25, 15, 360, 12).circle(4).extrude(8))
""")

P("S471", "bar 200 x 30 x 3, both short ends fully rounded, 2 holes 6 mm 170 apart",
  H(B(200, 30, 3, tol=0.3), {"d": 6, "count": 2, "spread": [0, 170]}), """
import cadquery as cq
result = cq.Workplane("XY").slot2D(200, 30).extrude(3).faces(">Z").workplane().pushPoints([(-85, 0), (85, 0)]).hole(6)
""")

P("S472", "hex tube 22 across flats outside, round hole 16, 40 long",
  H(B(25.4, 22, 40), {"d": 16, "count": 1}), """
import cadquery as cq
result = cq.Workplane("XY").polygon(6, 22 / 0.8660254).extrude(40).faces(">Z").workplane().hole(16)
""")

P("S473", "token for a board game, 25 dia 2 thick, with a raised rim 1 wide 0.5 high on both faces",
  B(25, 25, 3, tol=0.2), """
import cadquery as cq
coin = cq.Workplane("XY").circle(12.5).extrude(2)
rim = cq.Workplane("XY").workplane(offset=-0.5).circle(12.5).circle(11.5).extrude(3)
result = coin.union(rim)
""")

P("S474", "clevis pin: 10 dia 40 long, head 14 dia 4 thick on one end, and a 2mm hole across 5 from the other end",
  H(B(14, 14, 44), {"d": 2, "count": 1, "tol": 0.15}), """
import cadquery as cq
r = cq.Workplane("XY").circle(5).extrude(40).union(cq.Workplane("XY").workplane(offset=40).circle(7).extrude(4))
result = r.cut(cq.Workplane("XY").cylinder(20, 1, direct=(1, 0, 0)).translate((0, 0, 5)))
""")

P("S475", "square plate 70x70x6, corners rounded 10, a 50 hole in the middle",
  H(B(70, 70, 6), {"d": 50, "count": 1}), """
import cadquery as cq
result = cq.Workplane("XY").box(70, 70, 6).edges("|Z").fillet(10).faces(">Z").workplane().hole(50)
""")

P("S476", "ball 60 with two flats cut on opposite sides, 50 between the flats",
  B(60, 60, 50), """
import cadquery as cq
result = cq.Workplane("XY").sphere(30).intersect(cq.Workplane("XY").box(70, 70, 50))
""")

P("S477", "open box 120 x 80 x 60, 3mm walls and bottom, with a flange sticking out 10 all around the top edge, 3 thick",
  B(140, 100, 60), """
import cadquery as cq
r = cq.Workplane("XY").box(120, 80, 60, centered=(True, True, False))
r = r.union(cq.Workplane("XY").workplane(offset=57).rect(140, 100).extrude(3))
result = r.cut(cq.Workplane("XY").workplane(offset=3).rect(114, 74).extrude(57))
""")

P("S478", "chain link plate: a stadium shape 50 long and 20 wide, 3 thick, with two 10mm holes 30 apart",
  H(B(50, 20, 3, tol=0.3), {"d": 10, "count": 2, "spread": [0, 30]}), """
import cadquery as cq
result = cq.Workplane("XY").slot2D(50, 20).extrude(3).faces(">Z").workplane().pushPoints([(-15, 0), (15, 0)]).hole(10)
""")

P("S479", "triangle bar 30 each side 200 long, 6mm hole along the middle of it",
  H(B(30, 25.98, 200), {"d": 6, "count": 1}), """
import cadquery as cq
result = cq.Workplane("XY").polygon(3, 30 / 0.8660254).extrude(200).faces(">Z").workplane().hole(6)
""")

P("S480", "60 dia cylinder 20 tall with a half ball of 60 on top",
  B(60, 60, 50), """
import cadquery as cq
result = cq.Workplane("XY").circle(30).extrude(20).union(cq.Workplane("XY").sphere(30).translate((0, 0, 20)).intersect(cq.Workplane("XY").box(70, 70, 40, centered=(True, True, False)).translate((0, 0, 20))))
""")

P("S481", "block 90 x 50 x 25 with a 12 hole through the middle and a counterbore 30 dia 5 deep on top",
  H(B(90, 50, 25), {"d": 12, "count": 1}, {"d": 30, "count": 1}), """
import cadquery as cq
result = cq.Workplane("XY").box(90, 50, 25).faces(">Z").workplane().cboreHole(12, 30, 5)
""")

P("S482", "sealed tube: 40 outside, 34 inside, 60 long, both ends closed 3mm",
  B(40, 40, 60), """
import cadquery as cq
result = cq.Workplane("XY").circle(20).extrude(60).cut(cq.Workplane("XY").workplane(offset=3).circle(17).extrude(54))
""")

P("S483", "triangle frame, sides 100 on the outside, the border 10 wide, 4 thick",
  B(100, 86.6, 4), """
import cadquery as cq
import math
R = 100 / math.sqrt(3)
r_in = R - 2 * 10
result = cq.Workplane("XY").polygon(3, 2 * R).extrude(4).cut(cq.Workplane("XY").polygon(3, 2 * r_in).extrude(4))
""")

P("S484", "big hoop 200 outside, the cross section a 10 x 10 square",
  H(B(200, 200, 10), {"d": 180, "count": 1}), """
import cadquery as cq
result = cq.Workplane("XY").circle(100).circle(90).extrude(10)
""")

P("S485", "base 50x50x10 with a round boss 30 dia 10 high in the middle and a 10mm hole through both",
  H(B(50, 50, 20), {"d": 10, "count": 1}), """
import cadquery as cq
r = cq.Workplane("XY").box(50, 50, 10, centered=(True, True, False)).union(cq.Workplane("XY").circle(15).extrude(20))
result = r.cut(cq.Workplane("XY").circle(5).extrude(20))
""")

P("S486", "disc 40 dia 8 thick with a slot 20 wide 4 deep straight across the top",
  B(40, 40, 8), """
import cadquery as cq
result = cq.Workplane("XY").circle(20).extrude(8).cut(cq.Workplane("XY").box(50, 20, 4).translate((0, 0, 6)))
""")

P("S487", "tube 25 outside 21 inside, 60 long, with a flange in the middle 32 dia 3 thick",
  H(B(32, 32, 60), {"d": 21, "count": 1}), """
import cadquery as cq
r = cq.Workplane("XY").circle(12.5).extrude(60).union(cq.Workplane("XY").workplane(offset=28.5).circle(16).extrude(3))
result = r.cut(cq.Workplane("XY").circle(10.5).extrude(60))
""")

P("S488", "square bar 12 x 12, 100 long, the 4 long edges rounded 3",
  B(12, 12, 100), """
import cadquery as cq
result = cq.Workplane("XY").rect(12, 12).extrude(100).edges("|Z").fillet(3)
""")

P("S489", "hourglass: two cones meeting at a 10 dia neck, the ends 40 dia, 60 tall all together",
  B(40, 40, 60), """
import cadquery as cq
result = cq.Workplane("XZ").polyline([(0, 0), (20, 0), (5, 30), (20, 60), (0, 60)]).close().revolve(360, (0, 0, 0), (0, 1, 0))
""")

P("S490", "plate 60x60x6 with quarter round notches r10 in all 4 corners",
  B(60, 60, 6), """
import cadquery as cq
r = cq.Workplane("XY").box(60, 60, 6)
result = r.cut(cq.Workplane("XY").rect(60, 60, forConstruction=True).vertices().circle(10).extrude(3, both=True))
""")

P("S491", "C ring, 270 degrees of a ring 50 out 40 in, 10 tall",
  B(50, 50, 10, tol=0.6), """
import cadquery as cq
r = cq.Workplane("XY").circle(25).circle(20).extrude(10)
result = r.cut(cq.Workplane("XY").box(30, 30, 10, centered=(False, False, False)))
""")

P("S492", "V block 60 long 20 x 20, with a 90 degree V groove 10 deep along the top",
  B(60, 20, 20), """
import cadquery as cq
r = cq.Workplane("XY").box(60, 20, 20, centered=(True, True, False))
v = cq.Workplane("YZ").polyline([(-10, 20), (10, 20), (0, 10)]).close().extrude(30, both=True)
result = r.cut(v)
""")

P("S493", "table top for the garden, slab 300 x 200 x 18, cut the 4 corners off at 45, 30 along each edge",
  B(300, 200, 18), """
import cadquery as cq
result = cq.Workplane("XY").box(300, 200, 18).edges("|Z").chamfer(30)
""")

P("S494", "hockey puck, 3 inch across 1 inch thick",
  B(76.2, 76.2, 25.4, tol=0.3), """
import cadquery as cq
result = cq.Workplane("XY").circle(38.1).extrude(25.4)
""")

P("S495", "nozzle holder ring for my airbrush: ring 30 dia, 10 thick, 15 hole, and 3 radial holes 3mm in the side 120 degrees apart, halfway up",
  H(B(30, 30, 10), {"d": 15, "count": 1}, {"d": 3, "count": 3, "tol": 0.15}), """
import cadquery as cq
r = cq.Workplane("XY").circle(15).circle(7.5).extrude(10)
for a in (0, 120, 240):
    r = r.cut(cq.Workplane("XY").cylinder(10, 1.5, direct=(1, 0, 0)).translate((11, 0, 5)).rotate((0, 0, 0), (0, 0, 1), a))
result = r
""")

P("S496", "L shaped plate cut out of 6mm sheet, outside the legs are 80 and 50 long, both legs 25 wide",
  B(80, 50, 6), """
import cadquery as cq
result = cq.Workplane("XY").polyline([(0, 0), (80, 0), (80, 25), (25, 25), (25, 50), (0, 50)]).close().extrude(6)
""")

P("S497", "battery spacer for AA, a 14.5 dia rod 50 long with a 5 dia nub 1.5 high on one end",
  B(14.5, 14.5, 51.5, tol=0.3), """
import cadquery as cq
result = cq.Workplane("XY").circle(7.25).extrude(50).union(cq.Workplane("XY").workplane(offset=50).circle(2.5).extrude(1.5))
""")

P("S498", "plate 90 x 90 x 5 with 9 holes 12mm in a 3 x 3 grid, 30 apart",
  H(B(90, 90, 5), {"d": 12, "count": 9, "spread": [60, 60]}), """
import cadquery as cq
result = cq.Workplane("XY").box(90, 90, 5).faces(">Z").workplane().rarray(30, 30, 3, 3).hole(12)
""")

P("S499", "cylinder 30 dia 80 long with a flat milled on one side, 5 deep, only 40 long in the middle",
  B(30, 30, 80), """
import cadquery as cq
r = cq.Workplane("XY").circle(15).extrude(80)
result = r.cut(cq.Workplane("XY").box(10, 40, 40, centered=(False, True, False)).translate((10, 0, 20)))
""")

P("S500", "ring for the rc car wheel, rim protector: 64 outside, 58 inside, 8 wide, with a 1mm chamfer on all 4 edges",
  H(B(64, 64, 8, tol=0.3), {"d": 58, "count": 1, "tol": 0.3}), """
import cadquery as cq
result = cq.Workplane("XY").circle(32).circle(29).extrude(8).edges().chamfer(1)
""")
