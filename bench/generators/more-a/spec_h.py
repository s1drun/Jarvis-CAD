R("H301", "hard", "pen cup, hexagon 70 across the corners, 100 tall, twisted 60 degree from bottom to top. hollow with 3mm walls and 4mm floor, open on top",
  '''
c30 = math.cos(math.radians(30))
outer = cq.Workplane("XY").polygon(6, 70).twistExtrude(100, 60)
inner = (cq.Workplane("XY").workplane(offset=4).transformed(rotate=(0, 0, 2.4))
         .polygon(6, 70 - 2 * 3 / c30).twistExtrude(96.5, 57.9))
result = outer.cut(inner)
''', bbox_range=[[62, 70.5], [62, 70.5], [99.5, 100.5]], vol=[64000, 76000])

R("H302", "hard", "flower vase, round, 18 cm tall. 70 across at the bottom, a belly about 100 wide around 6cm up, then it gets narrow to about 50 at the neck and opens again to 60 at the top. wall 2.5, bottom 4 thick, open top",
  '''
outer = [(50, 60), (34, 120), (25, 150), (30, 180)]
inner = [(27.5, 180), (22.5, 150), (31.5, 120), (47.5, 60), (32.5, 4)]
prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(35, 0).spline(outer, includeCurrent=True)
        .lineTo(27.5, 180).spline(inner[1:], includeCurrent=True).lineTo(0, 4).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
''', bbox_range=[[94, 106], [94, 106], [179, 181]], vol=[60000, 160000])

R("H303", "hard", "base for a table lamp, shaped like a bell: 150 across at the bottom, curving up to 40 dia at the top, 12 cm high, solid, with a 10mm hole down the centre for the cable",
  '''
prof = (cq.Workplane("XZ").moveTo(5, 0).lineTo(75, 0).lineTo(75, 6)
        .spline([(50, 20), (28, 55), (20, 120)], includeCurrent=True).lineTo(5, 120).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
''', bbox_range=[[149, 151], [149, 151], [119, 121]], holes=[{"d": 10, "count": 1}], vol=[200000, 700000])

R("H304", "hard", "corkscrew: a spiral of 3mm wire, spiral 14 across outside, 5 turns with 12mm pitch, on top a 4mm straight shaft 40 long in the centre, and a T handle on top 80 long 15 dia",
  '''
helix = cq.Wire.makeHelix(12, 60, 5.5)
coil = cq.Workplane("XZ").center(5.5, 0).circle(1.5).sweep(cq.Workplane("XY").add(helix), isFrenet=True)
bridge = cq.Workplane("YZ").center(0, 60).circle(2).extrude(5.5).union(cq.Workplane("XY").sphere(2.2).translate((5.5, 0, 60)))
shaft = cq.Workplane("XY").workplane(offset=58.5).circle(2).extrude(41.5 + 7.5)
handle = cq.Workplane("YZ").center(0, 107.5).circle(7.5).extrude(40, both=True)
result = coil.union(bridge).union(shaft).union(handle)
''', bbox_range=[[79, 81], [14, 16], [105, 118]], vol=[9000, 20000])

R("H305", "hard", "handle for a bucket, 6mm round wire bent in a half circle 160 wide measured to the wire centre, and at both bottom ends a straight piece 15 long going outwards",
  '''
path = cq.Workplane("XZ").moveTo(-95, 0).lineTo(-80, 0).threePointArc((0, 80), (80, 0)).lineTo(95, 0)
prof = cq.Workplane(cq.Plane(origin=(-95, 0, 0), xDir=(0, 1, 0), normal=(1, 0, 0))).circle(3)
result = prof.sweep(path, transition="round")
''', bbox=[190, 86, 6], bbox_tol=1.0, vol=0.04)

R("H306", "hard", "towel ring for the bathroom. wall disc 50 dia 8 thick, a square post 20 x 20 coming 30 out of the disc, and a ring of 10mm round bar, 150 outside, hanging under the end of the post, parallel to the wall, the bar going through the post",
  '''
disc = cq.Workplane("XZ").circle(25).extrude(-8)
post = cq.Workplane("XY").box(20, 30, 20).translate((0, 23, 0))
ring = cq.Workplane("XY").add(cq.Solid.makeTorus(70, 5, cq.Vector(0, 33, -65), cq.Vector(0, 1, 0)))
result = disc.union(post).union(ring)
''', bbox_range=[[149, 151], [37, 40], [164, 167]], vol=0.04)

R("H307", "hard", "U bend for under the sink. pipe 40 outside, 3mm wall, the U goes round with 50 radius to the centre line and both legs go 80 straight up from the bend, open at both ends",
  '''
path = cq.Workplane("XZ").moveTo(-50, 80).lineTo(-50, 0).threePointArc((0, -50), (50, 0)).lineTo(50, 80)
prof = cq.Workplane(cq.Plane(origin=(-50, 0, 80), xDir=(1, 0, 0), normal=(0, 0, -1))).circle(20).circle(17)
result = prof.sweep(path)
''', bbox=[140, 40, 150], bbox_tol=1.0, vol=0.03)

R("H308", "hard", "shower arm, tube 20 outside 15 inside. 200 straight out of the wall, then a 45 degree bend down with 40 bend radius, then 60 more straight. hollow and open both ends",
  '''
a = math.radians(45)
cx, cz = 200, -40
ex, ez = cx + 40 * math.sin(a), cz + 40 * math.cos(a)
mx, mz = cx + 40 * math.sin(a / 2), cz + 40 * math.cos(a / 2)
fx, fz = ex + 60 * math.cos(a), ez - 60 * math.sin(a)
path = cq.Workplane("XZ").moveTo(0, 0).lineTo(200, 0).threePointArc((mx, mz), (ex, ez)).lineTo(fx, fz)
prof = cq.Workplane("YZ").circle(10).circle(7.5)
result = prof.sweep(path)
''', bbox_range=[[274, 281], [19.5, 20.5], [67, 74]], vol=0.03)

R("H309", "hard", "door lever handle. a round hub 22 dia sticking 40 out from the door with an 8mm square hole 15 deep from the door side. from the end of the hub a lever about 12 cm long goes sideways, oval section 20 high and 12 thick, and its end curves back toward the door",
  '''
hub = cq.Workplane("XZ").circle(11).extrude(-40)
hub = hub.cut(cq.Workplane("XZ").rect(8, 8).extrude(-15))
path = cq.Workplane("XY").moveTo(0, 34).lineTo(95, 34).threePointArc((95 + 20 * math.sin(math.pi / 4), 14 + 20 * math.cos(math.pi / 4)), (115, 14))
prof = cq.Workplane(cq.Plane(origin=(0, 34, 0), xDir=(0, 1, 0), normal=(1, 0, 0))).ellipse(6, 10)
lever = prof.sweep(path)
result = hub.union(lever)
''', bbox_range=[[115, 135], [38, 50], [19.5, 23]], vol=[25000, 45000])

R("H310", "hard", "door knob: neck 20 dia 25 long coming from the door, then the knob itself round and a bit flat, 55 across and 35 long, 8mm square hole 30 deep from the neck end",
  '''
prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(10, 0).lineTo(10, 25)
        .spline([(24, 32), (27.5, 42), (22, 55), (0, 60)], includeCurrent=True).close())
k = prof.revolve(360, (0, 0, 0), (0, 1, 0))
result = k.cut(cq.Workplane("XY").rect(8, 8).extrude(30))
''', bbox_range=[[54, 56.5], [54, 56.5], [58, 62]], vol=[45000, 90000])

R("H311", "hard", "shower head: round face 100 dia, the back is a dome going to a 22 dia pipe socket 20 long. hollow 2mm wall. 19 holes of 2mm in the face (1 centre, 6 on 30, 12 on 60 circle)",
  '''
outer = (cq.Workplane("XZ").moveTo(0, 0).lineTo(50, 0).lineTo(50, 5)
         .spline([(30, 25), (11, 40)], includeCurrent=True).lineTo(11, 60).lineTo(0, 60).close())
inner = (cq.Workplane("XZ").moveTo(0, 2).lineTo(48, 2).lineTo(48, 5)
         .spline([(28.5, 24), (9, 38)], includeCurrent=True).lineTo(9, 61).lineTo(0, 61).close())
body = outer.revolve(360, (0, 0, 0), (0, 1, 0)).cut(inner.revolve(360, (0, 0, 0), (0, 1, 0)))
h = cq.Workplane("XY").circle(1).extrude(2)
h = h.union(cq.Workplane("XY").polarArray(15, 0, 360, 6).circle(1).extrude(2))
h = h.union(cq.Workplane("XY").polarArray(30, 0, 360, 12).circle(1).extrude(2))
result = body.cut(h)
''', bbox_range=[[99, 101], [99, 101], [55, 70]], holes=[{"d": 2, "count": 19, "tol": 0.2}], vol=[15000, 45000])

R("H312", "hard", "jam jar 70 dia, 102 tall in total. the body is straight up to 80, then a rounded shoulder radius 10 going in to the neck 56 outside, neck 12 tall. wall 2mm all over and 3mm bottom, open at the top",
  '''
prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(35, 0).lineTo(35, 80).threePointArc((35 - 10 + 10 * math.cos(math.pi / 4), 80 + 10 * math.sin(math.pi / 4)), (25, 90))
        .lineTo(28, 90).lineTo(28, 102).lineTo(26, 102).lineTo(26, 92).lineTo(25, 92)
        .threePointArc((25 + 8 * math.cos(math.pi / 4), 80 + 8 * math.sin(math.pi / 4)), (33, 80)).lineTo(33, 3).lineTo(0, 3).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
''', bbox=[70, 70, 102], bbox_tol=0.5, vol=0.04)

R("H313", "hard", "rolling pin. the middle 50 thick and 25 cm long, the ends curve down into handles 25 dia, each handle about 8cm long with a rounded end",
  '''
prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(25, 0).lineTo(25, 125)
        .spline([(16, 138), (12.5, 150)], includeCurrent=True).lineTo(12.5, 195).threePointArc((8.84, 203.84), (0, 207.5)).close())
half = prof.revolve(360, (0, 0, 0), (0, 1, 0))
result = half.union(half.mirror("XY"))
''', bbox_range=[[49.5, 50.5], [49.5, 50.5], [395, 430]], vol=[540000, 640000])

R("H314", "hard", "candle holder for one candle, turned look. round foot 80 dia, a stem that goes in and out with two beads, about 15 cm tall total, top cup 40 dia with a 22 hole 20 deep for the candle",
  '''
pts = [(40, 0), (40, 6), (30, 10), (14, 18), (11, 40), (17, 48), (11, 56), (9, 90), (16, 100), (10, 110), (12, 128), (20, 135), (20, 150)]
prof = cq.Workplane("XZ").moveTo(0, 0).lineTo(40, 0).lineTo(40, 6).spline(pts[2:-1], includeCurrent=True).lineTo(20, 150).lineTo(0, 150).close()
c = prof.revolve(360, (0, 0, 0), (0, 1, 0))
result = c.cut(cq.Workplane("XY").workplane(offset=130).circle(11).extrude(20))
''', bbox_range=[[79, 81], [79, 81], [140, 160]], holes=[{"d": 22, "count": 1}], vol=[60000, 180000])

R("H315", "hard", "a goblet: round foot 70 dia 4 thick, thin stem 10 dia about 60 tall, a bowl on top like half an egg, 80 across at the top, 70 deep, 2.5 wall, open at the top",
  '''
prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(35, 0).lineTo(35, 2).spline([(12, 5), (5, 12)], includeCurrent=True)
        .lineTo(5, 62).spline([(28, 85), (40, 134)], includeCurrent=True).lineTo(37.5, 134)
        .spline([(25.5, 86), (0, 66.5)], includeCurrent=True).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
''', bbox_range=[[78, 84], [78, 84], [125, 140]], vol=[25000, 80000])

R("H316", "hard", "nozzle for a garden hose tap... no, for a kitchen tap: 24 dia at the back with a 20 hole 15 deep, then the outside curves in to 12 dia at the front, 60 long total, inside goes from the 20 down to a 4mm hole at the tip",
  '''
outer = cq.Workplane("XZ").moveTo(0, 0).lineTo(12, 0).lineTo(12, 18).spline([(9, 40), (6, 60)], includeCurrent=True).lineTo(0, 60).close()
body = outer.revolve(360, (0, 0, 0), (0, 1, 0))
bore = cq.Workplane("XZ").moveTo(0, -1).lineTo(10, -1).lineTo(10, 15).lineTo(2, 45).lineTo(2, 61).lineTo(0, 61).close()
result = body.cut(bore.revolve(360, (0, 0, 0), (0, 1, 0)))
''', bbox_range=[[23.5, 24.5], [23.5, 24.5], [59.5, 60.5]], holes=[{"d": 20, "count": 1}, {"d": 4, "count": 1}], vol=[8000, 20000])

R("H317", "hard", "lemon squeezer cone: a round dish 120 dia with 10mm rim going up, 3 mm floor, and in the middle a cone 60 at the base 50 high, with 8 ribs on the cone, each rib 3 wide sticking out 3",
  '''
dish = cq.Workplane("XY").circle(60).extrude(13).cut(cq.Workplane("XY").workplane(offset=3).circle(57).extrude(10))
cone = cq.Workplane("XY").add(cq.Solid.makeCone(30, 1, 50, cq.Vector(0, 0, 3)))
rib = cq.Workplane("XZ").polyline([(0, 3), (33, 3), (4, 53), (0, 53)]).close().extrude(1.5, both=True)
ribs = rib
for i in range(1, 8):
    ribs = ribs.union(rib.rotate((0, 0, 0), (0, 0, 1), 45 * i))
result = dish.union(cone).union(ribs)
''', bbox_range=[[119.5, 120.5], [119.5, 120.5], [52, 54]], vol=[70000, 110000])

R("H318", "hard", "toilet brush holder: round, 100 at the bottom, curves out to about 110 around 80 up and back in to 90 at the top, 18 cm tall. 3mm wall, 5mm bottom, open top",
  '''
o = [(55, 80), (50, 140), (45, 180)]
i = [(42, 180), (47, 140), (52, 80), (47, 5)]
prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(50, 0).spline(o, includeCurrent=True).lineTo(42, 180)
        .spline(i[1:], includeCurrent=True).lineTo(0, 5).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
''', bbox_range=[[105, 116], [105, 116], [179, 181]], vol=[150000, 260000])

R("H319", "hard", "soup ladle: bowl is half a sphere 80 outside, 2.5 wall, open on top, and a flat handle 20 wide 4 thick, 250 long, coming from the rim and going up at about 60 degree, ending with a hole 8mm for hanging",
  '''
bowl = cq.Workplane("XY").sphere(40).cut(cq.Workplane("XY").sphere(37.5))
bowl = bowl.cut(cq.Workplane("XY").box(100, 100, 50, centered=(True, True, False)))
h = cq.Workplane("XY").box(250, 20, 4, centered=(False, True, True))
h = h.cut(cq.Workplane("XY").center(240, 0).circle(4).extrude(5, both=True))
h = h.rotate((0, 0, 0), (0, 1, 0), -60).translate((37, 0, -2))
result = bowl.union(h)
''', bbox_range=[[185, 215], [79, 81], [240, 270]], holes=[{"d": 8, "count": 1}], vol=[40000, 75000])

R("H320", "hard", "kitchen spatula: handle 150 long, oval 20 x 12. blade 100 long that gets wider from 20 at the handle to 60 at the end, and thinner from 4mm to 1.5mm at the end, flat, total 250 long",
  '''
handle = cq.Workplane("YZ").ellipse(10, 6).extrude(150)
blade = cq.Workplane("YZ").workplane(offset=149).rect(20, 4).workplane(offset=101).rect(60, 1.5).loft()
result = handle.union(blade)
''', bbox_range=[[249.5, 250.5], [59.5, 60.5], [11.5, 12.5]], vol=[33000, 40000])

R("H321", "hard", "D handle for a drawer: two round feet 14 dia 6 high with M4 holes (3.3) 10 deep, 96 apart, and the grip a bar with oval section 14 x 9 going in a smooth half oval arch between them, about 30 high",
  '''
feet = cq.Workplane("XY").pushPoints([(-48, 0), (48, 0)]).circle(7).extrude(6)
path = cq.Workplane("XZ").moveTo(-48, 4).spline([(-35, 24), (0, 30), (35, 24), (48, 4)], includeCurrent=True,
                                                  tangents=[(0, 1), (0, -1)])
prof = cq.Workplane(cq.Plane(origin=(-48, 0, 4), xDir=(1, 0, 0), normal=(0, 0, 1))).ellipse(4.5, 7)
grip = prof.sweep(path)
r = feet.union(grip)
result = r.cut(cq.Workplane("XY").pushPoints([(-48, 0), (48, 0)]).circle(1.65).extrude(10))
''', bbox_range=[[105, 112], [13.5, 15], [28, 40]], holes=[{"d": 3.3, "count": 2, "tol": 0.2, "spread": [0, 96]}])

R("H322", "hard", "hopper for a feeder, square 200 x 200 at the top going down to a 50 x 50 square at the bottom, 150 tall, 2mm wall, open both ends",
  '''
outer = cq.Workplane("XY").rect(50, 50).workplane(offset=150).rect(200, 200).loft()
k = 2 / math.cos(math.atan(75 / 150))
inner = cq.Workplane("XY").workplane(offset=-1).rect(50 - 2 * k - 0.5 * 2 * 75 / 150, 50 - 2 * k - 0.5 * 2 * 75 / 150).workplane(offset=152).rect(200 - 2 * k + 0.5 * 2 * 75 / 150, 200 - 2 * k + 0.5 * 2 * 75 / 150).loft()
result = outer.cut(inner)
''', bbox=[200, 200, 150], bbox_tol=0.6, vol=0.05)

R("H323", "hard", "dust pan: 250 wide, 200 deep, the back wall 80 high going down to 0 at the front edge (the sides slope), floor and walls 2.5mm, open at the front, and a handle 120 long 25 x 15 sticking out back from the middle of the back wall at the top",
  '''
body = cq.Workplane("YZ").polyline([(0, 0), (200, 0), (200, 80), (0, 2.5)]).close().extrude(125, both=True)
cav = cq.Workplane("YZ").polyline([(-1, 2.5), (197.5, 2.5), (197.5, 90), (-1, 90)]).close().extrude(122.5, both=True)
pan = body.cut(cav)
handle = cq.Workplane("XY").box(25, 120, 15, centered=(True, False, False)).translate((0, 197.5, 65))
result = pan.union(handle)
''', bbox_range=[[249.5, 250.5], [315, 320], [79.5, 80.5]], vol=[180000, 320000])

R("H324", "hard", "tray with slanted sides: top 300 x 200, bottom 260 x 160, 40 high, walls and floor 2.5, outside corners rounded about 10, open on top",
  '''
s1 = cq.Sketch().rect(260, 160).vertices().fillet(10)
s2 = cq.Sketch().rect(300, 200).vertices().fillet(10).moved(cq.Location(cq.Vector(0, 0, 40)))
outer = cq.Workplane("XY").placeSketch(s1, s2).loft()
result = outer.faces(">Z").shell(-2.5)
''', bbox_range=[[299.5, 300.5], [199.5, 200.5], [39.5, 40.5]], vol=[180000, 215000])

R("H325", "hard", "model of a spiral staircase: centre pole 20 dia 200 tall, 12 steps, each step 60 long from the pole centre, 25 wide and 5 thick, each one 15 higher and turned 30 degree from the last, first step on the floor",
  '''
pole = cq.Workplane("XY").circle(10).extrude(200)
for i in range(12):
    step = cq.Workplane("XY").box(60, 25, 5, centered=(False, True, False)).translate((0, 0, 15 * i)).rotate((0, 0, 0), (0, 0, 1), 30 * i)
    pole = pole.union(step)
result = pole
''', bbox_range=[[115, 121], [115, 121], [199.5, 200.5]], vol=0.03)

R("H326", "hard", "a big wood screw for a model, 8mm core, 60 long thread with a sharp triangle thread 2mm deep and 4mm pitch going around it, flat round head 16 dia 4 thick on top, pointed tip not needed",
  '''
core = cq.Workplane("XY").circle(4).extrude(64)
helix = cq.Wire.makeHelix(4, 56, 3.9)
tri = cq.Workplane("XZ").polyline([(3.9, -1.6), (6, 0), (3.9, 1.6)]).close()
thread = tri.sweep(cq.Workplane("XY").add(helix), isFrenet=True).translate((0, 0, 2))
head = cq.Workplane("XY").workplane(offset=60).circle(8).extrude(4)
result = core.union(thread).union(head)
''', bbox_range=[[15.5, 16.5], [15.5, 16.5], [63, 66]], vol=[3500, 6500])

R("H327", "hard", "spiral cable wrap: a flat band 8 wide 1.5 thick going around like a spring, 12 inside diameter, 10 turns, 15 pitch",
  '''
helix = cq.Wire.makeHelix(15, 150, 6.75)
prof = cq.Workplane("XZ").center(6.75, 0).rect(1.5, 8)
result = prof.sweep(cq.Workplane("XY").add(helix), isFrenet=True)
''', bbox_range=[[14.5, 15.5], [14.5, 15.5], [155, 160]], vol=[5000, 7500])

R("H328", "hard", "candle holder, a triangle prism, sides 60, 80 tall, twisted 120 degree from bottom to top, a 22 hole 15 deep on top for a tea light candle... no for a stick candle",
  '''
t = cq.Workplane("XY").polygon(3, 2 * 60 / math.sqrt(3)).twistExtrude(80, 120)
result = t.cut(cq.Workplane("XY").workplane(offset=65).circle(11).extrude(15))
''', bbox_range=[[55, 70], [55, 70], [79.5, 80.5]], holes=[{"d": 22, "count": 1}], vol=[115000, 122000])

R("H329", "hard", "vase in a star shape, 8 points, outer points on a 90 circle and the inner corners on a 60 circle, 150 tall, twisted 45 degrees, with a round hole 40 dia 140 deep in the top for flowers",
  '''
pts = []
for i in range(16):
    r = 45 if i % 2 == 0 else 30
    a = math.pi * i / 8
    pts.append((r * math.cos(a), r * math.sin(a)))
s = cq.Workplane("XY").polyline(pts).close().twistExtrude(150, 45)
result = s.cut(cq.Workplane("XY").workplane(offset=10).circle(20).extrude(140))
''', bbox_range=[[83, 90.5], [83, 90.5], [149.5, 150.5]], holes=[{"d": 40, "count": 1}], vol=[400000, 560000])

R("H330", "hard", "hammer handle, 300 long, oval all along, 30 x 22 at the bottom end, thinner in the middle 26 x 18, and 32 x 24 at the top end, smooth",
  '''
result = (cq.Workplane("XY").ellipse(15, 11).workplane(offset=150).ellipse(13, 9).workplane(offset=150).ellipse(16, 12)
          .loft(ruled=False))
''', bbox_range=[[31.5, 34], [23.5, 26], [299.5, 300.5]], vol=[95000, 160000])

R("H331", "hard", "screwdriver handle 100 long, 30 dia, the back end domed, 6 rounded flutes along the side 6mm wide, front end tapers to 20, with a 6mm hexagon hole 30 deep in the front for the bit",
  '''
prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(10, 0).lineTo(15, 15).lineTo(15, 85)
        .threePointArc((15 * math.cos(math.pi / 4), 85 + 15 * math.sin(math.pi / 4)), (0, 100)).close())
h = prof.revolve(360, (0, 0, 0), (0, 1, 0))
for i in range(6):
    a = math.radians(60 * i)
    h = h.cut(cq.Workplane("XY").workplane(offset=20).center(16 * math.cos(a), 16 * math.sin(a)).circle(3).extrude(60))
result = h.cut(cq.Workplane("XY").polygon(6, 6 / math.cos(math.radians(30))).extrude(30))
''', bbox_range=[[29.5, 30.5], [29.5, 30.5], [99.5, 100.5]], vol=[45000, 65000])

R("H332", "hard", "honey dipper: handle round 8mm, 150 long. on the end a head 40 long made of 6 discs 25 dia and 3 thick with 4mm gaps between them on a 12 dia core, and the very end rounded",
  '''
d = cq.Workplane("XY").circle(4).extrude(150)
core = cq.Workplane("XY").workplane(offset=149).circle(6).extrude(36)
r = d.union(core)
for i in range(6):
    r = r.union(cq.Workplane("XY").workplane(offset=150 + 2 + 7 * i).circle(12.5).extrude(3))
tip = cq.Workplane("XY").sphere(6).translate((0, 0, 185))
result = r.union(tip)
''', bbox_range=[[24.5, 25.5], [24.5, 25.5], [188, 196]], vol=[17000, 24000])

R("H333", "hard", "Y piece for drain pipe, 50 outside 3 wall. straight run 150 long, a branch coming off at 45 degree from the middle, the branch 100 long measured along its axis from where it meets the main axis. all hollow, all ends open",
  '''
main = cq.Workplane("XY").circle(25).extrude(150)
br = cq.Workplane("XY").circle(25).extrude(100).rotate((0, 0, 0), (0, 1, 0), 45).translate((0, 0, 50))
bore = cq.Workplane("XY").circle(22).extrude(150)
bbore = cq.Workplane("XY").circle(22).extrude(101).rotate((0, 0, 0), (0, 1, 0), 45).translate((0, 0, 50))
result = main.union(br).cut(bore).cut(bbore)
''', bbox_range=[[108, 120], [49.5, 50.5], [149.5, 160]], vol=[85000, 115000])

R("H334", "hard", "water carafe, round, 1 litre size: 100 dia belly near the bottom, going smooth to a 45 dia neck at the top, 240 tall. 2.5 wall and 4 bottom, open top",
  '''
o = [(50, 40), (40, 120), (24, 190), (22.5, 240)]
i = [(20, 240), (21.5, 190), (37.5, 120), (47.5, 40), (40, 4)]
prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(42, 0).spline(o, includeCurrent=True).lineTo(20, 240)
        .spline(i[1:], includeCurrent=True).lineTo(0, 4).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
''', bbox_range=[[98, 104], [98, 104], [239.5, 240.5]], vol=[80000, 200000])

R("H335", "hard", "measuring jug, round, 100 dia at the bottom, 110 at the top, 140 tall, walls 2.5, bottom 3, open top, a handle on the side: a C shaped bar 16 x 10 going from near the top to near the bottom, sticking out about 40",
  '''
jug = cq.Workplane("XY").circle(50).workplane(offset=140).circle(55).loft()
cav = cq.Workplane("XY").workplane(offset=3).circle(47.607).workplane(offset=138).circle(52.536).loft()
jug = jug.cut(cav)
path = cq.Workplane("XZ").moveTo(52.5, 105).lineTo(60, 105).threePointArc((90, 75), (60, 45)).lineTo(52.5, 45)
prof = cq.Workplane(cq.Plane(origin=(52.5, 0, 105), xDir=(0, 0, 1), normal=(1, 0, 0))).rect(10, 16)
handle = prof.sweep(path)
result = jug.union(handle)
''', bbox_range=[[140, 165], [109.5, 110.5], [139.5, 140.5]], vol=[140000, 185000])

R("H336", "hard", "toilet plunger head: a dome cup 140 dia, 70 tall, 4mm wall, open at the bottom, with a socket on top 30 outside and 22 hole 40 deep for the stick",
  '''
cup = cq.Workplane("XY").sphere(70).intersect(cq.Workplane("XY").box(150, 150, 75, centered=(True, True, False)))
cup = cup.cut(cq.Workplane("XY").sphere(66))
sock = cq.Workplane("XY").workplane(offset=60).circle(15).extrude(50)
r = cup.union(sock)
result = r.cut(cq.Workplane("XY").workplane(offset=70).circle(11).extrude(41))
''', bbox_range=[[139.5, 140.5], [139.5, 140.5], [105, 115]], holes=[{"d": 22, "count": 1}], vol=[100000, 150000])

R("H337", "hard", "drain cover for the shower, a low dome 110 dia, 15 high, 3mm thick shell, open underneath, with 12 slots going from centre outward, each slot 4 wide 30 long, starting 12 from the centre",
  '''
R0 = (55 ** 2 + 15 ** 2) / (2 * 15)
dome = cq.Workplane("XY").sphere(R0).translate((0, 0, 15 - R0)).intersect(cq.Workplane("XY").box(120, 120, 20, centered=(True, True, False)))
dome = dome.cut(cq.Workplane("XY").sphere(R0 - 3).translate((0, 0, 15 - R0)))
for i in range(12):
    dome = dome.cut(cq.Workplane("XY").center(27, 0).rect(30, 4).extrude(20).rotate((0, 0, 0), (0, 0, 1), 30 * i))
result = dome
''', bbox_range=[[109.5, 110.5], [109.5, 110.5], [14.5, 15.5]], vol=[22000, 40000])

R("H338", "hard", "table leg that goes from a square 40x40 at the top to a round 25 dia foot, 300 tall, smooth change",
  '''
result = cq.Workplane("XY").circle(12.5).workplane(offset=300).rect(40, 40).loft()
''', bbox=[40, 40, 300], bbox_tol=0.5, vol=[250000, 330000])

R("H339", "hard", "curved shelf bracket: a wall plate 120 tall 40 wide 6 thick with 2 holes 5mm, a shelf plate on top 120 deep 40 wide 6 thick with 2 holes 5mm, and under them a curved brace, a quarter circle 100 radius, 6 thick, 40 wide, from the wall to the shelf",
  '''
wall = cq.Workplane("XY").box(6, 40, 120, centered=(False, True, False))
shelf = cq.Workplane("XY").box(120, 40, 6, centered=(False, True, False)).translate((0, 0, 114))
ring = cq.Workplane("XZ").center(103, 17).circle(100).circle(94).extrude(20, both=True)
quad = cq.Workplane("XY").box(103, 40, 100, centered=(False, True, False)).translate((0, 0, 17))
brace = ring.intersect(quad)
r = wall.union(shelf).union(brace)
r = r.cut(cq.Workplane("YZ").pushPoints([(0, 30), (0, 80)]).circle(2.5).extrude(6))
result = r.cut(cq.Workplane("XY").pushPoints([(40, 0), (95, 0)]).circle(2.5).extrude(6).translate((0, 0, 114)))
''', bbox=[120, 40, 120], bbox_tol=0.6, holes=[{"d": 5, "count": 4}], vol=[85000, 100000])

R("H340", "hard", "a cup that is square 60x60 at the bottom and round 80 dia at the top, 90 tall, wall 2, bottom 3, open on top",
  '''
outer = cq.Workplane("XY").rect(60, 60).workplane(offset=90).circle(40).loft()
inner = cq.Workplane("XY").workplane(offset=3).rect(56, 56).workplane(offset=88).circle(38).loft()
result = outer.cut(inner)
''', bbox_range=[[79.5, 80.5], [79.5, 80.5], [89.5, 90.5]], vol=[50000, 75000])

R("H341", "hard", "flower pot, round, 120 at the top 85 at the bottom, 110 tall, 2.5 walls, 4 bottom, a thick rim at the top 6 out and 12 high, and 5 drain holes 8mm in the bottom (one centre and 4 on a 50 circle)",
  '''
prof = cq.Workplane("XZ").polyline([(0, 0), (42.5, 0), (58.5, 98), (66, 98), (66, 110), (57.5, 110), (40, 4), (0, 4)]).close()
p = prof.revolve(360, (0, 0, 0), (0, 1, 0))
h = cq.Workplane("XY").circle(4).extrude(4).union(cq.Workplane("XY").polarArray(25, 0, 360, 4).circle(4).extrude(4))
result = p.cut(h)
''', bbox_range=[[119.5, 133], [119.5, 133], [109.5, 110.5]], holes=[{"d": 8, "count": 5}], vol=[130000, 175000])

R("H342", "hard", "oval serving dish, 300 x 200 at the top, 260 x 160 at the bottom, 35 deep, 3mm thick, open on top",
  '''
outer = cq.Workplane("XY").ellipse(130, 80).workplane(offset=35).ellipse(150, 100).loft()
result = outer.faces(">Z").shell(-3)
''', bbox_range=[[299.5, 300.5], [199.5, 200.5], [34.5, 35.5]], vol=[160000, 200000])

R("H343", "hard", "shoe horn: 200 long, it's a curved strip, like a piece of a tube cut lengthwise, 50 wide at the bottom end and 30 at the top, curved with about 30 radius, 2.5 thick",
  '''
def arc(width, z, r=30.0, t=2.5):
    a = width / 2 / r
    wp = cq.Workplane("XY").workplane(offset=z)
    return (wp.moveTo(r * math.sin(-a), -r * math.cos(-a)).threePointArc((0, -r), (r * math.sin(a), -r * math.cos(a)))
            .lineTo((r - t) * math.sin(a), -(r - t) * math.cos(a)).threePointArc((0, -(r - t)), ((r - t) * math.sin(-a), -(r - t) * math.cos(-a))).close())

w1 = arc(50, 0).val()
w2 = arc(30, 200).val()
result = cq.Workplane("XY").add(cq.Solid.makeLoft([w1, w2], True))
''', bbox_range=[[40, 50.5], [6, 14], [199.5, 200.5]], vol=[17000, 22000])

R("H344", "hard", "cross handle for an old water tap: round hub 25 dia 20 high with 8mm square hole through, and 4 arms in a cross, each arm 40 from the centre, getting thinner from 14 round at the hub to 8 round at the end, with a ball 12 at each arm end",
  '''
hub = cq.Workplane("XY").circle(12.5).extrude(20)
arm = cq.Workplane("YZ").center(0, 10).circle(7).workplane(offset=40).circle(4).loft()
ball = cq.Workplane("XY").sphere(6).translate((40, 0, 10))
one = arm.union(ball)
r = hub
for i in range(4):
    r = r.union(one.rotate((0, 0, 0), (0, 0, 1), 90 * i))
result = r.cut(cq.Workplane("XY").rect(8, 8).extrude(20))
''', bbox=[92, 92, 20], bbox_tol=0.6, vol=[18000, 26000])

R("H345", "hard", "sport water bottle, round, 75 dia, 220 tall, with a waist in the middle for the hand about 62 dia, shoulder at the top goes to a 30 dia neck 15 tall, wall 2mm, closed bottom, open neck",
  '''
o = [(37.5, 50), (31, 110), (37.5, 170), (30, 195), (15, 205)]
prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(37.5, 0).lineTo(37.5, 30).spline(o, includeCurrent=True).lineTo(15, 220)
        .lineTo(13, 220).lineTo(13, 205))
i = [(28, 194), (35.5, 170), (29, 110), (35.5, 50), (35.5, 30)]
prof = prof.spline(i, includeCurrent=True).lineTo(35.5, 2).lineTo(0, 2).close()
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
''', bbox_range=[[74.5, 78], [74.5, 78], [219.5, 220.5]], vol=[45000, 110000])

R("H346", "hard", "screw cap look for a bottle, no thread: 38 outside, 20 tall, 2mm wall and 2mm top, 30 small grip ribs around the outside, half round 1.5 dia",
  '''
cap = cq.Workplane("XY").circle(19).extrude(20).cut(cq.Workplane("XY").circle(17).extrude(18))
ribs = cq.Workplane("XY").polarArray(19, 0, 360, 30).circle(0.75).extrude(20)
result = cap.union(ribs)
''', bbox_range=[[39, 39.8], [39, 39.8], [19.5, 20.5]], vol=[6200, 8000])

R("H347", "hard", "wrist rest for keyboard, 400 long, 80 deep, the top is a smooth curve going from 10 high at the front edge up to 25 at the back third and down a bit to 20 at the back edge. solid, flat bottom",
  '''
prof = cq.Workplane("YZ").moveTo(0, 0).lineTo(0, 10).spline([(30, 22), (55, 25), (80, 20)], includeCurrent=True).lineTo(80, 0).close()
result = prof.extrude(200, both=True)
''', bbox_range=[[399.5, 400.5], [79.5, 80.5], [24.5, 27]], vol=[530000, 720000])

R("H348", "hard", "giant paper clip for the office wall, made of 3mm wire, 100 long and 30 wide, the classic shape with the 3 loops inside each other",
  '''
r1, r2, r3 = 13.5, 10, 7
path = (cq.Workplane("XY").moveTo(-18, -r3).lineTo(45, -r3)
        .threePointArc((45 + r3, 0), (45, r3)).lineTo(-15, r3)
        .threePointArc((-15 - r2, r3 - r2), (-15, r3 - 2 * r2)).lineTo(55, r3 - 2 * r2)
        .threePointArc((55 + r1, r3 - 2 * r2 + r1), (55, r3 - 2 * r2 + 2 * r1)).lineTo(-10, r3 - 2 * r2 + 2 * r1))
prof = cq.Workplane(cq.Plane(origin=(-18, -r3, 0), xDir=(0, 1, 0), normal=(1, 0, 0))).circle(1.5)
result = prof.sweep(path, transition="round")
''', bbox_range=[[95, 105], [27, 33], [2.9, 3.1]], vol=[1500, 3000])

R("H349", "hard", "cabinet knob, square 25x25 at the bottom going smoothly into a round 35 dia at the top, 25 tall, top edge rounded 4, a 4mm hole 12 deep in the bottom for the screw",
  '''
k = cq.Workplane("XY").rect(25, 25).workplane(offset=25).circle(17.5).loft()
k = k.faces(">Z").edges().fillet(4)
result = k.cut(cq.Workplane("XY").circle(2).extrude(12))
''', bbox_range=[[32.5, 35.5], [32.5, 35.5], [24.5, 25.5]], holes=[{"d": 4, "count": 1}], vol=[16000, 22000])

R("H350", "hard", "curtain tie back hook: round wall plate 45 dia 6 thick with 2 screw holes 4mm 25 apart, an arm 10mm round coming out of the plate centre and curving up in a quarter circle with 40 radius, ending in a ball 18 dia",
  '''
plate = cq.Workplane("XZ").circle(22.5).extrude(-6)
plate = plate.cut(cq.Workplane("XZ").pushPoints([(-12.5, 0), (12.5, 0)]).circle(2).extrude(-6))
path = cq.Workplane("YZ").moveTo(5, 0).threePointArc((5 + 40 * math.sin(math.pi / 4), 40 - 40 * math.cos(math.pi / 4)), (45, 40))
prof = cq.Workplane(cq.Plane(origin=(0, 5, 0), xDir=(1, 0, 0), normal=(0, 1, 0))).circle(5)
arm = prof.sweep(path)
ball = cq.Workplane("XY").sphere(9).translate((0, 45, 40))
result = plate.union(arm).union(ball)
''', bbox_range=[[44.5, 45.5], [52, 56], [65, 75]], holes=[{"d": 4, "count": 2, "spread": [0, 25]}])

R("H351", "hard", "shelf bracket with an S curve: 6mm thick, 30 wide. wall leg 150 tall, top leg 150 long, and the brace between them an S shaped curve from low on the wall leg to the far end of the top leg, 8 wide",
  '''
wall = cq.Workplane("XY").box(6, 30, 150, centered=(False, True, False))
top = cq.Workplane("XY").box(150, 30, 6, centered=(False, True, False)).translate((0, 0, 144))
pts = [(6, 20), (40, 50), (90, 110), (140, 144)]
spine = cq.Workplane("XZ").spline(pts).val()
prof = cq.Workplane(cq.Plane(origin=(6, 0, 20), xDir=(0, 1, 0), normal=spine.tangentAt(0))).rect(30, 8)
brace = prof.sweep(cq.Workplane("XZ").spline(pts))
result = wall.union(top).union(brace)
''', bbox_range=[[149.5, 152], [29.5, 30.5], [149.5, 152]], vol=[85000, 110000])

R("H352", "hard", "cookie cutter, star with 5 points, points on a 80 circle and the inside corners on a 35 circle, the cutting wall 1mm thick and 15 high, and a lip on top 4 wide 2 thick going outward",
  '''
pts = []
for i in range(10):
    r = 40 if i % 2 == 0 else 17.5
    a = math.pi / 2 + math.pi * i / 5
    pts.append((r * math.cos(a), r * math.sin(a)))
star = cq.Workplane("XY").polyline(pts).close()
wall = star.offset2D(1, "intersection").extrude(15).cut(cq.Workplane("XY").polyline(pts).close().extrude(15))
lip = cq.Workplane("XY").workplane(offset=13).polyline(pts).close().offset2D(5, "intersection").extrude(2)
lip = lip.cut(cq.Workplane("XY").polyline(pts).close().extrude(15))
result = wall.union(lip)
''', bbox_range=[[85, 105], [80, 100], [14.5, 15.5]])

R("H353", "hard", "heart cookie cutter about 70 wide, wall 1.2 thick 18 high, with a lip on the top edge 3mm out 2 thick",
  '''
heart = (cq.Workplane("XY").moveTo(0, -30).lineTo(-29, 2).threePointArc((-17.5, 20), (0, 10))
         .threePointArc((17.5, 20), (29, 2)).close())
inner = heart.extrude(18)
wall = (cq.Workplane("XY").moveTo(0, -30).lineTo(-29, 2).threePointArc((-17.5, 20), (0, 10))
        .threePointArc((17.5, 20), (29, 2)).close().offset2D(1.2, "intersection").extrude(18))
lip = (cq.Workplane("XY").workplane(offset=16).moveTo(0, -30).lineTo(-29, 2).threePointArc((-17.5, 20), (0, 10))
       .threePointArc((17.5, 20), (29, 2)).close().offset2D(4.2, "intersection").extrude(2))
result = wall.union(lip).cut(inner)
''', bbox_range=[[60, 80], [52, 70], [17.5, 18.5]])

R("H354", "hard", "robe hook, one piece: a round wall plate 40 dia 5 thick, and an arm that comes out and bends up, getting thinner from 16 dia at the plate to 10 at the tip, the tip about 45 out from the wall and 40 above the plate centre, ending with a round knob",
  '''
plate = cq.Workplane("XY").circle(20).extrude(5)
secs = []
n = 6
for i in range(n + 1):
    t = i / n
    ang = t * math.pi / 2
    r = 8 - 3 * t
    cx, cz = 40 * (1 - math.cos(ang)), 4 + 55 * math.sin(ang)
    pl = cq.Plane(origin=(cx, 0, cz), xDir=(0, 1, 0), normal=(math.sin(ang), 0, math.cos(ang)))
    secs.append(cq.Workplane(pl).circle(r).val())
secs = []
arm = cq.Workplane("XY")
path = cq.Workplane("XZ").moveTo(0, 4).threePointArc((40 - 40 * math.cos(math.pi / 4), 4 + 55 * math.sin(math.pi / 4)), (40, 59))
for i in range(n + 1):
    t = i / n
    ang = t * math.pi / 2
    p = cq.Vector(40 * (1 - math.cos(ang)), 0, 4 + 55 * math.sin(ang))
    secs.append(p)
wires = []
for i in range(n + 1):
    t = i / n
    th = t * math.pi / 2
    cx, cz = 40 - 40 * math.cos(th), 4 + 40 * math.sin(th)
    nrm = (math.sin(th), 0, math.cos(th))
    wires.append(cq.Workplane(cq.Plane(origin=(cx, 0, cz), xDir=(0, 1, 0), normal=nrm)).circle(8 - 3 * t).val())
arm = cq.Workplane("XY").add(cq.Solid.makeLoft(wires))
knob = cq.Workplane("XY").sphere(7).translate((40, 0, 44))
r = plate.union(arm).union(knob)
result = r.rotate((0, 0, 0), (0, 1, 0), -90)
''', bbox_range=[[40, 60], [39.5, 41], [40, 70]], vol=[12000, 26000])

R("H355", "hard", "strainer basket half a ball, 120 outside, 2mm thick, open on top with a flat rim 8 wide 2 thick around it, and 4mm holes all over: rings of 8, 12 and 16 holes at 30, 50 and 70 degrees from the bottom, plus one in the bottom",
  '''
b = cq.Workplane("XY").sphere(60).cut(cq.Workplane("XY").sphere(58))
b = b.cut(cq.Workplane("XY").box(140, 140, 70, centered=(True, True, False)))
rim = cq.Workplane("XY").workplane(offset=-2).circle(68).circle(59).extrude(2)
b = b.union(rim)
holes = cq.Workplane("XY").circle(2).extrude(-70)
for ang, n in ((30, 8), (50, 12), (70, 16)):
    one = cq.Workplane("XY").circle(2).extrude(-70).rotate((0, 0, 0), (0, 1, 0), ang)
    for k in range(n):
        holes = holes.union(one.rotate((0, 0, 0), (0, 0, 1), 360 * k / n))
result = b.cut(holes)
''', bbox_range=[[135.5, 136.5], [135.5, 136.5], [59.5, 60.5]], vol=[38000, 52000])

R("H356", "hard", "napkin holder: base 150 x 60 x 6, two side walls standing up 6 thick and 150 long, 50 apart inside, the top edge of each wall is a wave, 70 high at the ends, 100 high in the middle",
  '''
base = cq.Workplane("XY").box(150, 62, 6, centered=(True, True, False))
wall = (cq.Workplane("XZ").moveTo(-75, 0).lineTo(-75, 70).spline([(-40, 90), (0, 100), (40, 90), (75, 70)], includeCurrent=True)
        .lineTo(75, 0).close().extrude(3, both=True))
result = base.union(wall.translate((0, 28, 0))).union(wall.translate((0, -28, 0)))
''', bbox_range=[[149.5, 150.5], [61.5, 62.5], [99.5, 102]], vol=[190000, 225000])

R("H357", "hard", "salt shaker body, round, 45 at the bottom, belly about 50, narrowing to 35 near the top, 80 tall, top is a dome with 5 holes 1.5mm, 2mm wall, the bottom completely open for filling",
  '''
prof = (cq.Workplane("XZ").moveTo(20.5, 0).lineTo(22.5, 0).spline([(25, 30), (17.5, 65)], includeCurrent=True)
        .threePointArc((12.4, 76.3), (0, 80)).lineTo(0, 78).threePointArc((11, 74.5), (15.5, 64.5))
        .spline([(23, 30), (20.5, 0)], includeCurrent=True).close())
body = prof.revolve(360, (0, 0, 0), (0, 1, 0))
h = cq.Workplane("XY").circle(0.75).extrude(90).union(cq.Workplane("XY").polarArray(6, 0, 360, 4).circle(0.75).extrude(90))
result = body.cut(h.translate((0, 0, 60)))
''', bbox_range=[[48, 53], [48, 53], [79.5, 80.5]], holes=[{"d": 1.5, "count": 5, "tol": 0.2}], vol=[18000, 30000])

R("H358", "hard", "star knob for a clamp, 5 round lobes, lobes 14 dia on a 36 circle, a centre body 30 dia, all 18 high, top edges rounded 2, hub underneath 20 dia 8 long, and a hexagon pocket for M8 nut 13 across flats 6.5 deep in the bottom and 8.5 hole through",
  '''
k = cq.Workplane("XY").workplane(offset=8).circle(15).extrude(18)
k = k.union(cq.Workplane("XY").workplane(offset=8).polarArray(18, 90, 360, 5).circle(7).extrude(18))
k = k.faces(">Z").edges().fillet(2)
k = k.union(cq.Workplane("XY").circle(10).extrude(8.5))
k = k.cut(cq.Workplane("XY").circle(4.25).extrude(26))
result = k.cut(cq.Workplane("XY").polygon(6, 13 / math.cos(math.radians(30))).extrude(6.5))
''', bbox_range=[[45, 50.5], [45, 50.5], [25.5, 26.5]], holes=[{"d": 8.5, "count": 1}], vol=[19000, 27000])

R("H359", "hard", "toothbrush handle (no bristles, just plastic): 180 long. oval section: 12 x 8 at the head end, thin neck 7 x 5 at 40 from the head, then thick grip 18 x 13 at 120, and 14 x 10 at the bottom end. the head part is flat 15 wide 5 thick for the first 30",
  '''
head = cq.Workplane("XY").box(15, 5, 30, centered=(True, True, False)).edges("|Z").fillet(2)
body = (cq.Workplane("XY").workplane(offset=29).ellipse(6, 4).workplane(offset=11).ellipse(3.5, 2.5)
        .workplane(offset=80).ellipse(9, 6.5).workplane(offset=60).ellipse(7, 5).loft(ruled=False))
result = head.union(body)
''', bbox_range=[[17.5, 20], [12.5, 15], [179.5, 180.5]], vol=[14000, 26000])

R("H360", "hard", "lid for a sugar bowl, 100 dia, a low dome 15 high, 3mm thick, with a lip under it 90 outside 3 wall 8 deep that goes in the bowl, and a round knob on top 20 dia",
  '''
R0 = (50 ** 2 + 15 ** 2) / (2 * 15)
dome = cq.Workplane("XY").sphere(R0).translate((0, 0, 15 - R0)).intersect(cq.Workplane("XY").box(110, 110, 20, centered=(True, True, False)))
dome = dome.cut(cq.Workplane("XY").sphere(R0 - 3).translate((0, 0, 15 - R0)))
lip = cq.Workplane("XY").workplane(offset=-8).circle(45).circle(42).extrude(8.5)
knob = cq.Workplane("XY").sphere(10).translate((0, 0, 22))
result = dome.union(lip).union(knob)
''', bbox_range=[[99.5, 100.5], [99.5, 100.5], [38, 45]], vol=[22000, 36000])

R("H361", "hard", "finial for a curtain rod 28mm, onion shape: 50 dia at the fattest, 70 long, pointy end, and a socket 28.3 dia 25 deep at the base, base outside 36",
  '''
prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(18, 0).lineTo(18, 25)
        .spline([(25, 45), (14, 75), (0, 95)], includeCurrent=True, tangents=[(1, 1), (-1, 1)]).close())
f = prof.revolve(360, (0, 0, 0), (0, 1, 0))
result = f.cut(cq.Workplane("XY").circle(14.15).extrude(25))
''', bbox_range=[[48, 53], [48, 53], [90, 100]], holes=[{"d": 28.3, "count": 1, "tol": 0.2}], vol=[50000, 110000])

R("H362", "hard", "kitchen tap spout: round base 50 dia 10 high, a tube 22 outside 16 inside going up 150, then bending over in a half circle radius 60 and ending pointing down, all hollow, base has the 16 hole too",
  '''
base = cq.Workplane("XY").circle(25).extrude(10)
path = cq.Workplane("XZ").moveTo(0, 10).lineTo(0, 160).threePointArc((60, 220), (120, 160))
prof = cq.Workplane("XY").workplane(offset=10).circle(11).circle(8)
tube = prof.sweep(path)
r = base.union(tube)
result = r.cut(cq.Workplane("XY").circle(8).extrude(11))
''', bbox_range=[[25, 160], [49.5, 50.5], [225, 235]], vol=[70000, 95000])

R("H363", "hard", "a big drill bit for display: 20 dia, 150 long, two spiral flutes twisted 2 full turns over 120 of it and a plain round shank 30 long",
  '''
prof = (cq.Workplane("XY").moveTo(10, 0).threePointArc((0, 10), (-10, 0)).lineTo(-3, 0).threePointArc((-7.0, -3.0), (-3.0, -7.0))
        .lineTo(0, -3).lineTo(0, 0).close())
prof = cq.Workplane("XY").circle(10)
flute1 = cq.Workplane("XY").center(5.5, 5.5).circle(4.5)
s = (cq.Workplane("XY").circle(10).extrude(1))
w = cq.Workplane("XY").circle(10).extrude(150)
pts = []
for i in range(73):
    a = math.radians(5 * i)
    r = 10 if (i % 36) < 24 else 6.5
    pts.append((r * math.cos(a), r * math.sin(a)))
blade = cq.Workplane("XY").polyline(pts[:-1]).close().twistExtrude(120, 720)
shank = cq.Workplane("XY").workplane(offset=119).circle(10).extrude(31)
result = blade.union(shank)
''', bbox_range=[[19.5, 20.5], [19.5, 20.5], [149.5, 150.5]], vol=[25000, 45000])

R("H364", "hard", "snail cam (spiral cam): 10 thick, the radius grows smooth from 20 to 35 over one full turn then a straight step back down to 20, with a 10mm bore in the centre",
  '''
pts = []
for i in range(61):
    a = 2 * math.pi * i / 60
    r = 20 + 15 * i / 60
    pts.append((r * math.cos(a), r * math.sin(a)))
cam = cq.Workplane("XY").moveTo(*pts[0]).spline(pts[1:], includeCurrent=True).close().extrude(10)
result = cam.cut(cq.Workplane("XY").circle(5).extrude(10))
''', bbox_range=[[52, 64], [52, 64], [9.8, 10.2]], holes=[{"d": 10, "count": 1}], vol=[18000, 26000])

R("H365", "hard", "lamp shade with 8 soft lobes like a flower, 200 wide at the bottom and 120 at the top, 150 tall, 2mm thick, open top and bottom",
  '''
def lobed(rm, amp, z, off=0.0):
    pts = []
    for i in range(48):
        a = 2 * math.pi * i / 48
        r = rm + amp * math.cos(8 * a) - off
        pts.append(cq.Vector(r * math.cos(a), r * math.sin(a), z))
    return cq.Wire.makePolygon(pts, close=True)

def lobed_s(rm, amp, z, off=0.0):
    pts = []
    for i in range(48):
        a = 2 * math.pi * i / 48
        r = rm + amp * math.cos(8 * a) - off
        pts.append(cq.Vector(r * math.cos(a), r * math.sin(a), z))
    return cq.Workplane("XY").spline([(p.x, p.y) for p in pts], periodic=True).val().translate(cq.Vector(0, 0, z))

outer = cq.Solid.makeLoft([cq.Wire.assembleEdges([lobed_s(92, 8, 0)]), cq.Wire.assembleEdges([lobed_s(55, 5, 150)])])
inner = cq.Solid.makeLoft([cq.Wire.assembleEdges([lobed_s(92, 8, -1, 2.1)]), cq.Wire.assembleEdges([lobed_s(55, 5, 151, 2.1)])])
result = cq.Workplane("XY").add(outer).cut(cq.Workplane("XY").add(inner))
''', bbox_range=[[199, 201], [199, 201], [149.5, 150.5]], vol=[120000, 220000])
