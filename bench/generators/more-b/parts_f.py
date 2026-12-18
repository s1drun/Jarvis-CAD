ITEMS = []


def P(id, text, exp, code, vol=None):
    ITEMS.append(dict(id=id, text=text, exp=exp, code=code, vol=vol))


P("F401", "need a wall holder for my cordless drill. back plate 120 wide, 80 tall, 5mm thick with three 5mm screw holes across the top part. at the bottom a shelf sticks out 60mm in front of the plate, also 5 thick, and it has a slot 40 wide cut 45 deep from the front edge so the drill hangs in it by the handle",
  {"bbox": [120, 65, 80], "bbox_tol": 0.5, "holes": [{"d": 5, "count": 3}]}, """
import cadquery as cq
plate = cq.Workplane("XY").box(120, 5, 80, centered=(True, False, False))
shelf = cq.Workplane("XY").box(120, 65, 5, centered=(True, False, False))
slot = cq.Workplane("XY").box(40, 45, 5, centered=(True, False, False)).translate((0, 20, 0))
body = plate.union(shelf).cut(slot)
for x in (-40, 0, 40):
    body = body.cut(cq.Workplane("XY").cylinder(20, 2.5, direct=(0, 1, 0)).translate((x, 2.5, 65)))
result = body
""", 0.01)

P("F402", "firewall mount plate for the motor on my rc plane. square 50mm, 3 thick. 12mm hole in the middle for the shaft, 4 holes 3.2 for the motor on a 25 mm circle, and in the corners 4 holes of 3.5 for the wood screws, 40mm apart",
  {"bbox": [50, 50, 3], "bbox_tol": 0.3, "holes": [{"d": 12, "count": 1}, {"d": 3.2, "count": 4, "tol": 0.15, "pcd": 25}, {"d": 3.5, "count": 4, "tol": 0.15, "spread": [40, 40]}]}, """
import cadquery as cq
r = cq.Workplane("XY").box(50, 50, 3)
r = r.faces(">Z").workplane().hole(12)
r = r.faces(">Z").workplane().polarArray(12.5, 45, 360, 4).hole(3.2)
r = r.faces(">Z").workplane().rect(40, 40, forConstruction=True).vertices().hole(3.5)
result = r
""", 0.01)

P("F403", "kickstand foot for my bike so it dont sink in the grass. oval pad 60 by 35, 5mm thick, and on top a cup 16 mm inside with 3mm walls, cup goes 25 up from the pad, the stand leg goes in there",
  {"bbox": [60, 35, 30], "bbox_tol": 0.5, "holes": [{"d": 16, "count": 1}]}, """
import cadquery as cq
pad = cq.Workplane("XY").ellipse(30, 17.5).extrude(5)
cup = cq.Workplane("XY").workplane(offset=5).circle(11).circle(8).extrude(25)
result = pad.union(cup)
""", 0.015)

P("F404", "hose guide for the garden bed, so the hose dont drag over my plants. square spike 15x15, 200 long, the last 30mm of it going to a point, and a round cap on top 50 dia 10 thick",
  {"bbox": [50, 50, 210], "bbox_tol": 0.6}, """
import cadquery as cq
tip = cq.Workplane("XY").rect(0.4, 0.4).workplane(offset=30).rect(15, 15).loft()
shaft = cq.Workplane("XY").workplane(offset=30).rect(15, 15).extrude(170)
cap = cq.Workplane("XY").workplane(offset=200).circle(25).extrude(10)
result = tip.union(shaft).union(cap)
""", 0.02)

P("F405", "base plate for a raspberry pi 4: 95 x 66 and 3mm thick, with 4 standoffs on top 6 dia 5 tall. holes 2.5 in them going through the plate as well, the hole spacing is 58 by 49",
  {"bbox": [95, 66, 8], "bbox_tol": 0.5, "holes": [{"d": 2.5, "count": 4, "tol": 0.15, "spread": [58, 49]}]}, """
import cadquery as cq
plate = cq.Workplane("XY").box(95, 66, 3, centered=(True, True, False))
posts = cq.Workplane("XY").workplane(offset=3).rect(58, 49, forConstruction=True).vertices().circle(3).extrude(5)
holes = cq.Workplane("XY").rect(58, 49, forConstruction=True).vertices().circle(1.25).extrude(8)
result = plate.union(posts).cut(holes)
""", 0.01)

P("F406", "filament guide block 30 x 20 x 15. a 4mm hole through the long way for the ptfe tube, and two screw holes 3.2 top to bottom, 20mm apart, they should not hit the tube hole",
  {"bbox": [30, 20, 15], "bbox_tol": 0.5, "holes": [{"d": 4, "count": 1}, {"d": 3.2, "count": 2, "tol": 0.15, "spread": [0, 20]}]}, """
import cadquery as cq
r = cq.Workplane("XY").box(30, 20, 15)
r = r.cut(cq.Workplane("XY").cylinder(40, 2, direct=(1, 0, 0)))
r = r.cut(cq.Workplane("XY").pushPoints([(-10, 5.5), (10, 5.5)]).circle(1.6).extrude(10, both=True))
result = r
""", 0.015)

P("F407", "weight plate for my homemade dumbbell. 150mm round, 20 thick, a 30mm hole in the centre for the bar and 3 more 30mm holes to grab it with, on a 100 mm circle",
  {"bbox": [150, 150, 20], "bbox_tol": 0.5, "holes": [{"d": 30, "count": 4}]}, """
import cadquery as cq
r = cq.Workplane("XY").circle(75).extrude(20)
r = r.faces(">Z").workplane().hole(30)
r = r.faces(">Z").workplane().polarArray(50, 90, 360, 3).hole(30)
result = r
""", 0.01)

P("F408", "pegboard hook pls. back plate 50 tall 30 wide 4 thick, on the back 2 pins 5.5mm dia 8 long, 25 apart one above the other. and on the front a 6mm round rod about 70 long sticking out, tilted up like 15 degrees",
  {"bbox_range": [[29.5, 30.5], [75, 86], [49.5, 60]]}, """
import cadquery as cq
import math
a = math.radians(15)
plate = cq.Workplane("XY").box(30, 4, 50, centered=(True, False, False))
pins = cq.Workplane("XY").pushPoints([(0, -4, 12.5), (0, -4, 37.5)]).cylinder(8, 2.75, direct=(0, 1, 0))
rod = cq.Workplane("XY").add(cq.Solid.makeCylinder(3, 72, cq.Vector(0, 2, 15), cq.Vector(0, math.cos(a), math.sin(a))))
result = plate.union(pins).union(rod)
""")

P("F409", "small plate to hold the battery strap in my rc car, 40x20 and 2mm. slot in the middle 25 long and 3 wide for the velcro, and a 3mm hole at each end, 34 apart",
  {"bbox": [40, 20, 2], "bbox_tol": 0.3, "holes": [{"d": 3, "count": 2, "tol": 0.15, "spread": [0, 34]}]}, """
import cadquery as cq
r = cq.Workplane("XY").box(40, 20, 2)
r = r.cut(cq.Workplane("XY").box(25, 3, 2))
r = r.faces(">Z").workplane().pushPoints([(-17, 0), (17, 0)]).hole(3)
result = r
""", 0.015)

P("F410", "guard for a 40mm fan. plate 40 by 40 and 3 thick, 4 mounting holes 3.4 at 32mm spacing, a big round opening 36 in the middle and a cross of 2 bars 3mm wide over it so fingers stay out",
  {"bbox": [40, 40, 3], "bbox_tol": 0.3, "holes": [{"d": 3.4, "count": 4, "tol": 0.15, "spread": [32, 32]}]}, """
import cadquery as cq
r = cq.Workplane("XY").box(40, 40, 3).cut(cq.Workplane("XY").cylinder(3, 18))
r = r.union(cq.Workplane("XY").box(38, 3, 3)).union(cq.Workplane("XY").box(3, 38, 3))
r = r.faces(">Z").workplane().rect(32, 32, forConstruction=True).vertices().hole(3.4)
result = r
""", 0.015)

P("F411", "cable clip that clamps on the edge of my desk, the desk top is 25mm thick. U shape 30 wide, 3mm walls, goes 30 in over the top and under. on the outside of the U a round loop for the cables, 10mm inside, 2.5 wall, running the 30 width",
  {"bbox_range": [[29.5, 30.5], [40, 50], [30.5, 32]], "holes": [{"d": 10, "count": 1}]}, """
import cadquery as cq
top = cq.Workplane("XY").box(30, 33, 3, centered=(True, False, False)).translate((0, 0, 28))
bot = cq.Workplane("XY").box(30, 33, 3, centered=(True, False, False))
web = cq.Workplane("XY").box(30, 3, 31, centered=(True, False, False))
loop = cq.Workplane("YZ").center(-5.5, 15.5).circle(7.5).circle(5).extrude(15, both=True)
result = top.union(bot).union(web).union(loop)
""", 0.04)

P("F412", "heatsink for a little amp chip. base 40x40, 4mm, then 9 fins on top, 1.5 thick, 20 tall, running all the way across. spread them even, the outer fins flush with the edges",
  {"bbox": [40, 40, 24], "bbox_tol": 0.5}, """
import cadquery as cq
base = cq.Workplane("XY").box(40, 40, 4, centered=(True, True, False))
pitch = (40 - 1.5) / 8
xs = [-20 + 0.75 + i * pitch for i in range(9)]
fins = cq.Workplane("XY").workplane(offset=4).pushPoints([(x, 0) for x in xs]).rect(1.5, 40).extrude(20)
result = base.union(fins)
""", 0.01)

P("F413", "knob for the bed levelling screw on my printer. 25 diameter, 8 thick, 3.2 hole through, and from the bottom a hex pocket for an M3 nut, 5.5 across flats 2.5 deep. put 20 little half round grooves of 2 mm round the outside for grip",
  {"bbox": [25, 25, 8], "bbox_tol": 1.0, "holes": [{"d": 3.2, "count": 1, "tol": 0.15}]}, """
import cadquery as cq
import math
r = cq.Workplane("XY").circle(12.5).extrude(8)
grooves = cq.Workplane("XY").polarArray(12.5, 9, 360, 20).circle(1).extrude(8)
r = r.cut(grooves)
r = r.cut(cq.Workplane("XY").circle(1.6).extrude(8))
r = r.cut(cq.Workplane("XY").polygon(6, 5.5 / math.cos(math.radians(30))).extrude(2.5))
result = r
""", 0.03)

P("F414", "plant sign for the veggie garden, flat, 2mm thick. sign part 60 wide 40 tall, and under it a stick 12 wide and 120 long, the last 20 mm of the stick going to a point",
  {"bbox": [60, 160, 2], "bbox_tol": 0.3}, """
import cadquery as cq
pts = [(-30, 120), (30, 120), (30, 160), (-30, 160)]
sign = cq.Workplane("XY").polyline(pts).close().extrude(2)
stick = cq.Workplane("XY").polyline([(0, 0), (6, 20), (6, 120.5), (-6, 120.5), (-6, 20)]).close().extrude(2)
result = sign.union(stick)
""", 0.01)

P("F415", "adapter plate to move the bottle cage lower on my bike frame: 80 long, 25 wide, 4mm thick, both ends fully rounded. two slots 5mm wide and 12 long going the long way, for the bottle bosses, centres 64 apart",
  {"bbox": [80, 25, 4], "bbox_tol": 0.3}, """
import cadquery as cq
r = cq.Workplane("XY").slot2D(80, 25).extrude(4)
r = r.cut(cq.Workplane("XY").pushPoints([(-32, 0), (32, 0)]).slot2D(12, 5).extrude(4))
result = r
""", 0.01)

P("F416", "rudder for my rc boat. blade 60 tall 30 wide and 3mm thick, the back bottom corner rounded off about 15 radius, and a 4mm shaft along the front edge that sticks out 40mm above the blade",
  {"bbox_range": [[31, 33], [3.9, 4.2], [99, 101]]}, """
import cadquery as cq
blade = (cq.Workplane("XZ").moveTo(0, 0).lineTo(15, 0).threePointArc((25.607, 4.393), (30, 15))
         .lineTo(30, 60).lineTo(0, 60).close().extrude(1.5, both=True))
shaft = cq.Workplane("XY").circle(2).extrude(100)
result = blade.union(shaft)
""", 0.07)

P("F417", "riser pad for skateboard trucks, 6mm thick, a rectangle 85 x 60 with the corners rounded 8, and 4 holes 5.5 in the new school pattern, 54 x 41",
  {"bbox": [85, 60, 6], "bbox_tol": 0.5, "holes": [{"d": 5.5, "count": 4, "tol": 0.2, "spread": [54, 41]}]}, """
import cadquery as cq
r = cq.Workplane("XY").box(85, 60, 6).edges("|Z").fillet(8)
r = r.faces(">Z").workplane().rect(54, 41, forConstruction=True).vertices().hole(5.5)
result = r
""", 0.01)

P("F418", "soft jaw for my bench vise. an angle 100mm long, one leg 25 and the other 15 measured outside, 3 thick. on the back of the 25 leg two pockets 10mm for magnets, 2 deep, 60 apart",
  {"bbox": [100, 25, 15], "bbox_tol": 0.5, "holes": [{"d": 10, "count": 2, "spread": [0, 60]}]}, """
import cadquery as cq
prof = cq.Workplane("YZ").polyline([(0, 0), (15, 0), (15, 3), (3, 3), (3, 25), (0, 25)]).close().extrude(50, both=True)
pockets = cq.Workplane("XY").pushPoints([(-30, 1, 14), (30, 1, 14)]).cylinder(2, 5, direct=(0, 1, 0))
result = prof.cut(pockets)
""", 0.01)

P("F419", "something to hold my allen keys. block 80 x 25, 20 high. six holes in a row from the top, 15 deep: 2.5, 3, 3.5, 4.5, 5.5 and 6.5 mm",
  {"bbox": [80, 25, 20], "bbox_tol": 0.5, "holes": [{"d": 2.5, "count": 1, "tol": 0.2}, {"d": 3, "count": 1, "tol": 0.2}, {"d": 3.5, "count": 1, "tol": 0.2}, {"d": 4.5, "count": 1, "tol": 0.2}, {"d": 5.5, "count": 1, "tol": 0.2}, {"d": 6.5, "count": 1, "tol": 0.2}]}, """
import cadquery as cq
r = cq.Workplane("XY").box(80, 25, 20, centered=(True, True, False))
for i, d in enumerate([2.5, 3, 3.5, 4.5, 5.5, 6.5]):
    r = r.cut(cq.Workplane("XY").workplane(offset=5).center(-30 + 12 * i, 0).circle(d / 2).extrude(15))
result = r
""", 0.01)

P("F420", "lid for a project box, 80 by 50, 2mm thick. holes 3.2 in the 4 corners 5mm in from the edges, and a 12mm hole for a push button in the middle",
  {"bbox": [80, 50, 2], "bbox_tol": 0.3, "holes": [{"d": 3.2, "count": 4, "tol": 0.15, "spread": [70, 40]}, {"d": 12, "count": 1}]}, """
import cadquery as cq
r = cq.Workplane("XY").box(80, 50, 2)
r = r.faces(">Z").workplane().rect(70, 40, forConstruction=True).vertices().hole(3.2)
r = r.faces(">Z").workplane().hole(12)
result = r
""", 0.01)

P("F421", "control horn for the elevator. base 24 x 8, 1.5 thick, with two 2mm holes 18 apart. standing up from the middle of the base a fin 1.5 thick, 15 wide at the bottom going to 8 wide at the top, 18 tall above the base, with 3 holes 1.5mm in a column 4 mm apart, the top one 4 below the top",
  {"bbox": [24, 8, 19.5], "bbox_tol": 0.3, "holes": [{"d": 2, "count": 2, "tol": 0.15, "spread": [0, 18]}, {"d": 1.5, "count": 3, "tol": 0.15, "spread": [0, 8]}]}, """
import cadquery as cq
base = cq.Workplane("XY").box(24, 8, 1.5, centered=(True, True, False))
base = base.cut(cq.Workplane("XY").pushPoints([(-9, 0), (9, 0)]).circle(1).extrude(1.5))
fin = cq.Workplane("XZ").polyline([(-7.5, 1.5), (7.5, 1.5), (4, 19.5), (-4, 19.5)]).close().extrude(0.75, both=True)
for z in (15.5, 11.5, 7.5):
    fin = fin.cut(cq.Workplane("XY").cylinder(10, 0.75, direct=(0, 1, 0)).translate((0, 0, z)))
result = base.union(fin)
""", 0.01)

P("F422", "sprinkler end cap for a half inch pipe, slides over the pipe end. 21mm inside, 2.5 wall, 25 deep, and the closed end 3mm thick with 7 holes of 2mm, one in the middle and six around on a 12 circle",
  {"bbox": [26, 26, 28], "bbox_tol": 0.5, "holes": [{"d": 21, "count": 1}, {"d": 2, "count": 7, "tol": 0.15}]}, """
import cadquery as cq
r = cq.Workplane("XY").circle(13).extrude(28)
r = r.cut(cq.Workplane("XY").workplane(offset=3).circle(10.5).extrude(25))
r = r.cut(cq.Workplane("XY").circle(1).extrude(3))
r = r.cut(cq.Workplane("XY").polarArray(6, 0, 360, 6).circle(1).extrude(3))
result = r
""", 0.01)

P("F423", "bike tyre lever: 110 long, 20 wide, 4 thick, one end rounded off, and at the other end a lip going down 4mm, 3mm thick, full width, for hooking under the tyre",
  {"bbox": [110, 20, 8], "bbox_tol": 0.5}, """
import cadquery as cq
bar = cq.Workplane("XY").box(100, 20, 4, centered=(False, True, False))
end = cq.Workplane("XY").circle(10).extrude(4)
lip = cq.Workplane("XY").box(3, 20, 4, centered=(False, True, False)).translate((97, 0, -4))
result = bar.union(end).union(lip)
""", 0.03)

P("F424", "display stand for a golf ball. hexagon base 40 across the flats, 6mm high, on top of it a ring 30 outside 20 inside and 6 tall, the ball sits in the ring",
  {"bbox": [46.19, 40, 12], "bbox_tol": 0.5, "holes": [{"d": 20, "count": 1}]}, """
import cadquery as cq
base = cq.Workplane("XY").polygon(6, 40 / 0.8660254).extrude(6)
ring = cq.Workplane("XY").workplane(offset=6).circle(15).circle(10).extrude(6)
result = base.union(ring)
""", 0.01)

P("F425", "depth stop collar for an 8mm drill bit. ring 18 outside, 12 long, 8 hole, plus a hole 3.3 from the side into the centre for a M4 grub screw",
  {"bbox": [18, 18, 12], "bbox_tol": 0.5, "holes": [{"d": 8, "count": 1}, {"d": 3.3, "count": 1, "tol": 0.15}]}, """
import cadquery as cq
r = cq.Workplane("XY").circle(9).circle(4).extrude(12)
r = r.cut(cq.Workplane("YZ").center(0, 6).circle(1.65).extrude(10))
result = r
""", 0.01)

P("F426", "storage block for 3d printer nozzles. 60 x 20 x 12 with 10 holes of 5mm, 8 deep, two rows of 5, 10mm between all of them",
  {"bbox": [60, 20, 12], "bbox_tol": 0.5, "holes": [{"d": 5, "count": 10, "spread": [40, 10]}]}, """
import cadquery as cq
r = cq.Workplane("XY").box(60, 20, 12, centered=(True, True, False))
pts = [(x, y) for x in (-20, -10, 0, 10, 20) for y in (-5, 5)]
r = r.cut(cq.Workplane("XY").workplane(offset=4).pushPoints(pts).circle(2.5).extrude(8))
result = r
""", 0.01)

P("F427", "front shock tower for a rc buggy, flat plate 3mm. trapezoid, 90 wide at the bottom and 50 at the top, 40 tall. a row of 5 holes 3mm, 8 apart, 6mm under the top edge, and 2 more 3mm holes at the bottom, 70 apart and 5 up from the bottom edge",
  {"bbox": [90, 40, 3], "bbox_tol": 0.3, "holes": [{"d": 3, "count": 7, "tol": 0.15}]}, """
import cadquery as cq
r = cq.Workplane("XY").polyline([(-45, 0), (45, 0), (25, 40), (-25, 40)]).close().extrude(3)
pts = [(x, 34) for x in (-16, -8, 0, 8, 16)] + [(-35, 5), (35, 5)]
r = r.cut(cq.Workplane("XY").pushPoints(pts).circle(1.5).extrude(3))
result = r
""", 0.01)

P("F428", "card guide rail for a pcb, a bar 100 long 10 wide 8 tall with a groove 1.8 wide 3 deep along the middle of the top so the board slides in",
  {"bbox": [100, 10, 8], "bbox_tol": 0.5}, """
import cadquery as cq
result = cq.Workplane("XY").box(100, 10, 8).cut(cq.Workplane("XY").box(100, 1.8, 3).translate((0, 0, 2.5)))
""", 0.01)

P("F429", "front wall for a birdhouse, board 10mm thick, 150 wide. square part 150 tall at the bottom then pointed like a roof up to 200 total. entrance hole 32mm, centre 140 from the bottom, and an 8 mm hole 25 lower for the perch stick",
  {"bbox": [150, 200, 10], "bbox_tol": 0.5, "holes": [{"d": 32, "count": 1}, {"d": 8, "count": 1}]}, """
import cadquery as cq
r = cq.Workplane("XY").polyline([(-75, 0), (75, 0), (75, 150), (0, 200), (-75, 150)]).close().extrude(10)
r = r.cut(cq.Workplane("XY").pushPoints([(0, 140)]).circle(16).extrude(10))
r = r.cut(cq.Workplane("XY").pushPoints([(0, 115)]).circle(4).extrude(10))
result = r
""", 0.01)

P("F430", "seatpost shim, 27.2 post into a 30.9 frame. a sleeve 30.9 outside and 27.2 inside, 80 long, with a slit 2mm wide down the whole length, and a lip on top 34 dia 2 thick so it dont fall in",
  {"bbox": [34, 34, 82], "bbox_tol": 0.5, "holes": [{"d": 27.2, "count": 1}]}, """
import cadquery as cq
r = cq.Workplane("XY").circle(15.45).extrude(80).union(cq.Workplane("XY").workplane(offset=80).circle(17).extrude(2))
r = r.cut(cq.Workplane("XY").circle(13.6).extrude(82))
r = r.cut(cq.Workplane("XY").box(10, 2, 82, centered=(False, True, False)).translate((12, 0, 0)))
result = r
""", 0.01)

P("F431", "a sanding block, 120 x 60 and 25 tall, with a finger groove along both long sides, half round 15mm, the groove centre 15 up from the bottom",
  {"bbox": [120, 60, 25], "bbox_tol": 0.5}, """
import cadquery as cq
r = cq.Workplane("XY").box(120, 60, 25, centered=(True, True, False))
for y in (-30, 30):
    r = r.cut(cq.Workplane("XY").cylinder(130, 7.5, direct=(1, 0, 0)).translate((0, y, 15)))
result = r
""", 0.01)

P("F432", "hub for a filament spool: tube 50 outside, 2.5 wall, 80 long. one end closed with a flange 80 dia 4 thick that has an 8mm hole in the middle",
  {"bbox": [80, 80, 84], "bbox_tol": 0.5, "holes": [{"d": 45, "count": 1}, {"d": 8, "count": 1}]}, """
import cadquery as cq
flange = cq.Workplane("XY").circle(40).circle(4).extrude(4)
tube = cq.Workplane("XY").workplane(offset=4).circle(25).circle(22.5).extrude(80)
result = flange.union(tube)
""", 0.01)

P("F433", "cleat for the rope on my sailboat. base 70 long, 18 wide, 6 high, two horns on top going out to the ends with a gap under them for the rope, about 12 high above the base, and 2 screw holes 5mm through the base 40 apart",
  {"bbox_range": [[69.5, 70.5], [17.5, 18.5], [15, 21]], "holes": [{"d": 5, "count": 2, "spread": [0, 40]}]}, """
import cadquery as cq
pts = [(-35, 0), (35, 0), (35, 6), (10, 6), (10, 12), (33, 12), (35, 15), (33, 18), (-33, 18), (-35, 15), (-33, 12),
       (-10, 12), (-10, 6), (-35, 6)]
r = cq.Workplane("XZ").polyline(pts).close().extrude(9, both=True)
r = r.cut(cq.Workplane("XY").pushPoints([(-20, 0), (20, 0)]).circle(2.5).extrude(6))
result = r
""")

P("F434", "mount plate for a sg90 servo. plate 50 x 30, 3 thick, a rectangle cutout 23 x 12.5 in the middle for the servo body, and two 2mm holes 28 apart for the servo ears, on the long centre line",
  {"bbox": [50, 30, 3], "bbox_tol": 0.3, "holes": [{"d": 2, "count": 2, "tol": 0.15, "spread": [0, 28]}]}, """
import cadquery as cq
r = cq.Workplane("XY").box(50, 30, 3).cut(cq.Workplane("XY").box(23, 12.5, 3))
r = r.faces(">Z").workplane().pushPoints([(-14, 0), (14, 0)]).hole(2)
result = r
""", 0.01)

P("F435", "clip to tie a bamboo cane to the trellis wire: two rings side by side, one 12mm inside for the cane and one 8mm inside for the wire, both 2.5mm wall and 10 tall, the rings joined together",
  {"bbox_range": [[27, 30], [16.8, 17.2], [9.8, 10.2]], "holes": [{"d": 12, "count": 1}, {"d": 8, "count": 1}]}, """
import cadquery as cq
a = cq.Workplane("XY").circle(8.5).extrude(10)
b = cq.Workplane("XY").center(14, 0).circle(6.5).extrude(10)
r = a.union(b)
r = r.cut(cq.Workplane("XY").circle(6).extrude(10)).cut(cq.Workplane("XY").center(14, 0).circle(4).extrude(10))
result = r
""", 0.04)

P("F436", "knob for a potentiometer with a 6mm D shaft, the flat is at 4.5. knob 20 dia 15 tall, shaft hole 12 deep from the bottom, and a little pointer groove on top from the centre to the edge, 1 wide 1 deep",
  {"bbox": [20, 20, 15], "bbox_tol": 0.5, "holes": [{"d": 6, "count": 1, "min_angle": 200}]}, """
import cadquery as cq
r = cq.Workplane("XY").circle(10).extrude(15)
d = cq.Workplane("XY").circle(3).extrude(12).intersect(cq.Workplane("XY").center(-0.75, 0).rect(4.5, 6).extrude(12))
r = r.cut(d).cut(cq.Workplane("XY").box(11, 1, 1, centered=(False, True, False)).translate((0, 0, 14)))
result = r
""", 0.015)

P("F437", "wall clip for a broom handle 25mm. C shape 25 inside, 4mm wall, 20 tall, with the opening 20 wide facing out, on a back plate 50 x 20 x 4 with a 4mm screw hole each side, 40 apart",
  {"bbox_range": [[49.5, 50.5], [28, 34], [19.5, 20.5]], "holes": [{"d": 25, "count": 1, "min_angle": 200}, {"d": 4, "count": 2, "spread": [0, 40]}]}, """
import cadquery as cq
plate = cq.Workplane("XY").box(50, 4, 20, centered=(True, False, False))
ring = cq.Workplane("XY").center(0, 16.5).circle(16.5).circle(12.5).extrude(20)
ring = ring.cut(cq.Workplane("XY").box(20, 30, 20, centered=(True, False, False)).translate((0, 16.5, 0)))
r = plate.union(ring)
for x in (-20, 20):
    r = r.cut(cq.Workplane("XY").cylinder(10, 2, direct=(0, 1, 0)).translate((x, 2, 10)))
result = r
""", 0.04)

P("F438", "spool holder that sits on top of the printer: base 80 x 20 x 5, and an upright at each end, 20 wide and 5 thick, 80 tall from the table, 70 between them inside. at the top of each upright a half round notch 9mm for an 8mm rod",
  {"bbox": [80, 20, 80], "bbox_tol": 0.5}, """
import cadquery as cq
base = cq.Workplane("XY").box(80, 20, 5, centered=(True, True, False))
ups = cq.Workplane("XY").pushPoints([(-37.5, 0), (37.5, 0)]).rect(5, 20).extrude(80)
notch = cq.Workplane("XY").cylinder(90, 4.5, direct=(1, 0, 0)).translate((0, 0, 80))
result = base.union(ups).cut(notch)
""", 0.01)

P("F439", "wall rack for fishing rods: board 300 long, 40 deep, 10 thick, with 5 notches in the front edge, each 20 wide and 25 deep with a round end, 60 apart",
  {"bbox": [300, 40, 10], "bbox_tol": 0.5}, """
import cadquery as cq
r = cq.Workplane("XY").box(300, 40, 10, centered=(True, False, False))
for x in (-120, -60, 0, 60, 120):
    r = r.cut(cq.Workplane("XY").center(x, 25).rect(20, 15, centered=(True, False)).extrude(10))
    r = r.cut(cq.Workplane("XY").center(x, 25).circle(10).extrude(10))
result = r
""", 0.01)

P("F440", "stand for my rc boat. two saddles 100 wide, 40 tall, 8 thick, each with a round cutout 60 dia at the top (centre on the top edge), and 2 bars 15 wide 8 tall and 200 long joining them, the saddles at the ends of the bars",
  {"bbox": [100, 200, 40], "bbox_tol": 0.5}, """
import cadquery as cq
sad = cq.Workplane("XY").box(100, 8, 40, centered=(True, False, False))
sad = sad.cut(cq.Workplane("XY").cylinder(20, 30, direct=(0, 1, 0)).translate((0, 4, 40)))
r = sad.union(sad.translate((0, 192, 0)))
bars = cq.Workplane("XY").pushPoints([(-35, 100), (35, 100)]).rect(15, 200).extrude(8)
result = r.union(bars)
""", 0.01)

P("F441", "base for a phone mount on the bike stem. plate 70 x 40, 4 thick, 4 holes 4mm in a 40 x 25 pattern, and at each short end a slot 20 long 4 wide for a strap, 5mm in from the end",
  {"bbox": [70, 40, 4], "bbox_tol": 0.3, "holes": [{"d": 4, "count": 4, "spread": [40, 25]}]}, """
import cadquery as cq
r = cq.Workplane("XY").box(70, 40, 4)
r = r.cut(cq.Workplane("XY").pushPoints([(-28, 0), (28, 0)]).rect(4, 20).extrude(2, both=True))
r = r.faces(">Z").workplane().rect(40, 25, forConstruction=True).vertices().hole(4)
result = r
""", 0.01)

P("F442", "wall shelf for the wifi router. shelf 150 x 80, 4 thick, a lip at the front edge 10 high and 3 thick, and a back plate going up 50 from the shelf, 4 thick, with 2 screw holes 5mm 100 apart",
  {"bbox_range": [[149.5, 150.5], [79.5, 80.5], [49.5, 54.5]], "holes": [{"d": 5, "count": 2, "spread": [0, 100]}]}, """
import cadquery as cq
shelf = cq.Workplane("XY").box(150, 80, 4, centered=(True, False, False))
lip = cq.Workplane("XY").box(150, 3, 10, centered=(True, False, False)).translate((0, 77, 4))
back = cq.Workplane("XY").box(150, 4, 54, centered=(True, False, False))
r = shelf.union(lip).union(back)
r = r.cut(cq.Workplane("XY").pushPoints([(-50, 2, 34), (50, 2, 34)]).cylinder(10, 2.5, direct=(0, 1, 0)))
result = r
""", 0.05)

P("F443", "holder for sd cards. block 70 x 30 x 15, six slots in the top 26 long, 2.5 wide and 10 deep, side by side along the 70, 10mm apart",
  {"bbox": [70, 30, 15], "bbox_tol": 0.5}, """
import cadquery as cq
r = cq.Workplane("XY").box(70, 30, 15, centered=(True, True, False))
r = r.cut(cq.Workplane("XY").workplane(offset=5).pushPoints([(-25 + 10 * i, 0) for i in range(6)]).rect(2.5, 26).extrude(10))
result = r
""", 0.01)

P("F444", "cap for a fence post, the post is 70x70. cap is 76 x 76 outside with 3mm walls, goes 30 down over the post, and the top is a pyramid about 15 high",
  {"bbox_range": [[75.5, 76.5], [75.5, 76.5], [42, 50]]}, """
import cadquery as cq
skirt = cq.Workplane("XY").box(76, 76, 30, centered=(True, True, False)).cut(cq.Workplane("XY").box(70, 70, 30, centered=(True, True, False)))
roof = cq.Workplane("XY").workplane(offset=30).rect(76, 76).workplane(offset=15).rect(0.5, 0.5).loft()
result = skirt.union(roof)
""")

P("F445", "pipe strap for a 32 mm pipe: half round saddle, 3 thick and 20 wide, with flat tabs 15 long on each side, each tab with a 5.5 hole",
  {"bbox": [68, 20, 19], "bbox_tol": 0.6, "holes": [{"d": 5.5, "count": 2, "tol": 0.2}]}, """
import cadquery as cq
arch = cq.Workplane("XZ").circle(19).circle(16).extrude(10, both=True)
arch = arch.intersect(cq.Workplane("XY").box(40, 20, 20, centered=(True, True, False)))
tabs = cq.Workplane("XY").pushPoints([(-25, 0), (25, 0)]).rect(18, 20).extrude(3)
r = arch.union(tabs)
r = r.cut(cq.Workplane("XY").pushPoints([(-26.5, 0), (26.5, 0)]).circle(2.75).extrude(3))
result = r
""", 0.03)

P("F446", "strap to hold the landing gear wire on my plane, strip 20 x 8, 1.5 thick, with a half round bump in the middle for a 3mm wire (channel 3.2 inside), running across the 8 width, and two 2mm screw holes 12 apart",
  {"bbox": [20, 8, 3.1], "bbox_tol": 0.3, "holes": [{"d": 2, "count": 2, "tol": 0.15, "spread": [0, 12]}]}, """
import cadquery as cq
strip = cq.Workplane("XY").box(20, 8, 1.5, centered=(True, True, False))
bump = cq.Workplane("XZ").circle(3.1).extrude(4, both=True).intersect(cq.Workplane("XY").box(10, 8, 5, centered=(True, True, False)))
r = strip.union(bump).cut(cq.Workplane("XZ").circle(1.6).extrude(5, both=True))
r = r.cut(cq.Workplane("XY").pushPoints([(-6, 0), (6, 0)]).circle(1).extrude(2))
result = r
""", 0.02)

P("F447", "rubber cap for the tip of my trekking pole. hole 12mm, 30 deep, wall 2.5, and the bottom end 5 thick and rounded like half a ball",
  {"bbox": [17, 17, 35], "bbox_tol": 0.5, "holes": [{"d": 12, "count": 1}]}, """
import cadquery as cq
body = cq.Workplane("XY").workplane(offset=8.5).circle(8.5).extrude(26.5).union(cq.Workplane("XY").sphere(8.5).translate((0, 0, 8.5)))
result = body.cut(cq.Workplane("XY").workplane(offset=5).circle(6).extrude(30))
""", 0.03)

P("F448", "panel for two toggle switches, 80 x 40 x 3, two 12mm holes 40 apart on the centre line, and 3.5 holes in the corners, 70 by 30 spacing",
  {"bbox": [80, 40, 3], "bbox_tol": 0.3, "holes": [{"d": 12, "count": 2, "spread": [0, 40]}, {"d": 3.5, "count": 4, "tol": 0.15, "spread": [70, 30]}]}, """
import cadquery as cq
r = cq.Workplane("XY").box(80, 40, 3)
r = r.faces(">Z").workplane().pushPoints([(-20, 0), (20, 0)]).hole(12)
r = r.faces(">Z").workplane().rect(70, 30, forConstruction=True).vertices().hole(3.5)
result = r
""", 0.01)

P("F449", "bumper for the garage wall so i stop hitting it with the car door. block 200 long 60 wide 20 thick, the two long edges on the front rounded 10, and 3 screw holes 5mm with a 10 dia countersink, 80 apart",
  {"bbox": [200, 60, 20], "bbox_tol": 0.5, "holes": [{"d": 5, "count": 3, "spread": [0, 160]}]}, """
import cadquery as cq
r = cq.Workplane("XY").box(200, 60, 20, centered=(True, True, False)).edges("|X and >Z").fillet(10)
r = r.faces(">Z").workplane().pushPoints([(-80, 0), (0, 0), (80, 0)]).cskHole(5, 10, 90)
result = r
""", 0.01)

P("F450", "tool strip for the garage wall, bar 300 x 25 x 12, 8 round pockets in the front for 12mm magnets, 5 deep, spaced 35 apart, and 2 holes 4mm through at the ends, 10 from the end",
  {"bbox": [300, 25, 12], "bbox_tol": 0.5, "holes": [{"d": 12, "count": 8}, {"d": 4, "count": 2, "spread": [0, 280]}]}, """
import cadquery as cq
r = cq.Workplane("XY").box(300, 25, 12, centered=(True, True, False))
r = r.cut(cq.Workplane("XY").workplane(offset=7).pushPoints([(-122.5 + 35 * i, 0) for i in range(8)]).circle(6).extrude(5))
r = r.cut(cq.Workplane("XY").pushPoints([(-140, 0), (140, 0)]).circle(2).extrude(12))
result = r
""", 0.01)

P("F451", "floor stand for my bike: a block 200 x 80 and 60 tall, with a slot across the 80 side for the tyre, 55 wide 50 deep, round bottom on the slot",
  {"bbox": [200, 80, 60], "bbox_tol": 0.5}, """
import cadquery as cq
r = cq.Workplane("XY").box(200, 80, 60, centered=(True, True, False))
r = r.cut(cq.Workplane("XY").box(55, 80, 22.5, centered=(True, True, False)).translate((0, 0, 37.5)))
r = r.cut(cq.Workplane("XY").cylinder(80, 27.5, direct=(0, 1, 0)).translate((0, 0, 37.5)))
result = r
""", 0.01)

P("F452", "body post for my rc car: 6mm round post 40 tall on a flange 12 dia 2 thick, with 5 holes 1.5 across the post for the body clips, every 5mm starting 3 from the top",
  {"bbox": [12, 12, 42], "bbox_tol": 0.5, "holes": [{"d": 1.5, "count": 5, "tol": 0.15, "spread": [0, 20]}]}, """
import cadquery as cq
r = cq.Workplane("XY").circle(6).extrude(2).union(cq.Workplane("XY").circle(3).extrude(42))
for z in (39, 34, 29, 24, 19):
    r = r.cut(cq.Workplane("XY").cylinder(10, 0.75, direct=(1, 0, 0)).translate((0, 0, z)))
result = r
""", 0.01)

P("F453", "seedling tray with 6 square cells 49 inside, 2 rows of 3, 2mm walls and bottom, 50 tall, a 6mm drain hole in the bottom of each cell",
  {"bbox": [155, 104, 50], "bbox_tol": 0.5, "holes": [{"d": 6, "count": 6}]}, """
import cadquery as cq
r = cq.Workplane("XY").box(155, 104, 50, centered=(True, True, False))
cells = [(-51 + 51 * i, -25.5 + 51 * j) for i in range(3) for j in range(2)]
r = r.cut(cq.Workplane("XY").workplane(offset=2).pushPoints(cells).rect(49, 49).extrude(48))
r = r.cut(cq.Workplane("XY").pushPoints(cells).circle(3).extrude(2))
result = r
""", 0.01)

P("F454", "clip for a cable channel on the wall, U shape, 20 wide and 12 deep inside, the walls 1.5, 30 long, with a 4mm hole in the bottom to screw it on",
  {"bbox": [23, 13.5, 30], "bbox_tol": 0.5, "holes": [{"d": 4, "count": 1}]}, """
import cadquery as cq
r = cq.Workplane("XY").box(23, 13.5, 30, centered=(True, False, False))
r = r.cut(cq.Workplane("XY").box(20, 12, 30, centered=(True, False, False)).translate((0, 1.5, 0)))
r = r.cut(cq.Workplane("XY").cylinder(10, 2, direct=(0, 1, 0)).translate((0, 0, 15)))
result = r
""", 0.01)

P("F455", "drip ring for my kayak paddle, the shaft is 30mm. a disc 70 across and 3 thick with the 30 hole, and a collar around the hole, 36 outside, going 15 up",
  {"bbox": [70, 70, 18], "bbox_tol": 0.5, "holes": [{"d": 30, "count": 1}]}, """
import cadquery as cq
r = cq.Workplane("XY").circle(35).extrude(3).union(cq.Workplane("XY").circle(18).extrude(18))
result = r.cut(cq.Workplane("XY").circle(15).extrude(18))
""", 0.015)

P("F456", "holder for router bits with 1/4 inch shank. block 100 x 40, 30 high, 10 holes 6.5 mm 20 deep in 2 rows of 5, rows 20 apart, holes 18 apart in a row, and chamfer the top front edge 5mm",
  {"bbox": [100, 40, 30], "bbox_tol": 0.5, "holes": [{"d": 6.5, "count": 10, "tol": 0.2, "spread": [72, 20]}]}, """
import cadquery as cq
r = cq.Workplane("XY").box(100, 40, 30, centered=(True, True, False)).edges("|X and >Z and <Y").chamfer(5)
pts = [(x, y) for x in (-36, -18, 0, 18, 36) for y in (-10, 10)]
r = r.cut(cq.Workplane("XY").workplane(offset=10).pushPoints(pts).circle(3.25).extrude(20))
result = r
""", 0.01)

P("F457", "wheel for my rc plane, 50 dia 15 wide, the tyre edges rounded 5, 3mm axle hole, and a recess 30 dia 4 deep in the hub on both sides",
  {"bbox": [50, 50, 15], "bbox_tol": 0.5, "holes": [{"d": 3, "count": 1, "tol": 0.15}]}, """
import cadquery as cq
r = cq.Workplane("XY").circle(25).extrude(15).edges().fillet(5)
r = r.cut(cq.Workplane("XY").circle(15).extrude(4)).cut(cq.Workplane("XY").workplane(offset=11).circle(15).extrude(4))
r = r.cut(cq.Workplane("XY").circle(1.5).extrude(15))
result = r
""", 0.02)

P("F458", "tray for a bird feeder, round 200 across, bottom 3 thick, a rim round the edge 15 tall and 3 thick, 4 drain holes 5mm about 10 in from the rim, and a 10mm hole in the middle for the pole",
  {"bbox_range": [[199.5, 200.5], [199.5, 200.5], [14.5, 18.5]], "holes": [{"d": 5, "count": 4}, {"d": 10, "count": 1}]}, """
import cadquery as cq
r = cq.Workplane("XY").circle(100).extrude(15).cut(cq.Workplane("XY").workplane(offset=3).circle(97).extrude(12))
r = r.cut(cq.Workplane("XY").polarArray(87, 45, 360, 4).circle(2.5).extrude(3))
r = r.cut(cq.Workplane("XY").circle(5).extrude(3))
result = r
""", 0.06)

P("F459", "small case for a 50 x 30 pcb: open box 56 x 36 x 20 outside, 2mm walls and bottom. an 8mm hole in one short end for the cable and a rectangle 12 x 6 in the other short end for usb, both 8 up from the bottom",
  {"bbox": [56, 36, 20], "bbox_tol": 0.5, "holes": [{"d": 8, "count": 1}]}, """
import cadquery as cq
r = cq.Workplane("XY").box(56, 36, 20, centered=(True, True, False))
r = r.cut(cq.Workplane("XY").box(52, 32, 18, centered=(True, True, False)).translate((0, 0, 2)))
r = r.cut(cq.Workplane("XY").cylinder(10, 4, direct=(1, 0, 0)).translate((-27, 0, 8)))
r = r.cut(cq.Workplane("XY").box(10, 12, 6).translate((27, 0, 8)))
result = r
""", 0.01)

P("F460", "quick release plate for my camera tripod, 60 x 40 x 8. 6.5 hole in the middle for the 1/4 inch screw with a counterbore 12 dia 4 deep from below, and all the top edges chamfered 1mm",
  {"bbox": [60, 40, 8], "bbox_tol": 0.5, "holes": [{"d": 6.5, "count": 1, "tol": 0.2}, {"d": 12, "count": 1}]}, """
import cadquery as cq
r = cq.Workplane("XY").box(60, 40, 8, centered=(True, True, False)).faces(">Z").edges().chamfer(1)
r = r.cut(cq.Workplane("XY").circle(3.25).extrude(8)).cut(cq.Workplane("XY").circle(6).extrude(4))
result = r
""", 0.01)
