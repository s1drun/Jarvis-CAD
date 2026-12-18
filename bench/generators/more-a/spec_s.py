W = 'cq.Workplane("XY")'

R("S301", "simple", "shim for a door hinge, 50 by 30 and 1.5 thick, two 6.5 holes 30 apart along the long side",
  '''result = cq.Workplane("XY").box(50, 30, 1.5).faces(">Z").workplane().pushPoints([(-15, 0), (15, 0)]).hole(6.5)''',
  bbox="auto", bbox_tol=0.3, holes=[{"d": 6.5, "count": 2, "spread": [0, 30]}], vol=0.02)

R("S302", "simple", "spacer tube for furniture bolt, 15 outside, 10.5 inside, 4 cm long",
  '''result = cq.Workplane("XY").circle(7.5).circle(5.25).extrude(40)''',
  bbox="auto", holes=[{"d": 10.5, "count": 1, "tol": 0.2}], vol=0.015)

R("S303", "simple", "table leg, just a round one 40 dia and 30 cm long, chamfer 2 mm on both ends",
  '''result = cq.Workplane("XY").circle(20).extrude(300).edges().chamfer(2)''',
  bbox="auto", vol=0.01)

R("S304", "simple", "angle profile, equal legs 30 x 30, 3mm thick, 100 long",
  '''result = cq.Workplane("XY").polyline([(0, 0), (30, 0), (30, 3), (3, 3), (3, 30), (0, 30)]).close().extrude(100)''',
  bbox="auto", vol=0.015)

R("S305", "simple", "T profile 40 wide on top, 30 tall total, everything 4mm thick, length 120",
  '''result = cq.Workplane("XY").polyline([(-20, 26), (20, 26), (20, 30), (-20, 30)]).close().extrude(120).union(
    cq.Workplane("XY").polyline([(-2, 0), (2, 0), (2, 26.5), (-2, 26.5)]).close().extrude(120))''',
  bbox="auto", vol=0.015)

R("S306", "simple", "Z profile: top flange 20 going one way, bottom flange 20 going the other way, web 50 high, all 2.5 thick, 80 long",
  '''result = cq.Workplane("XY").polyline([(0, 0), (20, 0), (20, 2.5), (2.5, 2.5), (2.5, 50), (-17.5, 50), (-17.5, 47.5),
                                      (0, 47.5)]).close().extrude(80)''',
  bbox_range=[[37, 40.5], [49.5, 50.5], [79.5, 80.5]], vol=0.04)

R("S307", "simple", "hat channel: 30 wide top, 20 high, two side flanges 15 each at the bottom, 2mm sheet, 100 long",
  '''o = [(-30, 0), (-13, 0), (-13, 18), (13, 18), (13, 0), (30, 0), (30, 2), (15, 2), (15, 20), (-15, 20), (-15, 2), (-30, 2)]
result = cq.Workplane("XY").polyline(o).close().extrude(100)''',
  bbox_range=[[59, 61], [19.5, 20.5], [99.5, 100.5]], vol=0.02)

R("S308", "simple", "escutcheon plate round 40 dia 3 mm, a countersunk hole in the centre for a 5 screw, countersink 10",
  '''result = cq.Workplane("XY").circle(20).extrude(3).faces(">Z").workplane().cskHole(5, 10, 90)''',
  bbox="auto", bbox_tol=0.3, holes=[{"d": 5, "count": 1}], vol=0.02)

R("S309", "simple", "a 30mm cube with a counterbored hole through the middle, 6.5 hole, counterbore 11 dia 6 deep",
  '''result = cq.Workplane("XY").box(30, 30, 30).faces(">Z").workplane().cboreHole(6.5, 11, 6)''',
  bbox="auto", holes=[{"d": 6.5, "count": 1}, {"d": 11, "count": 1}], vol=0.015)

R("S310", "simple", "picture frame shape, outside 150 x 100, the frame 15 wide all round, 8 thick",
  '''result = cq.Workplane("XY").rect(150, 100).rect(120, 70).extrude(8)''',
  bbox="auto", vol=0.015)

R("S311", "simple", "ring 70 outside, 60 inside, 5 tall",
  '''result = cq.Workplane("XY").circle(35).circle(30).extrude(5)''',
  bbox="auto", holes=[{"d": 60, "count": 1}], vol=0.015)

R("S312", "simple", "cylinder 25 dia 15 tall with a cross slot on top like a screw head, slots 3 wide 4 deep going all the way across",
  '''c = cq.Workplane("XY").circle(12.5).extrude(15)
c = c.cut(cq.Workplane("XY").box(30, 3, 4, centered=(True, True, False)).translate((0, 0, 11)))
result = c.cut(cq.Workplane("XY").box(3, 30, 4, centered=(True, True, False)).translate((0, 0, 11)))''',
  bbox="auto", vol=0.015)

R("S313", "simple", "hex standoff 8mm across flats, 25 long, with a 2.5 hole 6 deep at each end",
  '''h = cq.Workplane("XY").polygon(6, 8 / math.cos(math.radians(30))).extrude(25)
h = h.cut(cq.Workplane("XY").circle(1.25).extrude(6))
result = h.cut(cq.Workplane("XY").workplane(offset=19).circle(1.25).extrude(6))''',
  bbox="auto", bbox_tol=0.3, holes=[{"d": 2.5, "count": 1, "tol": 0.2}], vol=0.02)

R("S314", "simple", "square nut M8 size, 13 square, 6.5 thick, 8mm hole",
  '''result = cq.Workplane("XY").rect(13, 13).circle(4).extrude(6.5)''',
  bbox="auto", bbox_tol=0.3, holes=[{"d": 8, "count": 1}], vol=0.02)

R("S315", "simple", "a leveling shim, wedge shape, 80 long 25 wide, from 0.5 thick at one end to 6 at the other",
  '''result = cq.Workplane("XZ").polyline([(0, 0), (80, 0), (80, 6), (0, 0.5)]).close().extrude(12.5, both=True)''',
  bbox="auto", bbox_tol=0.3, vol=0.02)

R("S316", "simple", "triangle gusset plate, the two short sides 60 each at 90 degree, 5mm thick",
  '''result = cq.Workplane("XY").polyline([(0, 0), (60, 0), (0, 60)]).close().extrude(5)''',
  bbox="auto", bbox_tol=0.3, vol=0.015)

R("S317", "simple", "disc 60 dia 5 thick with 4 slots from the edge going in toward the centre, slots 6 wide 15 long",
  '''d = cq.Workplane("XY").circle(30).extrude(5)
for a in (0, 90, 180, 270):
    d = d.cut(cq.Workplane("XY").center(22.5, 0).rect(15.5, 6).extrude(5).rotate((0, 0, 0), (0, 0, 1), a))
result = d''',
  bbox="auto", bbox_tol=0.3, vol=0.02)

R("S318", "simple", "plate 120 x 50 x 4 with six 5mm holes, 2 rows of 3, rows 30 apart and holes 40 apart in a row",
  '''result = cq.Workplane("XY").box(120, 50, 4).faces(">Z").workplane().rarray(40, 30, 3, 2).hole(5)''',
  bbox="auto", bbox_tol=0.3, holes=[{"d": 5, "count": 6, "spread": [80, 30]}], vol=0.015)

R("S319", "simple", "thick washer 30 od 13 id 5 thick, chamfer 0.8 on the outside edges top and bottom",
  '''w = cq.Workplane("XY").circle(15).circle(6.5).extrude(5)
result = w.edges(cq.selectors.RadiusNthSelector(1)).chamfer(0.8)''',
  bbox="auto", bbox_tol=0.3, holes=[{"d": 13, "count": 1}], vol=0.02)

R("S321", "simple", "clevis pin 8mm, 40 long under the head, head 12 dia 3 thick, and a 2mm cross hole 4 from the end for the split pin",
  '''p = cq.Workplane("XY").circle(6).extrude(3).union(cq.Workplane("XY").circle(4).extrude(43))
result = p.cut(cq.Workplane("XZ").center(0, 39).circle(1).extrude(5, both=True))''',
  bbox="auto", bbox_tol=0.3, holes=[{"d": 2, "count": 1, "tol": 0.2}], vol=0.02)

R("S324", "simple", "round cup 60 outside, 50 high, walls 2.5, bottom 3",
  '''result = cq.Workplane("XY").circle(30).extrude(50).cut(cq.Workplane("XY").workplane(offset=3).circle(27.5).extrude(47))''',
  bbox="auto", vol=0.015)

R("S325", "simple", "rectangular tube 60 x 30 outside, 2 wall, 200mm",
  '''result = cq.Workplane("XY").rect(60, 30).rect(56, 26).extrude(200)''',
  bbox="auto", vol=0.015)

R("S327", "simple", "dome, half a sphere, solid, radius 35",
  '''result = cq.Workplane("XY").sphere(35).intersect(cq.Workplane("XY").box(80, 80, 40, centered=(True, True, False)))''',
  bbox="auto", vol=0.015)

R("S328", "simple", "square plate 100x100, 6 thick, corners rounded 10, a 50mm round hole in the centre",
  '''result = cq.Workplane("XY").box(100, 100, 6).edges("|Z").fillet(10).faces(">Z").workplane().hole(50)''',
  bbox="auto", holes=[{"d": 50, "count": 1}], vol=0.015)

R("S329", "simple", "block 80 x 40 x 30 with four blind holes 8mm, 15 deep, from the top, on a 60 x 20 rectangle",
  '''result = cq.Workplane("XY").box(80, 40, 30).faces(">Z").workplane().rect(60, 20, forConstruction=True).vertices().hole(8, 15)''',
  bbox="auto", holes=[{"d": 8, "count": 4, "spread": [60, 20]}], vol=0.015)

R("S330", "simple", "cylinder 40 dia 30 tall with four 6mm holes going in from the side to the centre, 90 degrees apart, at half height, not through, each just to the middle",
  '''c = cq.Workplane("XY").circle(20).extrude(30)
for a in (0, 90, 180, 270):
    c = c.cut(cq.Workplane("YZ").center(0, 15).circle(3).extrude(20).rotate((0, 0, 0), (0, 0, 1), a))
result = c''',
  bbox="auto", holes=[{"d": 6, "count": 2, "at_least": True}], vol=0.02)

R("S331", "simple", "disc 50 dia 10 thick, 12mm hole but not in the middle, 10mm off the centre",
  '''result = cq.Workplane("XY").circle(25).extrude(10).cut(cq.Workplane("XY").center(10, 0).circle(6).extrude(10))''',
  bbox="auto", holes=[{"d": 12, "count": 1}], vol=0.015)

R("S332", "simple", "plate 90 x 40 x 6 with 3 countersunk holes for 5mm screws in a line 30 apart, countersink 10mm 90 degree",
  '''result = cq.Workplane("XY").box(90, 40, 6).faces(">Z").workplane().pushPoints([(-30, 0), (0, 0), (30, 0)]).cskHole(5, 10, 90)''',
  bbox="auto", bbox_tol=0.3, holes=[{"d": 5, "count": 3, "spread": [0, 60]}], vol=0.02)

R("S333", "simple", "step block, two steps: total 60 long, 40 wide, first step 30 long 20 high, second 30 long 40 high",
  '''result = cq.Workplane("XZ").polyline([(0, 0), (60, 0), (60, 40), (30, 40), (30, 20), (0, 20)]).close().extrude(20, both=True)''',
  bbox="auto", vol=0.015)

R("S337", "simple", "block 70 by 50 by 25, vertical corners rounded 6, and a 20 hole down through the middle",
  '''result = cq.Workplane("XY").box(70, 50, 25).edges("|Z").fillet(6).faces(">Z").workplane().hole(20)''',
  bbox="auto", holes=[{"d": 20, "count": 1}], vol=0.015)

R("S339", "simple", "hex bar, 22 across flats, 150 long",
  '''result = cq.Workplane("XY").polygon(6, 22 / math.cos(math.radians(30))).extrude(150)''',
  bbox="auto", vol=0.015)

R("S340", "simple", "frustum of a square pyramid, bottom 50x50, top 20x20, 35 high",
  '''result = cq.Workplane("XY").rect(50, 50).workplane(offset=35).rect(20, 20).loft()''',
  bbox="auto", vol=0.015)

R("S341", "simple", "round plate 80 dia 5 thick with a boss in the middle 30 dia sticking up 15 more",
  '''result = cq.Workplane("XY").circle(40).extrude(5).union(cq.Workplane("XY").circle(15).extrude(20))''',
  bbox="auto", vol=0.015)

R("S342", "simple", "C channel with little lips, like a strut channel: 41 wide 41 high, 2.5 thick, the lips turn in 9mm, 100 long",
  '''o = [(-20.5, 0), (20.5, 0), (20.5, 41), (11.5, 41), (11.5, 38.5), (18, 38.5), (18, 2.5), (-18, 2.5), (-18, 38.5), (-11.5, 38.5), (-11.5, 41), (-20.5, 41)]
result = cq.Workplane("XY").polyline(o).close().extrude(100)''',
  bbox="auto", vol=0.015)

R("S343", "simple", "cylinder 30 across 12 tall with a hexagon pocket on top 13 across flats 6 deep, for a bolt head",
  '''c = cq.Workplane("XY").circle(15).extrude(12)
result = c.cut(cq.Workplane("XY").workplane(offset=6).polygon(6, 13 / math.cos(math.radians(30))).extrude(6))''',
  bbox="auto", vol=0.015)

R("S346", "simple", "rod 25mm dia 80 long with an o-ring groove around it in the middle, groove 3 wide 2 deep",
  '''r = cq.Workplane("XY").circle(12.5).extrude(80)
result = r.cut(cq.Workplane("XY").workplane(offset=38.5).circle(12.5).circle(10.5).extrude(3))''',
  bbox="auto", vol=0.015)

R("S348", "simple", "C washer, 40 outside, 17 hole, 4 thick, with a slot 17 wide from the hole out to the edge so it can slide on",
  '''w = cq.Workplane("XY").circle(20).circle(8.5).extrude(4)
result = w.cut(cq.Workplane("XY").box(25, 17, 4, centered=(False, True, False)))''',
  bbox_range=[[39.5, 40.5], [31, 40.5], [3.8, 4.2]], vol=[2800, 3500])

R("S349", "simple", "H shaped plate: two side bars 100 long 20 wide, joined by a middle bar 20 wide, total width 80, 8mm thick",
  '''result = cq.Workplane("XY").rect(20, 100).extrude(8).translate((-30, 0, 0)).union(
    cq.Workplane("XY").rect(20, 100).extrude(8).translate((30, 0, 0))).union(cq.Workplane("XY").rect(60, 20).extrude(8))''',
  bbox="auto", bbox_tol=0.3, vol=0.015)

R("S350", "simple", "50mm cube but one corner cut off flat, the cut goes 20 along each of the three edges from that corner",
  '''c = cq.Workplane("XY").box(50, 50, 50, centered=False)
pts = [cq.Vector(50, 50, 50), cq.Vector(30, 50, 50), cq.Vector(50, 30, 50), cq.Vector(50, 50, 30)]
faces = [cq.Face.makeFromWires(cq.Wire.makePolygon([pts[a], pts[b], pts[c]], close=True)) for a, b, c in ((0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3))]
tet = cq.Solid.makeSolid(cq.Shell.makeShell(faces))
result = c.cut(cq.Workplane("XY").add(tet))''',
  bbox="auto", vol=0.01)

R("S351", "simple", "round bar 20 dia 60 long, with flats on two opposite sides, 16 across the flats, whole length",
  '''result = cq.Workplane("XY").circle(10).extrude(60).intersect(cq.Workplane("XY").box(16, 30, 60, centered=(True, True, False)))''',
  bbox="auto", vol=0.015)

R("S352", "simple", "rod 10 thick, 70 long, with a ball 16 dia on one end",
  '''result = cq.Workplane("XY").circle(5).extrude(70).union(cq.Workplane("XY").sphere(8).translate((0, 0, 70)))''',
  bbox_range=[[15.5, 16.5], [15.5, 16.5], [75, 87]], vol=[7000, 7800])

R("S353", "simple", "half circle plate, 100 across, 6 thick, a 10mm hole in the middle of the straight edge, 15 in from it",
  '''p = cq.Workplane("XY").circle(50).extrude(6).intersect(cq.Workplane("XY").box(100, 50, 6, centered=(True, False, False)))
result = p.cut(cq.Workplane("XY").center(0, 15).circle(5).extrude(6))''',
  bbox="auto", bbox_tol=0.3, holes=[{"d": 10, "count": 1}], vol=0.015)

R("S354", "simple", "oval tube, outside 60 by 30, 2.5 wall, 80 long",
  '''result = cq.Workplane("XY").ellipse(30, 15).extrude(80).cut(cq.Workplane("XY").ellipse(27.5, 12.5).extrude(80))''',
  bbox="auto", vol=0.02)

R("S356", "simple", "split sleeve, tube 22 out 18 in, 50 long, with a 3mm slot along the whole length on one side",
  '''t = cq.Workplane("XY").circle(11).circle(9).extrude(50)
result = t.cut(cq.Workplane("XY").box(3, 15, 50, centered=(True, False, False)))''',
  bbox_range=[[21.5, 22.5], [21, 22.5], [49.5, 50.5]], vol=0.02)

R("S357", "simple", "block 60x60x40 with a square window 30x30 through it from the side",
  '''result = cq.Workplane("XY").box(60, 60, 40).cut(cq.Workplane("YZ").rect(30, 30).extrude(40, both=True))''',
  bbox="auto", vol=0.015)

R("S358", "simple", "plate 100 x 100 x 5 with a triangle hole in the middle, equal sides 50",
  '''tri = cq.Workplane("XY").polygon(3, 50 / math.cos(math.radians(30))).extrude(5)
result = cq.Workplane("XY").box(100, 100, 5, centered=(True, True, False)).cut(tri)''',
  bbox="auto", bbox_tol=0.3, vol=0.015)

R("S361", "simple", "hexagon plate 80 across corners, 6 thick, 6 holes 5mm one near each corner, on a 60 circle",
  '''h = cq.Workplane("XY").polygon(6, 80).extrude(6)
result = h.faces(">Z").workplane().polarArray(30, 0, 360, 6).hole(5)''',
  bbox="auto", bbox_tol=0.3, holes=[{"d": 5, "count": 6, "pcd": 60}], vol=0.015)

R("S363", "simple", "cylinder 30 dia 60 long, a 10mm blind hole 40 deep in one end, and a 5mm cross hole all the way through 20 from that end",
  '''c = cq.Workplane("XY").circle(15).extrude(60).faces(">Z").workplane().hole(10, 40)
result = c.cut(cq.Workplane("XZ").center(0, 40).circle(2.5).extrude(20, both=True))''',
  bbox="auto", holes=[{"d": 10, "count": 1}, {"d": 5, "count": 1}], vol=0.015)

R("S364", "simple", "tab plate 60 long 30 wide 5 thick, one end square the other end fully round, a 10 hole in the centre of the round",
  '''p = cq.Workplane("XY").box(45, 30, 5, centered=(False, True, False)).union(cq.Workplane("XY").center(45, 0).circle(15).extrude(5))
result = p.cut(cq.Workplane("XY").center(45, 0).circle(5).extrude(5))''',
  bbox="auto", bbox_tol=0.3, holes=[{"d": 10, "count": 1}], vol=0.015)

R("S365", "simple", "sphere 50 with the bottom cut flat so it stands, cut 5mm off",
  '''result = cq.Workplane("XY").sphere(25).intersect(cq.Workplane("XY").box(60, 60, 60, centered=(True, True, False)).translate((0, 0, -20)))''',
  bbox="auto", vol=0.015)

R("S367", "simple", "pentagon prism, sides 30, 20 high",
  '''r = 30 / (2 * math.sin(math.pi / 5))
result = cq.Workplane("XY").polygon(5, 2 * r).extrude(20)''',
  bbox="auto", vol=0.015)

R("S368", "simple", "T slot nut for 8mm slot, simple: bottom part 16 wide 4 high, top part 8 wide 4 high, 20 long, with a 5mm hole through the middle",
  '''n = cq.Workplane("XY").box(20, 16, 4, centered=(True, True, False)).union(
    cq.Workplane("XY").box(20, 8, 4, centered=(True, True, False)).translate((0, 0, 4)))
result = n.cut(cq.Workplane("XY").circle(2.5).extrude(8))''',
  bbox="auto", bbox_tol=0.3, holes=[{"d": 5, "count": 1}], vol=0.02)

R("S369", "simple", "vent plate 150 x 100 x 3, 5 slots 80 long 8 wide with round ends, side by side 15 apart",
  '''result = cq.Workplane("XY").box(150, 100, 3).cut(cq.Workplane("XY").rarray(1, 15, 1, 5).slot2D(80, 8).extrude(3, both=True))''',
  bbox="auto", bbox_tol=0.3, vol=0.015)

R("S371", "simple", "window shape: frame 80 x 120 outside, bars 8 wide, one bar across the middle and one up the middle, 10 thick",
  '''f = cq.Workplane("XY").rect(80, 120).rect(64, 104).extrude(10)
result = f.union(cq.Workplane("XY").rect(8, 110).extrude(10)).union(cq.Workplane("XY").rect(70, 8).extrude(10))''',
  bbox="auto", vol=0.015)

R("S373", "simple", "cylinder 40 dia, 60 tall at one side, the top cut off at 30 degree slope",
  '''c = cq.Workplane("XY").circle(20).extrude(100)
tn = math.tan(math.radians(30))
cutter = cq.Workplane("XZ").polyline([(-25, 60 + 5 * tn), (25, 60 - 45 * tn), (25, 150), (-25, 150)]).close().extrude(30, both=True)
result = c.cut(cutter)''',
  bbox_range=[[39.5, 40.5], [39.5, 40.5], [59.5, 60.5]], vol=0.015)

R("S374", "simple", "tube 30 out 24 in, 40 long, both inside edges countersunk 1.5 x 45",
  '''t = cq.Workplane("XY").circle(15).circle(12).extrude(40)
result = t.edges(cq.selectors.RadiusNthSelector(0)).chamfer(1.5)''',
  bbox="auto", vol=0.02)

R("S376", "simple", "a triangle plate with the 3 sides 80 each, 6 thick, a 8mm hole near each corner, 15 in from the corner along the middle line",
  '''R0 = 80 / math.sqrt(3)
t = cq.Workplane("XY").polygon(3, 2 * R0).extrude(6)
result = t.faces(">Z").workplane().polarArray(R0 - 15, 0, 360, 3).hole(8)''',
  bbox="auto", bbox_tol=0.3, holes=[{"d": 8, "count": 3}], vol=0.015)

R("S380", "simple", "round rod 16 dia, 120 long, pointed on one end like a pencil, the cone part 20 long",
  '''r = cq.Workplane("XY").circle(8).extrude(100)
result = r.union(cq.Workplane("XY").add(cq.Solid.makeCone(8, 0, 20, cq.Vector(0, 0, 100))))''',
  bbox="auto", vol=0.015)

R("S382", "simple", "half pipe, 50 outside dia 3 wall, 200 long, cut along the middle",
  '''t = cq.Workplane("XY").circle(25).circle(22).extrude(200)
result = t.intersect(cq.Workplane("XY").box(60, 30, 200, centered=(True, False, False)))''',
  bbox="auto", vol=0.015)

R("S384", "simple", "rectangle bar 30 x 10, 250 long, with 10 holes of 6mm through the 10mm side, 25 apart",
  '''b = cq.Workplane("XY").box(250, 30, 10)
result = b.faces(">Z").workplane().rarray(25, 1, 10, 1).hole(6)''',
  bbox="auto", bbox_tol=0.3, holes=[{"d": 6, "count": 10, "spread": [0, 225]}], vol=0.015)

R("S386", "simple", "slab 200 x 150 x 12, all 4 corners cut at 45 degree, 20mm",
  '''result = cq.Workplane("XY").box(200, 150, 12).edges("|Z").chamfer(20)''',
  bbox="auto", bbox_tol=0.3, vol=0.015)

R("S388", "simple", "square rod 15 x 15, 90 long, every long edge rounded 3",
  '''result = cq.Workplane("XY").rect(15, 15).extrude(90).edges("|Z").fillet(3)''',
  bbox="auto", vol=0.015)

R("S390", "simple", "base plate 160 x 100 x 10 with 4 holes 10mm, 15 in from both sides at every corner, and a 60 x 30 rectangular cut out in the middle",
  '''p = cq.Workplane("XY").box(160, 100, 10).faces(">Z").workplane().rect(130, 70, forConstruction=True).vertices().hole(10)
result = p.cut(cq.Workplane("XY").rect(60, 30).extrude(10, both=True))''',
  bbox="auto", bbox_tol=0.3, holes=[{"d": 10, "count": 4, "spread": [130, 70]}], vol=0.015)

R("S391", "simple", "flat ring with 3 ears: ring 50 out 30 in, 5 thick, and 3 round ears 14 dia sticking out, centres on a 60 circle, each with a 5mm hole",
  '''r = cq.Workplane("XY").circle(25).circle(15).extrude(5)
ears = cq.Workplane("XY").polarArray(30, 90, 360, 3).circle(7).extrude(5)
r = r.union(ears)
result = r.cut(cq.Workplane("XY").polarArray(30, 90, 360, 3).circle(2.5).extrude(5))''',
  bbox_range=[[64, 68], [56, 62], [4.8, 5.2]], holes=[{"d": 5, "count": 3, "pcd": 60}, {"d": 30, "count": 1}])

R("S392", "simple", "Cube 25mm with a ball 25 on top of it, the ball centre sitting on the top face",
  '''result = cq.Workplane("XY").box(25, 25, 25, centered=(True, True, False)).union(cq.Workplane("XY").sphere(12.5).translate((0, 0, 25)))''',
  bbox="auto", vol=0.015)

R("S393", "simple", "plate 80x30x8, two counterbored holes 6.6 with 11 dia 6.4 deep heads, 50 apart",
  '''result = cq.Workplane("XY").box(80, 30, 8).faces(">Z").workplane().pushPoints([(-25, 0), (25, 0)]).cboreHole(6.6, 11, 6.4)''',
  bbox="auto", bbox_tol=0.3, holes=[{"d": 6.6, "count": 2, "tol": 0.2, "spread": [0, 50]}, {"d": 11, "count": 2}], vol=0.02)

R("S395", "simple", "block 50 long, 30 wide, 25 tall with a V groove 90 degree across the top, 8 deep, going the 30 way",
  '''b = cq.Workplane("XY").box(50, 30, 25, centered=(True, True, False))
result = b.cut(cq.Workplane("XZ").polyline([(-8, 25), (8, 25), (0, 17)]).close().extrude(20, both=True))''',
  bbox="auto", vol=0.015)

R("S398", "simple", "A cylinder, 1 cm across and 1 metre long.",
  '''result = cq.Workplane("XY").circle(5).extrude(1000)''',
  bbox="auto", vol=0.015)

R("S399", "simple", "box 120 x 80 x 60, closed, hollow inside with 3 mm walls all around",
  '''result = cq.Workplane("XY").box(120, 80, 60).cut(cq.Workplane("XY").box(114, 74, 54))''',
  bbox="auto", vol=0.015)

R("S320", "simple", "rivet look-alike: round head that's half a ball 12 dia, on a shank 6 dia and 20 long",
  '''result = cq.Workplane("XY").sphere(6).intersect(cq.Workplane("XY").box(14, 14, 7, centered=(True, True, False))).union(
    cq.Workplane("XY").circle(3).extrude(-20))''',
  bbox="auto", vol=0.02)

R("S322", "simple", "square bar 20x20, 100 long, at one end it tapers down to 10x10 over the last 30 mm",
  '''result = cq.Workplane("XY").rect(20, 20).extrude(70).faces(">Z").workplane().rect(20, 20).workplane(offset=30).rect(10, 10).loft()''',
  bbox="auto", vol=0.015)

R("S323", "simple", "plate 100 by 60, 5 thick, with a U notch cut into the middle of one long edge, notch 40 wide and 30 deep, square corners",
  '''result = cq.Workplane("XY").box(100, 60, 5).cut(cq.Workplane("XY").box(40, 30, 5).translate((0, 15, 0)))''',
  bbox="auto", bbox_tol=0.3, vol=0.015)

R("S326", "simple", "like a test tube: 20 outside, 1.5 wall, 100 long in total, the closed end is round like half a ball",
  '''o = cq.Workplane("XY").circle(10).extrude(90).union(cq.Workplane("XY").sphere(10))
i = cq.Workplane("XY").circle(8.5).extrude(91).union(cq.Workplane("XY").sphere(8.5))
result = o.cut(i).translate((0, 0, 10))''',
  bbox="auto", vol=0.02)

R("S334", "simple", "house shape block: 80 long, 40 wide, walls 20 high and then a roof going up to a ridge 15 higher along the 80 length",
  '''result = cq.Workplane("YZ").polyline([(-20, 0), (20, 0), (20, 20), (0, 35), (-20, 20)]).close().extrude(40, both=True)''',
  bbox="auto", vol=0.015)

R("S335", "simple", "block 60 x 40 x 20, one long top edge chamfered 10 x 10, and a 8mm hole through it the 60 way",
  '''b = cq.Workplane("XY").box(60, 40, 20).edges("|X and >Y and >Z").chamfer(10)
result = b.cut(cq.Workplane("YZ").center(-5, -3).circle(4).extrude(40, both=True))''',
  bbox="auto", holes=[{"d": 8, "count": 1}], vol=0.02)

R("S336", "simple", "a little stack: round disc 40 dia 10 thick, a cube 20 on top of it, and a ball 20 dia on top of the cube, all centred and touching",
  '''result = (cq.Workplane("XY").circle(20).extrude(10)
          .union(cq.Workplane("XY").box(20, 20, 20, centered=(True, True, False)).translate((0, 0, 10)))
          .union(cq.Workplane("XY").sphere(10).translate((0, 0, 39.5))))''',
  bbox_range=[[39.5, 40.5], [39.5, 40.5], [49, 50.5]], vol=[24000, 25200])

R("S338", "simple", "cylinder 50 dia and 40 tall with 4 flats cut on the side so it is 40 across the flats, like a square with round corners",
  '''result = cq.Workplane("XY").circle(25).extrude(40).intersect(cq.Workplane("XY").box(40, 40, 40, centered=(True, True, False)))''',
  bbox="auto", vol=0.015)

R("S344", "simple", "plate 100 x 80 x 3 with a row of 6 square holes 10x10 along the middle, 15 apart centre to centre",
  '''result = cq.Workplane("XY").box(100, 80, 3).cut(cq.Workplane("XY").rarray(15, 1, 6, 1).rect(10, 10).extrude(3, both=True))''',
  bbox="auto", bbox_tol=0.3, vol=0.015)

R("S345", "simple", "stepped pyramid from 3 squares stacked, 90 then 60 then 30 square, each one 10 thick, centred",
  '''result = (cq.Workplane("XY").box(90, 90, 10, centered=(True, True, False))
          .union(cq.Workplane("XY").box(60, 60, 10, centered=(True, True, False)).translate((0, 0, 10)))
          .union(cq.Workplane("XY").box(30, 30, 10, centered=(True, True, False)).translate((0, 0, 20))))''',
  bbox="auto", vol=0.015)

R("S347", "simple", "diamond shape plate, the diagonals 80 and 50, 5 thick, 10mm hole in the middle",
  '''result = cq.Workplane("XY").polyline([(40, 0), (0, 25), (-40, 0), (0, -25)]).close().extrude(5).faces(">Z").workplane().hole(10)''',
  bbox="auto", bbox_tol=0.3, holes=[{"d": 10, "count": 1}], vol=0.015)

R("S355", "simple", "cylinder 40 dia 25 tall, a slot 8 wide 10 deep straight across the top, and a 6 hole down through the middle",
  '''c = cq.Workplane("XY").circle(20).extrude(25).cut(cq.Workplane("XY").box(50, 8, 10, centered=(True, True, False)).translate((0, 0, 15)))
result = c.cut(cq.Workplane("XY").circle(3).extrude(25))''',
  bbox="auto", holes=[{"d": 6, "count": 1}], vol=0.015)

R("S359", "simple", "square plate 90 x 90, 4mm, with 8 holes of 6mm on a 70 circle",
  '''result = cq.Workplane("XY").box(90, 90, 4).faces(">Z").workplane().polarArray(35, 0, 360, 8).hole(6)''',
  bbox="auto", bbox_tol=0.3, holes=[{"d": 6, "count": 8, "pcd": 70}], vol=0.015)

R("S360", "simple", "brick 100x50x30, the 4 vertical edges chamfered 4, and a 20 hole through it along the 100 length",
  '''b = cq.Workplane("XY").box(100, 50, 30).edges("|Z").chamfer(4)
result = b.cut(cq.Workplane("YZ").circle(10).extrude(60, both=True))''',
  bbox="auto", holes=[{"d": 20, "count": 1}], vol=0.015)

R("S362", "simple", "domed washer: 24 dia, 2 thick at the edge, the top is a shallow dome 6 high in the middle, 8.5 hole through",
  '''Rs = (12 ** 2 + 4 ** 2) / (2 * 4)
w = cq.Workplane("XY").circle(12).extrude(6).intersect(cq.Workplane("XY").sphere(Rs).translate((0, 0, 6 - Rs)).union(
    cq.Workplane("XY").circle(12).extrude(2)))
result = w.cut(cq.Workplane("XY").circle(4.25).extrude(6))''',
  bbox="auto", bbox_tol=0.3, holes=[{"d": 8.5, "count": 1}], vol=0.03)

R("S366", "simple", "loaf shape: block 80 x 40 x 30, and on top a half cylinder 40 dia along the 80 length",
  '''result = cq.Workplane("XY").box(80, 40, 30, centered=(True, True, False)).union(
    cq.Workplane("YZ").center(0, 30).circle(20).extrude(40, both=True)).intersect(cq.Workplane("XY").box(90, 50, 60, centered=(True, True, False)))''',
  bbox="auto", vol=0.015)

R("S370", "simple", "block 120 x 60 x 30 with two pockets on top: a round one 40 dia 20 deep and a square one 35 x 35 15 deep, their centres 60 apart",
  '''b = cq.Workplane("XY").box(120, 60, 30, centered=(True, True, False))
b = b.cut(cq.Workplane("XY").workplane(offset=10).center(-30, 0).circle(20).extrude(20))
result = b.cut(cq.Workplane("XY").workplane(offset=15).center(30, 0).rect(35, 35).extrude(15))''',
  bbox="auto", holes=[{"d": 40, "count": 1}], vol=0.015)

R("S372", "simple", "little bridge: block 80 wide 50 tall 20 thick, with an arch opening at the bottom middle 40 wide and 30 high with a round top",
  '''b = cq.Workplane("XZ").rect(80, 50).extrude(10, both=True).translate((0, 0, 25))
o = cq.Workplane("XZ").center(0, 5).rect(40, 10).extrude(15, both=True).union(cq.Workplane("XZ").center(0, 10).circle(20).extrude(15, both=True))
result = b.cut(o)''',
  bbox="auto", vol=0.015)

R("S375", "simple", "block 60 x 30 x 20 with a half round groove 16 dia along the top, the 60 way, centred",
  '''result = cq.Workplane("XY").box(60, 30, 20, centered=(True, True, False)).cut(cq.Workplane("YZ").center(0, 20).circle(8).extrude(35, both=True))''',
  bbox="auto", vol=0.015)

R("S377", "simple", "square bar 12 x 12, 100 long, with a round pin 8 dia 15 long on each end",
  '''result = cq.Workplane("XY").rect(12, 12).extrude(100).union(cq.Workplane("XY").circle(4).extrude(-15)).union(
    cq.Workplane("XY").workplane(offset=100).circle(4).extrude(15))''',
  bbox="auto", vol=0.015)

R("S378", "simple", "block 50x50x20, a 30 hole through it the 20 way, and an 8mm hole from one side going in until it meets the big hole",
  '''b = cq.Workplane("XY").box(50, 50, 20).faces(">Z").workplane().hole(30)
result = b.cut(cq.Workplane("YZ").circle(4).extrude(26))''',
  bbox="auto", holes=[{"d": 30, "count": 1}, {"d": 8, "count": 1}], vol=0.015)

R("S379", "simple", "hexagon 30 across flats and 10 high, standing on a round flange 40 dia 3 thick, a 16 hole through both",
  '''h = cq.Workplane("XY").circle(20).extrude(3).union(cq.Workplane("XY").workplane(offset=3).polygon(6, 30 / math.cos(math.radians(30))).extrude(10))
result = h.cut(cq.Workplane("XY").circle(8).extrude(13))''',
  bbox="auto", holes=[{"d": 16, "count": 1}], vol=0.015)

R("S381", "simple", "plate 120 x 40 x 6, a 30 hole at one end and a 15 hole at the other, 80 between the centres",
  '''result = cq.Workplane("XY").box(120, 40, 6).cut(cq.Workplane("XY").center(-40, 0).circle(15).extrude(6, both=True)).cut(
    cq.Workplane("XY").center(40, 0).circle(7.5).extrude(6, both=True))''',
  bbox="auto", bbox_tol=0.3, holes=[{"d": 30, "count": 1}, {"d": 15, "count": 1}], vol=0.015)

R("S383", "simple", "a cylinder 30 dia 40 long cut in half the long way, with a 10 hole through the flat face in the middle",
  '''c = cq.Workplane("XY").circle(15).extrude(40).intersect(cq.Workplane("XY").box(40, 20, 40, centered=(True, False, False)))
result = c.cut(cq.Workplane("XZ").center(0, 20).circle(5).extrude(-20))''',
  bbox="auto", holes=[{"d": 10, "count": 1}], vol=0.015)

R("S385", "simple", "round base 60 dia 10 thick, with a square post 20 x 20 standing 15 tall in the middle",
  '''result = cq.Workplane("XY").circle(30).extrude(10).union(cq.Workplane("XY").box(20, 20, 25, centered=(True, True, False)))''',
  bbox="auto", vol=0.015)

R("S387", "simple", "cylinder 35 dia 45 tall with a 20mm hole going across it from the side, the hole centre 25 up from the bottom",
  '''result = cq.Workplane("XY").circle(17.5).extrude(45).cut(cq.Workplane("YZ").center(0, 25).circle(10).extrude(20, both=True))''',
  bbox="auto", holes=[{"d": 20, "count": 1}], vol=0.015)

R("S389", "simple", "hourglass: 40 dia at the bottom and top, narrowing straight to a 10 dia neck in the middle, 60 tall",
  '''result = cq.Workplane("XZ").polyline([(0, 0), (20, 0), (5, 30), (20, 60), (0, 60)]).close().revolve(360, (0, 0, 0), (0, 1, 0))''',
  bbox="auto", vol=0.015)

R("S394", "simple", "disc 70 dia 8 thick, a 30 x 30 square hole in the middle, and four 6mm holes on a 52 circle",
  '''d = cq.Workplane("XY").circle(35).extrude(8).cut(cq.Workplane("XY").rect(30, 30).extrude(8))
result = d.faces(">Z").workplane().polarArray(26, 45, 360, 4).hole(6)''',
  bbox="auto", bbox_tol=0.3, holes=[{"d": 6, "count": 4, "pcd": 52}], vol=0.015)

R("S396", "simple", "rod 15 dia 100 long with a slot through it, 4 wide 25 long, going right through the rod, slot centre 20 from one end",
  '''r = cq.Workplane("XY").circle(7.5).extrude(100)
result = r.cut(cq.Workplane("XZ").center(0, 80).slot2D(25, 4, 90).extrude(10, both=True))''',
  bbox="auto", vol=0.015)

R("S397", "simple", "plate shaped like a running track (two straight sides and round ends), 90 long, 40 wide, 4 thick",
  '''result = cq.Workplane("XY").slot2D(90, 40).extrude(4)''',
  bbox="auto", bbox_tol=0.3, vol=0.015)

R("S400", "simple", "tube 50 outside 44 inside, 120 long, with a row of 5 holes 8mm through one side wall only, 20 apart, centred",
  '''t = cq.Workplane("XY").circle(25).circle(22).extrude(120)
result = t.cut(cq.Workplane("XZ").pushPoints([(0, 20 + 20 * i) for i in range(5)]).circle(4).extrude(-30))''',
  bbox="auto", holes=[{"d": 8, "count": 5, "spread": [0, 80]}, {"d": 44, "count": 1}], vol=0.015)
