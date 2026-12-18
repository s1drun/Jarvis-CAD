R("F301", "family", "toothbrush holder, a block 90 long 30 deep 25 high, three 14mm holes from the top 20 deep, 25mm apart in a row, and a small 4mm drain hole under each one through the bottom",
  '''
b = cq.Workplane("XY").box(90, 30, 25, centered=(True, True, False))
pts = [(-25, 0), (0, 0), (25, 0)]
b = b.cut(cq.Workplane("XY").workplane(offset=5).pushPoints(pts).circle(7).extrude(20))
result = b.cut(cq.Workplane("XY").pushPoints(pts).circle(2).extrude(6))
''', bbox="auto", holes=[{"d": 14, "count": 3, "spread": [0, 50]}, {"d": 4, "count": 3}], vol=0.015)

R("F302", "family", "i need a collar for 12 mm shaft. outside 24, 10 wide, and one hole for M4 set screw from the side into the bore, make that hole 3.3 so i can tap it",
  '''
c = cq.Workplane("XY").circle(12).circle(6).extrude(10)
result = c.cut(cq.Workplane("YZ").center(0, 5).circle(1.65).extrude(13))
''', bbox="auto", holes=[{"d": 12, "count": 1}, {"d": 3.3, "count": 1, "tol": 0.2}], vol=0.015)

R("F303", "family", "kitchen cabinet handle. round bar 12mm thick and 160 long, held by two round legs also 12mm, legs 128 apart centre to centre. whole handle stands 35 from the door. in the bottom of each leg a 3.3 hole 10 deep for M4 screw",
  '''
bar = cq.Workplane("YZ").circle(6).extrude(160).translate((-80, 0, 29))
pts = [(-64, 0), (64, 0)]
legs = cq.Workplane("XY").pushPoints(pts).circle(6).extrude(29)
r = bar.union(legs)
result = r.cut(cq.Workplane("XY").pushPoints(pts).circle(1.65).extrude(10))
''', bbox=[160, 12, 35], bbox_tol=0.5, holes=[{"d": 3.3, "count": 2, "tol": 0.2, "spread": [0, 128]}], vol=0.02)

R("F304", "family", "Mushroom knob for drawer. Head 35 dia, 12 thick, round the top edge with 4 radius. Stem under it 15 dia and 18 long. 4mm hole in the stem from below, 15 deep, for the screw.",
  '''
head = cq.Workplane("XY").workplane(offset=18).circle(17.5).extrude(12).edges(">Z").fillet(4)
stem = cq.Workplane("XY").circle(7.5).extrude(18.5)
result = head.union(stem).cut(cq.Workplane("XY").circle(2).extrude(15))
''', bbox=[35, 35, 30], bbox_tol=0.5, holes=[{"d": 4, "count": 1}], vol=0.015)

R("F305", "family", "soap dish 12 x 8 cm and 2 cm tall, open on top, wall 3mm and floor 3mm. holes in the floor so water goes out, 5mm, 3 rows of 5, 20mm apart each way",
  '''
b = cq.Workplane("XY").box(120, 80, 20, centered=(True, True, False))
b = b.cut(cq.Workplane("XY").box(114, 74, 17, centered=(True, True, False)).translate((0, 0, 3)))
result = b.cut(cq.Workplane("XY").rarray(20, 20, 5, 3).circle(2.5).extrude(3))
''', bbox=[120, 80, 20], holes=[{"d": 5, "count": 15, "spread": [80, 40]}], vol=0.015)

R("F306", "family", "shelf support with a lip. back plate 12 wide 15 tall 2.5 thick, at the bottom of it a ledge going forward 10mm measured from the back face, same 2.5 thickness, and on the back side a 5mm pin 8 long in the middle of the plate to go into the cabinet hole",
  '''
plate = cq.Workplane("XY").box(12, 2.5, 15, centered=(True, False, False))
ledge = cq.Workplane("XY").box(12, 10, 2.5, centered=(True, False, False))
pin = cq.Workplane("XZ").center(0, 7.5).circle(2.5).extrude(8)
result = plate.union(ledge).union(pin)
''', bbox=[12, 18, 15], bbox_tol=0.5, vol=0.03)

R("F307", "family", "pegboard hook. the board got 6mm holes, 25 between them. back plate 25 wide 40 tall 4mm, two pegs on the back 5.5 dia 6 long, one over the other 25 apart. from the front of the plate a square arm 8x8 straight out 60mm, at the middle of the plate",
  '''
back = cq.Workplane("XY").box(25, 4, 40, centered=(True, False, False))
pegs = cq.Workplane("XZ").pushPoints([(0, 7.5), (0, 32.5)]).circle(2.75).extrude(6)
arm = cq.Workplane("XY").box(8, 60, 8, centered=(True, False, False)).translate((0, 4, 16))
result = back.union(pegs).union(arm)
''', bbox=[25, 70, 40], bbox_tol=0.5, vol=0.02)

R("F308", "family", "door stop for the floor, round, 30 across at the bottom and 25 at the top, 35 tall. countersunk hole through the middle for 4mm screw, countersink 8 dia from the top",
  '''
b = cq.Workplane("XY").circle(15).workplane(offset=35).circle(12.5).loft()
result = b.faces(">Z").workplane().cskHole(4, 8, 90)
''', bbox=[30, 30, 35], holes=[{"d": 4, "count": 1}], vol=0.02)


R("F309", "family", "catch plate for my window latch: plate 50 x 18, 3mm thick, two 4mm screw holes 36 apart with countersink 8mm. in the middle a block 12 long full 18 wide and 10 high on the plate, and a slot 5 wide 6 deep from the top across the block for the latch",
  '''
plate = cq.Workplane("XY").box(50, 18, 3, centered=(True, True, False))
block = cq.Workplane("XY").box(12, 18, 10, centered=(True, True, False)).translate((0, 0, 3))
r = plate.union(block).cut(cq.Workplane("XY").box(5, 20, 6, centered=(True, True, False)).translate((0, 0, 7)))
for x in (-18, 18):
    r = r.cut(cq.Workplane("XY").center(x, 0).circle(2).extrude(3))
    r = r.cut(cq.Workplane("XY").add(cq.Solid.makeCone(2, 4, 2, cq.Vector(x, 0, 1))))
result = r
''', bbox=[50, 18, 13], holes=[{"d": 4, "count": 2, "spread": [0, 36]}], vol=0.02)

R("F310", "family", "keeper for a sliding door bolt. base plate 40 x 20, 3 thick, 2 holes 4mm 30mm apart. in the middle a bridge 14 wide (along the plate) going 17 up above the plate, full 20 deep, with a 10.5 round tunnel through it for the bolt, the tunnel centre 9 above the plate",
  '''
plate = cq.Workplane("XY").box(40, 20, 3, centered=(True, True, False))
bridge = cq.Workplane("XY").box(14, 20, 17, centered=(True, True, False)).translate((0, 0, 3))
r = plate.union(bridge)
r = r.cut(cq.Workplane("XZ").center(0, 12).circle(5.25).extrude(15, both=True))
result = r.cut(cq.Workplane("XY").pushPoints([(-15, 0), (15, 0)]).circle(2).extrude(3))
''', bbox=[40, 20, 20], holes=[{"d": 10.5, "count": 1, "tol": 0.2}, {"d": 4, "count": 2, "spread": [0, 30]}], vol=0.02)

R("F311", "family", "kitchen sink strainer: disc 80 dia and 2mm thick, a rim around the edge 3mm thick going 6 up from the disc. 4mm holes: one in the centre, 6 on a 25 circle and 12 on a 50 circle",
  '''
disc = cq.Workplane("XY").circle(40).extrude(2)
rim = cq.Workplane("XY").workplane(offset=2).circle(40).circle(37).extrude(6)
r = disc.union(rim)
h = cq.Workplane("XY").circle(2).extrude(2)
h = h.union(cq.Workplane("XY").polarArray(12.5, 0, 360, 6).circle(2).extrude(2))
h = h.union(cq.Workplane("XY").polarArray(25, 0, 360, 12).circle(2).extrude(2))
result = r.cut(h)
''', bbox=[80, 80, 8], holes=[{"d": 4, "count": 19}], vol=0.02)

R("F312", "family", "reducer for plastic pipe, 32 into one end and 25 into the other. big socket 36 outside 32.4 inside and 25 deep. small socket 29 outside, 25.4 inside, 22 deep. between them a cone part 10 long on the outside, and a 21 hole connecting the two sockets",
  '''
prof = cq.Workplane("XZ").polyline([(16.2, 0), (18, 0), (18, 25), (14.5, 35), (14.5, 57), (12.7, 57), (12.7, 35),
                                    (10.5, 35), (10.5, 25), (16.2, 25)]).close()
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
''', bbox=[36, 36, 57], holes=[{"d": 32.4, "count": 1}, {"d": 25.4, "count": 1}, {"d": 21, "count": 1}], vol=0.02)

R("F313", "family", "eccentric cam: disc 40 dia 8 thick, the 8mm shaft hole 6 mm off centre. a hub 16 dia sticking 6 out on one side around the shaft hole, and a 2.5 hole for a M3 grub screw through the hub wall into the bore",
  '''
disc = cq.Workplane("XY").center(6, 0).circle(20).extrude(8)
hub = cq.Workplane("XY").circle(8).extrude(14)
r = disc.union(hub).cut(cq.Workplane("XY").circle(4).extrude(14))
result = r.cut(cq.Workplane("YZ").center(0, 11).circle(1.25).extrude(-10))
''', bbox=[40, 40, 14], holes=[{"d": 8, "count": 1}, {"d": 2.5, "count": 1, "tol": 0.2}], vol=0.02)

R("F314", "family", "lever, 8mm thick plate. hole 10mm at one end and 6mm at the other end, 120 between the hole centres. round ends, 24 wide around the big hole, 16 wide around the small one, straight sides between",
  '''
d, r1, r2 = 120.0, 12.0, 8.0
a = math.asin((r1 - r2) / d)
n = (math.sin(a), math.cos(a))
pts = [(r1 * n[0], r1 * n[1]), (d + r2 * n[0], r2 * n[1]), (d + r2 * n[0], -r2 * n[1]), (r1 * n[0], -r1 * n[1])]
body = cq.Workplane("XY").polyline(pts).close().extrude(8)
body = body.union(cq.Workplane("XY").circle(r1).extrude(8)).union(cq.Workplane("XY").center(d, 0).circle(r2).extrude(8))
result = body.cut(cq.Workplane("XY").circle(5).extrude(8)).cut(cq.Workplane("XY").center(d, 0).circle(3).extrude(8))
''', bbox=[140, 24, 8], holes=[{"d": 10, "count": 1}, {"d": 6, "count": 1}], vol=0.02)

R("F315", "family", "flanged bushing, bore 10, body 14 outside, flange at one end 22 dia 3 thick, 20 long in total",
  '''
b = cq.Workplane("XY").circle(11).extrude(3).union(cq.Workplane("XY").circle(7).extrude(20))
result = b.cut(cq.Workplane("XY").circle(5).extrude(20))
''', bbox=[22, 22, 20], bbox_tol=0.5, holes=[{"d": 10, "count": 1}], vol=0.02)

R("F316", "family", "clevis bracket: base 40 x 30 and 5 thick with two 5.5 holes 34 apart. on top two ears, each 5 thick and 30 wide, 16mm gap between them, total height 25 from the bottom of the base. a 8mm pin hole through both ears 17 up from the bottom",
  '''
base = cq.Workplane("XY").box(40, 30, 5, centered=(True, True, False))
ears = cq.Workplane("XY").pushPoints([(-10.5, 0), (10.5, 0)]).rect(5, 30).extrude(25)
r = base.union(ears)
r = r.cut(cq.Workplane("YZ").center(0, 17).circle(4).extrude(20, both=True))
result = r.cut(cq.Workplane("XY").pushPoints([(-17, 0), (17, 0)]).circle(2.75).extrude(5))
''', bbox=[40, 30, 25], holes=[{"d": 8, "count": 1}, {"d": 5.5, "count": 2, "spread": [0, 34]}], vol=0.02)

R("F317", "family", "saddle clamp for 20mm pipe on the wall. a U shape around the pipe, 3mm thick, 15 wide, the pipe lies on the wall, and 2 flat feet left and right 12 long 3 thick with a 4.5 screw hole in each",
  '''
outer = cq.Workplane("XZ").center(0, 10).circle(13).extrude(7.5, both=True).union(
    cq.Workplane("XY").box(26, 15, 10, centered=(True, True, False)))
inner = cq.Workplane("XZ").center(0, 10).circle(10).extrude(8, both=True).union(
    cq.Workplane("XY").box(20, 16, 10, centered=(True, True, False)))
feet = cq.Workplane("XY").box(50, 15, 3, centered=(True, True, False))
outer = outer.intersect(cq.Workplane("XY").box(30, 20, 30, centered=(True, True, False)))
r = outer.union(feet).cut(inner)
result = r.cut(cq.Workplane("XY").pushPoints([(-19, 0), (19, 0)]).circle(2.25).extrude(3))
''', bbox=[50, 15, 23], holes=[{"d": 4.5, "count": 2}], vol=0.03)

R("F318", "family", "drill guide block 40x40, 30 high. three guide holes straight down through it, 4, 6 and 8 mm, in one row 12 apart, in the middle. under it a 90 degree V notch along that row, 10 deep, so it sits on round bars",
  '''
b = cq.Workplane("XY").box(40, 40, 30, centered=(True, True, False))
v = cq.Workplane("YZ").polyline([(-10, 0), (10, 0), (0, 10)]).close().extrude(25, both=True)
b = b.cut(v)
for x, d in ((-12, 4), (0, 6), (12, 8)):
    b = b.cut(cq.Workplane("XY").center(x, 0).circle(d / 2).extrude(30))
result = b
''', bbox=[40, 40, 30], holes=[{"d": 4, "count": 1}, {"d": 6, "count": 1}, {"d": 8, "count": 1}], vol=0.02)

R("F319", "family", "dowel jig for 18mm boards with 8mm dowels. block 60 long 30 wide 25 high, two 8.2 holes down through, 32 apart, their centres 9 from one long side. on that side a fence plate 5 thick the full 60 length, going 10 lower than the block",
  '''
blk = cq.Workplane("XY").box(60, 30, 25, centered=(True, False, False))
fence = cq.Workplane("XY").box(60, 5, 35, centered=(True, False, False)).translate((0, -5, -10))
r = blk.union(fence)
result = r.cut(cq.Workplane("XY").pushPoints([(-16, 9), (16, 9)]).circle(4.1).extrude(25))
''', bbox=[60, 35, 35], holes=[{"d": 8.2, "count": 2, "tol": 0.2, "spread": [0, 32]}], vol=0.02)

R("F320", "family", "a card holder for the desk: block 95 long 30 deep 22 high, front top edge chamfered 8mm, and a slot 4 wide 15 deep along the whole length for the cards, the slot 18 from the front",
  '''
b = cq.Workplane("XY").box(95, 30, 22, centered=(True, False, False))
b = b.edges("|X and <Y and >Z").chamfer(8)
result = b.cut(cq.Workplane("XY").box(100, 4, 15, centered=(True, False, False)).translate((0, 18, 7)))
''', bbox=[95, 30, 22], vol=0.02)

R("F321", "family", "headphone hanger to screw under the desk. 60 wide everything. top plate 50 deep 5 thick with 3 screw holes 4.5, a back wall 5 thick going down, 60 tall overall, and at the bottom an arm 50 forward, 5 thick, with a lip at the front end 15 high (from the bottom) so the headphones dont slide off",
  '''
top = cq.Workplane("XY").box(60, 50, 5, centered=(True, False, False)).translate((0, 0, 55))
wall = cq.Workplane("XY").box(60, 5, 60, centered=(True, False, False))
arm = cq.Workplane("XY").box(60, 50, 5, centered=(True, False, False))
lip = cq.Workplane("XY").box(60, 5, 15, centered=(True, False, False)).translate((0, 45, 0))
r = top.union(wall).union(arm).union(lip)
result = r.cut(cq.Workplane("XY").pushPoints([(-20, 30), (0, 30), (20, 30)]).circle(2.25).extrude(5).translate((0, 0, 55)))
''', bbox=[60, 50, 60], holes=[{"d": 4.5, "count": 3}], vol=0.02)

R("F322", "family", "organiser for my desk drawer, 200 x 100 and 40 high, open top. 2mm walls, 2mm floor, and 2 dividers 2mm so there are 3 same size boxes along the 200 side",
  '''
b = cq.Workplane("XY").box(200, 100, 40, centered=(True, True, False))
w = 64.0
for i in range(3):
    x = -98 + w / 2 + i * (w + 2)
    b = b.cut(cq.Workplane("XY").box(w, 96, 38, centered=(True, True, False)).translate((x, 0, 2)))
result = b
''', bbox=[200, 100, 40], vol=0.015)

R("F323", "family", "holder cup for a 25 closet rod. round plate 50 across 4 thick, 3 holes 4mm on a 38 circle for screws, and on the plate a cup 31 outside and 25.5 inside, 15 deep",
  '''
plate = cq.Workplane("XY").circle(25).extrude(4)
cup = cq.Workplane("XY").workplane(offset=4).circle(15.5).circle(12.75).extrude(15)
r = plate.union(cup)
result = r.cut(cq.Workplane("XY").polarArray(19, 90, 360, 3).circle(2).extrude(4))
''', bbox=[50, 50, 19], holes=[{"d": 4, "count": 3, "pcd": 38}, {"d": 25.5, "count": 1}], vol=0.02)

R("F324", "family", "end bracket for towel bar of 16mm. round wall disc 45 dia, 6 thick, with two 4.5 holes 30 apart (one above, one under the arm). round arm 22 thick sticking out 60 from the disc, and a 16.3 hole 12 deep going into the side of the arm, 10 from the arm's end",
  '''
disc = cq.Workplane("XZ").circle(22.5).extrude(-6)
arm = cq.Workplane("XZ").circle(11).extrude(-66)
r = disc.union(arm)
r = r.cut(cq.Workplane("XZ").pushPoints([(0, -15), (0, 15)]).circle(2.25).extrude(-6))
result = r.cut(cq.Workplane("YZ").center(56, 0).circle(8.15).extrude(-12).translate((11, 0, 0)))
''', bbox=[45, 66, 45], holes=[{"d": 16.3, "count": 1}, {"d": 4.5, "count": 2, "spread": [0, 30]}], vol=0.02)

R("F325", "family", "toilet paper holder. wall plate 70 x 50, 5mm, corners rounded 5, two holes 4.5 50 apart. from the middle a round arm 20 dia and 120 long, then a stop disc on the end 30 dia 5 thick so the roll stays on",
  '''
plate = cq.Workplane("XY").box(70, 50, 5, centered=(True, True, False)).edges("|Z").fillet(5)
arm = cq.Workplane("XY").workplane(offset=5).circle(10).extrude(120)
stop = cq.Workplane("XY").workplane(offset=125).circle(15).extrude(5)
r = plate.union(arm).union(stop)
result = r.cut(cq.Workplane("XY").pushPoints([(-25, 0), (25, 0)]).circle(2.25).extrude(5))
''', bbox=[70, 50, 130], holes=[{"d": 4.5, "count": 2, "spread": [0, 50]}], vol=0.02)

R("F326", "family", "shaker lid for spice jar, the jar neck is 45 outside. lid 49 outside, 12 high, top 2mm thick, inside 45. seven 3mm holes in the top: one centre, six around on a 20 circle",
  '''
lid = cq.Workplane("XY").circle(24.5).extrude(12)
lid = lid.cut(cq.Workplane("XY").circle(22.5).extrude(10))
h = cq.Workplane("XY").workplane(offset=10).circle(1.5).extrude(2)
h = h.union(cq.Workplane("XY").workplane(offset=10).polarArray(10, 0, 360, 6).circle(1.5).extrude(2))
result = lid.cut(h)
''', bbox=[49, 49, 12], holes=[{"d": 3, "count": 7, "tol": 0.2}, {"d": 45, "count": 1}], vol=0.02)

R("F327", "family", "flat bottle opener 100 long 30 wide 5mm thick, both ends fully rounded. a 5mm keyring hole 8mm from one end, and near the other end a opening shaped like a slot 22 long and 14 wide with round ends, its centre 25 from that end, going along the length",
  '''
b = cq.Workplane("XY").slot2D(100, 30).extrude(5)
b = b.cut(cq.Workplane("XY").center(-42, 0).circle(2.5).extrude(5))
result = b.cut(cq.Workplane("XY").center(25, 0).slot2D(22, 14).extrude(5))
''', bbox=[100, 30, 5], bbox_tol=0.3, holes=[{"d": 5, "count": 1}], vol=0.02)

R("F328", "family", "knife block, 150 long, 80 deep, 120 tall, 5 slots from the top for the knives, each 2.5 wide 30 long (front to back) and 100 deep, 25 apart",
  '''
b = cq.Workplane("XY").box(150, 80, 120, centered=(True, True, False))
result = b.cut(cq.Workplane("XY").workplane(offset=20).rarray(25, 1, 5, 1).rect(2.5, 30).extrude(100))
''', bbox=[150, 80, 120], vol=0.01)

R("F329", "family", "measuring scoop: round cup 50 outside 40 high, wall 2 and bottom 2, a flat handle 15 wide 4 thick going out 80 from the cup, flush with the top rim",
  '''
cup = cq.Workplane("XY").circle(25).extrude(40)
handle = cq.Workplane("XY").box(105, 15, 4, centered=(False, True, False)).translate((0, 0, 36))
r = cup.union(handle)
result = r.cut(cq.Workplane("XY").workplane(offset=2).circle(23).extrude(40))
''', bbox=[130, 50, 40], vol=0.02)

R("F330", "family", "egg cup. round foot 45 wide 5 thick, stem 20 dia 25 tall, and on top the cup, a cylinder 50 dia 28 high with a half ball pocket 42 dia from the top",
  '''
foot = cq.Workplane("XY").circle(22.5).extrude(5)
stem = cq.Workplane("XY").workplane(offset=5).circle(10).extrude(25)
cup = cq.Workplane("XY").workplane(offset=30).circle(25).extrude(28)
r = foot.union(stem).union(cup)
result = r.cut(cq.Workplane("XY").sphere(21).translate((0, 0, 58)))
''', bbox=[50, 50, 58], vol=0.02)

R("F331", "family", "drink coaster round 95mm, 5mm thick, a rim 3mm wide on the edge 2mm higher than the rest, and chamfer 1mm on the bottom edge",
  '''
c = cq.Workplane("XY").circle(47.5).extrude(7)
c = c.cut(cq.Workplane("XY").workplane(offset=5).circle(44.5).extrude(2))
result = c.faces("<Z").edges().chamfer(1)
''', bbox=[95, 95, 7], bbox_tol=0.3, vol=0.015)

R("F332", "family", "holder for a round magnet 20 x 5. little cylinder 26 dia 8 tall, pocket 20.2 dia 5 deep in the top, and a 4mm countersunk hole from the bottom through the middle, countersink 8",
  '''
c = cq.Workplane("XY").circle(13).extrude(8)
c = c.cut(cq.Workplane("XY").workplane(offset=3).circle(10.1).extrude(5))
c = c.cut(cq.Workplane("XY").circle(2).extrude(8))
result = c.cut(cq.Workplane("XY").add(cq.Solid.makeCone(4, 2, 2, cq.Vector(0, 0, 0))))
''', bbox=[26, 26, 8], holes=[{"d": 20.2, "count": 1, "tol": 0.2}, {"d": 4, "count": 1}], vol=0.02)

R("F333", "family", "mirror clip, mirror 4mm thick. all 15 wide. base part 15 x 15 and 6.5 thick with a 4mm hole in the middle, next to it the lip 12 long and 2 thick at the top, so there is 4.5 space under it for the mirror",
  '''
base = cq.Workplane("XY").box(15, 15, 6.5, centered=False)
lip = cq.Workplane("XY").box(12, 15, 2, centered=False).translate((15, 0, 4.5))
result = base.union(lip).cut(cq.Workplane("XY").center(7.5, 7.5).circle(2).extrude(6.5))
''', bbox=[27, 15, 6.5], bbox_tol=0.3, holes=[{"d": 4, "count": 1}], vol=0.02)

R("F334", "family", "drawer divider strip, 300 long 60 high 3mm thick, with 4 slots 3.2 wide and 30 deep from the top edge, 60 between them, centred, so another strip can cross it",
  '''
s = cq.Workplane("XY").box(300, 3, 60, centered=(True, True, False))
for x in (-90, -30, 30, 90):
    s = s.cut(cq.Workplane("XY").box(3.2, 5, 30, centered=(True, True, False)).translate((x, 0, 30)))
result = s
''', bbox=[300, 3, 60], bbox_tol=0.3, vol=0.015)

R("F335", "family", "coat rack board 400 x 80, 18 thick, 5 round pegs 20 dia 60 long sticking out of the front, 80mm apart and centred. and 2 screw holes 5mm through the board, 15 from each end",
  '''
b = cq.Workplane("XY").box(400, 80, 18, centered=(True, True, False))
b = b.union(cq.Workplane("XY").workplane(offset=18).rarray(80, 1, 5, 1).circle(10).extrude(60))
result = b.cut(cq.Workplane("XY").pushPoints([(-185, 0), (185, 0)]).circle(2.5).extrude(18))
''', bbox=[400, 80, 78], holes=[{"d": 5, "count": 2, "spread": [0, 370]}], vol=0.015)

R("F336", "family", "clip for a broom handle 25mm. a C ring 25 inside, 4 wall, 20 tall, with an 18mm opening at the front. it sits on a back plate 50 wide, 20 tall, 4 thick, with two 4mm holes 40 apart",
  '''
plate = cq.Workplane("XY").box(50, 4, 20, centered=(True, False, False))
ring = cq.Workplane("XY").center(0, 18.5).circle(16.5).circle(12.5).extrude(20)
r = plate.union(ring)
r = r.cut(cq.Workplane("XY").box(18, 20, 20, centered=(True, False, False)).translate((0, 25, 0)))
result = r.cut(cq.Workplane("XZ").pushPoints([(-20, 10), (20, 10)]).circle(2).extrude(-4))
''', bbox_range=[[49.5, 50.5], [30, 37], [19.5, 20.5]], holes=[{"d": 25, "count": 1, "min_angle": 200}, {"d": 4, "count": 2, "spread": [0, 40]}], vol=[8000, 10500])

R("F337", "family", "cap for the end of a half inch pipe, no thread. outside is a hexagon 30 across the flats, 20 tall. inside 21.5 round, 15 deep",
  '''
c = cq.Workplane("XY").polygon(6, 30 / math.cos(math.radians(30))).extrude(20)
result = c.cut(cq.Workplane("XY").circle(10.75).extrude(15))
''', bbox=[34.64, 30, 20], holes=[{"d": 21.5, "count": 1}], vol=0.02)

R("F338", "family", "tee piece for 16mm pipe, all hollow. outside 20 inside 16. the straight run 60 long and the side branch comes out 30 from the centre line",
  '''
run = cq.Workplane("YZ").circle(10).extrude(30, both=True)
br = cq.Workplane("XZ").circle(10).extrude(-30)
r = run.union(br)
r = r.cut(cq.Workplane("YZ").circle(8).extrude(30, both=True))
result = r.cut(cq.Workplane("XZ").circle(8).extrude(-30))
''', bbox=[60, 40, 20], holes=[{"d": 16, "count": 2}], vol=0.02)

R("F339", "family", "latch bar for the garden gate, flat 150 x 25 x 6. pivot hole 8mm 12 from one end, middle of the width. at the other end a notch in the bottom edge, 10 wide 12 deep, starting 20 from the end",
  '''
b = cq.Workplane("XY").box(150, 25, 6, centered=False)
b = b.cut(cq.Workplane("XY").center(12, 12.5).circle(4).extrude(6))
result = b.cut(cq.Workplane("XY").box(10, 12, 6, centered=False).translate((120, 0, 0)))
''', bbox=[150, 25, 6], bbox_tol=0.3, holes=[{"d": 8, "count": 1}], vol=0.02)

R("F340", "family", "coupler between a 8mm and a 6mm shaft. cylinder 20 dia 30 long, 8 bore 15 deep from one end, 6 bore 15 deep from the other end, and 2.5 holes for M3 grub screws from the side, one into each bore 7.5 from the ends",
  '''
c = cq.Workplane("XY").circle(10).extrude(30)
c = c.cut(cq.Workplane("XY").circle(4).extrude(15)).cut(cq.Workplane("XY").workplane(offset=15).circle(3).extrude(15))
result = c.cut(cq.Workplane("YZ").pushPoints([(0, 7.5), (0, 22.5)]).circle(1.25).extrude(11))
''', bbox=[20, 20, 30], holes=[{"d": 8, "count": 1}, {"d": 6, "count": 1}, {"d": 2.5, "count": 2, "tol": 0.2, "spread": [0, 15]}], vol=0.02)

R("F341", "family", "bell crank, 6 thick. pivot hole 8 at the corner with a round boss 22 dia, two arms at 90 degree, 50 and 35 long to their hole centres, the arms 14 wide with round ends, 5mm holes in the ends",
  '''
b = cq.Workplane("XY").circle(11).extrude(6)
b = b.union(cq.Workplane("XY").center(25, 0).rect(50, 14).extrude(6)).union(cq.Workplane("XY").center(50, 0).circle(7).extrude(6))
b = b.union(cq.Workplane("XY").center(0, 17.5).rect(14, 35).extrude(6)).union(cq.Workplane("XY").center(0, 35).circle(7).extrude(6))
b = b.cut(cq.Workplane("XY").circle(4).extrude(6))
result = b.cut(cq.Workplane("XY").pushPoints([(50, 0), (0, 35)]).circle(2.5).extrude(6))
''', bbox=[68, 53, 6], holes=[{"d": 8, "count": 1}, {"d": 5, "count": 2, "spread": [35, 50]}], vol=0.02)

R("F342", "family", "spacer block to keep two 15mm copper pipes parallel. block 60 long, 20 thick, 25 tall, two holes 15.5 through the 20mm direction, 35 apart, and a 5mm hole for a screw from the top down between them",
  '''
b = cq.Workplane("XY").box(60, 20, 25, centered=(True, True, False))
b = b.cut(cq.Workplane("XZ").pushPoints([(-17.5, 12.5), (17.5, 12.5)]).circle(7.75).extrude(10, both=True))
result = b.cut(cq.Workplane("XY").circle(2.5).extrude(25))
''', bbox=[60, 20, 25], holes=[{"d": 15.5, "count": 2, "spread": [0, 35]}, {"d": 5, "count": 1}], vol=0.02)

R("F343", "family", "sanding block. base 110 x 65 and 20 thick, on top a handle bar 80 long 25 wide 25 high in the middle, round all top edges of the handle 8mm",
  '''
base = cq.Workplane("XY").box(110, 65, 20, centered=(True, True, False))
h = cq.Workplane("XY").box(80, 25, 25, centered=(True, True, False)).edges(">Z").fillet(8).translate((0, 0, 20))
result = base.union(h)
''', bbox=[110, 65, 45], vol=0.015)

R("F344", "family", "V block for the drill press. 60 long, 50 wide, 40 high, 90 degree V groove on top along the length 15 deep, at the bottom of the V a small relief slot 3 wide 4 deep, and on both long sides a clamp slot 6 high 8 deep, 10 up from the bottom",
  '''
b = cq.Workplane("XY").box(60, 50, 40, centered=(True, True, False))
b = b.cut(cq.Workplane("YZ").polyline([(-15, 40), (15, 40), (0, 25)]).close().extrude(35, both=True))
b = b.cut(cq.Workplane("XY").box(70, 3, 4.5, centered=(True, True, False)).translate((0, 0, 21)))
for y in (-25, 25):
    b = b.cut(cq.Workplane("XY").box(70, 16, 6, centered=(True, True, False)).translate((0, y, 10)))
result = b
''', bbox=[60, 50, 40], vol=0.02)

R("F345", "family", "bench hook for sawing. board 250 x 180 x 15. one cleat on top at one end and one under the other end, both 30 wide and 20 high, the bottom one full 180 long, the top one only 160 so the saw has room at one side",
  '''
board = cq.Workplane("XY").box(250, 180, 15, centered=False).translate((0, 0, 20))
top = cq.Workplane("XY").box(30, 160, 20, centered=False).translate((0, 0, 35))
bot = cq.Workplane("XY").box(30, 180, 20, centered=False).translate((220, 0, 0))
result = board.union(top).union(bot)
''', bbox=[250, 180, 55], vol=0.01)

R("F346", "family", "handle for a file, round, about 11 cm long, fattest about 28 in the middle, thinner at both ends, back end rounded. at the front a ring like a ferrule 22 outside 10 long, and a square hole 5x5 50 deep for the tang",
  '''
prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(11, 0).lineTo(11, 10).lineTo(10, 10)
        .spline([(14, 55), (11, 100)], includeCurrent=True)
        .threePointArc((7.8, 107.8), (0, 111)).close())
h = prof.revolve(360, (0, 0, 0), (0, 1, 0))
result = h.cut(cq.Workplane("XY").rect(5, 5).extrude(50))
''', bbox_range=[[26, 30], [26, 30], [105, 115]])

R("F347", "family", "holder for my allen keys. block 100 long 20 wide 25 tall, holes from the top 20 deep for the keys 2, 2.5, 3, 4, 5, 6 and 8, each hole 0.3 bigger than the key. 12mm between the holes, centred on the block",
  '''
b = cq.Workplane("XY").box(100, 20, 25, centered=(True, True, False))
for i, d in enumerate((2, 2.5, 3, 4, 5, 6, 8)):
    b = b.cut(cq.Workplane("XY").workplane(offset=5).center(-36 + 12 * i, 0).circle((d + 0.3) / 2).extrude(20))
result = b
''', bbox=[100, 20, 25], holes=[{"d": 2.3, "count": 1, "tol": 0.15}, {"d": 2.8, "count": 1, "tol": 0.15}, {"d": 3.3, "count": 1, "tol": 0.15}, {"d": 4.3, "count": 1}, {"d": 5.3, "count": 1}, {"d": 6.3, "count": 1}, {"d": 8.3, "count": 1}], vol=0.015)

R("F348", "family", "stand for drill bits, like stairs with 3 steps, 120 wide, each step 25 deep and 20 high. on every step a row of eight 6.5 holes 15 deep, 14 apart",
  '''
b = cq.Workplane("XY").box(120, 75, 20, centered=(True, False, False))
b = b.union(cq.Workplane("XY").box(120, 50, 40, centered=(True, False, False)).translate((0, 25, 0)))
b = b.union(cq.Workplane("XY").box(120, 25, 60, centered=(True, False, False)).translate((0, 50, 0)))
for i in range(3):
    b = b.cut(cq.Workplane("XY").workplane(offset=20 * (i + 1) - 15).rarray(14, 1, 8, 1).circle(3.25).extrude(15)
              .translate((0, 12.5 + 25 * i, 0)))
result = b
''', bbox=[120, 75, 60], holes=[{"d": 6.5, "count": 24}], vol=0.015)

R("F349", "family", "label holder for drawers. back plate 60 x 30 2mm thick, with rails 4 wide 3 high on the bottom edge and both short sides, the top 1mm of each rail reaches 1.5 more inward as a lip so the card stays in. two 3mm holes in the plate 46 apart",
  '''
b = cq.Workplane("XY").box(60, 30, 2, centered=(True, True, False))
rails = (cq.Workplane("XY").box(60, 4, 3, centered=(True, False, False)).translate((0, -15, 2))
         .union(cq.Workplane("XY").box(4, 30, 3, centered=(False, True, False)).translate((26, 0, 2)))
         .union(cq.Workplane("XY").box(4, 30, 3, centered=(False, True, False)).translate((-30, 0, 2))))
lips = (cq.Workplane("XY").box(60, 5.5, 1, centered=(True, False, False)).translate((0, -15, 4))
        .union(cq.Workplane("XY").box(5.5, 30, 1, centered=(False, True, False)).translate((24.5, 0, 4)))
        .union(cq.Workplane("XY").box(5.5, 30, 1, centered=(False, True, False)).translate((-30, 0, 4))))
r = b.union(rails).union(lips)
result = r.cut(cq.Workplane("XY").pushPoints([(-23, 0), (23, 0)]).circle(1.5).extrude(2))
''', bbox=[60, 30, 5], bbox_tol=0.3, holes=[{"d": 3, "count": 2, "tol": 0.2, "spread": [0, 46]}], vol=0.02)

R("F350", "family", "flat L corner plate for furniture, two legs 80 long (outside) and 20 wide, 2.5 thick, 6 countersunk holes for 4mm screws, three along each leg",
  '''
p = cq.Workplane("XY").polyline([(0, 0), (80, 0), (80, 20), (20, 20), (20, 80), (0, 80)]).close().extrude(2.5)
pts = [(35, 10), (55, 10), (72, 10), (10, 35), (10, 55), (10, 72)]
for x, y in pts:
    p = p.cut(cq.Workplane("XY").center(x, y).circle(2).extrude(2.5))
    p = p.cut(cq.Workplane("XY").add(cq.Solid.makeCone(2, 4, 2, cq.Vector(x, y, 0.5))))
result = p
''', bbox=[80, 80, 2.5], bbox_tol=0.3, holes=[{"d": 4, "count": 6}], vol=[6100, 6900])

R("F351", "family", "rose for door handle. round 52 dia 8 thick, top edge rounded 3. 8mm square hole through the middle for the spindle, a 18 dia recess 2 deep on the back, and 2 screw holes 3.5 on a 38 circle",
  '''
r = cq.Workplane("XY").circle(26).extrude(8).edges(">Z").fillet(3)
r = r.cut(cq.Workplane("XY").rect(8, 8).extrude(8)).cut(cq.Workplane("XY").circle(9).extrude(2))
result = r.cut(cq.Workplane("XY").pushPoints([(-19, 0), (19, 0)]).circle(1.75).extrude(8))
''', bbox=[52, 52, 8], holes=[{"d": 3.5, "count": 2, "tol": 0.2, "pcd": 38}], vol=0.02)

R("F352", "family", "circle cutting jig for the router. strip 300 long 60 wide 6 thick, one end round (full width), a 30 hole for the bit in the centre of that round end. then 23 small 3mm pin holes in a line along the middle, every 10mm, the first one 30 from the big hole",
  '''
s = cq.Workplane("XY").rect(270, 60).extrude(6).translate((135, 0, 0)).union(cq.Workplane("XY").circle(30).extrude(6))
s = s.cut(cq.Workplane("XY").circle(15).extrude(6))
result = s.cut(cq.Workplane("XY").pushPoints([(30 + 10 * i, 0) for i in range(23)]).circle(1.5).extrude(6))
''', bbox=[300, 60, 6], bbox_tol=0.3, holes=[{"d": 30, "count": 1}, {"d": 3, "count": 23, "tol": 0.2, "spread": [0, 220]}], vol=0.02)

R("F353", "family", "small try square for marking wood. the stock is 60 long, 20 wide and 12 thick. the blade 100 long (from the back of the stock) 20 wide 3 thick, at 90 degree to the stock, at one end of it, in the middle of the stock thickness",
  '''
stock = cq.Workplane("XY").box(20, 60, 12, centered=False)
blade = cq.Workplane("XY").box(100, 20, 3, centered=False).translate((0, 0, 4.5))
result = stock.union(blade)
''', bbox=[100, 60, 12], bbox_tol=0.3, vol=0.015)

R("F354", "family", "window stay pin bracket: plate 50 x 20, 3mm, with a round pin 8 dia standing 15 high in the middle and two 4mm holes 34 apart",
  '''
p = cq.Workplane("XY").box(50, 20, 3, centered=(True, True, False))
p = p.union(cq.Workplane("XY").workplane(offset=3).circle(4).extrude(15))
result = p.cut(cq.Workplane("XY").pushPoints([(-17, 0), (17, 0)]).circle(2).extrude(3))
''', bbox=[50, 20, 18], holes=[{"d": 4, "count": 2, "spread": [0, 34]}], vol=0.02)

R("F355", "family", "body for a magnetic cabinet catch. block 40 x 15 x 12. on the 40x12 front two pockets 10mm 5 deep for the magnets, 22 apart, and a 4mm screw hole through from top to bottom in the middle",
  '''
b = cq.Workplane("XY").box(40, 15, 12, centered=(True, False, False))
b = b.cut(cq.Workplane("XZ").pushPoints([(-11, 6), (11, 6)]).circle(5).extrude(-5))
result = b.cut(cq.Workplane("XY").center(0, 7.5).circle(2).extrude(12))
''', bbox=[40, 15, 12], holes=[{"d": 10, "count": 2, "spread": [0, 22]}, {"d": 4, "count": 1}], vol=0.02)

R("F356", "family", "foot cap for chair leg (leg 22 round). cup 28 outside, 22.3 inside, total 20 tall, the bottom 4 thick and the outside bottom edge rounded 2",
  '''
c = cq.Workplane("XY").circle(14).extrude(20).faces("<Z").edges().fillet(2)
result = c.cut(cq.Workplane("XY").workplane(offset=4).circle(11.15).extrude(16))
''', bbox=[28, 28, 20], holes=[{"d": 22.3, "count": 1}], vol=0.02)

R("F357", "family", "bed riser, square, 100x100 at the floor going to 80x80 at the top, 8cm tall, with a round pocket 55 across and 20 deep in the top for the bed leg",
  '''
b = cq.Workplane("XY").rect(100, 100).workplane(offset=80).rect(80, 80).loft()
result = b.cut(cq.Workplane("XY").workplane(offset=60).circle(27.5).extrude(20))
''', bbox=[100, 100, 80], holes=[{"d": 55, "count": 1}], vol=0.015)

R("F358", "family", "clamp for a 6mm glass shelf in the bathroom: block 30 wide, 40 tall, 25 deep, a slot 6.5 wide 18 deep into the front at half height for the glass, and two 4.5 holes front to back for the screws, 24 apart one above other",
  '''
b = cq.Workplane("XY").box(30, 25, 40, centered=(True, False, False))
b = b.cut(cq.Workplane("XY").box(32, 18, 6.5, centered=(True, False, True)).translate((0, 7, 20)))
result = b.cut(cq.Workplane("XZ").pushPoints([(0, 8), (0, 32)]).circle(2.25).extrude(-25))
''', bbox=[30, 25, 40], holes=[{"d": 4.5, "count": 2, "spread": [0, 24]}], vol=0.02)

R("F359", "family", "bath plug, 40 at the top 36 at the bottom, 15 high. on top a handle loop 20 wide 4 thick, 16 high with a round top, and a 10mm hole in the loop to pull it",
  '''
plug = cq.Workplane("XY").circle(18).workplane(offset=15).circle(20).loft()
loop = cq.Workplane("XZ").center(0, 18).rect(20, 6).extrude(2, both=True)
loop = loop.union(cq.Workplane("XZ").center(0, 21).circle(10).extrude(2, both=True))
loop = loop.intersect(cq.Workplane("XY").box(30, 10, 16, centered=(True, True, False)).translate((0, 0, 15)))
r = plug.union(loop)
result = r.cut(cq.Workplane("XZ").center(0, 21).circle(5).extrude(5, both=True))
''', bbox=[40, 40, 31], holes=[{"d": 10, "count": 1}], vol=0.02)

R("F360", "family", "blank cover for a electrical box, 80 x 80, 8 deep, open at the back, 2mm walls and 2mm face. two 3.5 screw holes in the face 60 apart, with round bosses 7 dia behind them going down to the back edge",
  '''
b = cq.Workplane("XY").box(80, 80, 8, centered=(True, True, False))
b = b.cut(cq.Workplane("XY").box(76, 76, 6, centered=(True, True, False)))
b = b.union(cq.Workplane("XY").pushPoints([(-30, 0), (30, 0)]).circle(3.5).extrude(7))
result = b.cut(cq.Workplane("XY").pushPoints([(-30, 0), (30, 0)]).circle(1.75).extrude(8))
''', bbox=[80, 80, 8], holes=[{"d": 3.5, "count": 2, "tol": 0.2, "spread": [0, 60]}], vol=0.02)
