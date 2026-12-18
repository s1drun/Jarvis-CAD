import cadquery as cq
r = cq.Workplane("XY").box(100, 40, 30, centered=(True, True, False)).edges("|X and >Z and <Y").chamfer(5)
pts = [(x, y) for x in (-36, -18, 0, 18, 36) for y in (-10, 10)]
r = r.cut(cq.Workplane("XY").workplane(offset=10).pushPoints(pts).circle(3.25).extrude(20))
result = r
