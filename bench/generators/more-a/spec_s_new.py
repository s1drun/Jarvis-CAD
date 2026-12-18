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
  bbox_range=[[39.5, 40.5], [39.5, 40.5], [49, 50.5]], vol=[20500, 21400])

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
