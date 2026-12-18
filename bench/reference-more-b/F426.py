import cadquery as cq
r = cq.Workplane("XY").box(60, 20, 12, centered=(True, True, False))
pts = [(x, y) for x in (-20, -10, 0, 10, 20) for y in (-5, 5)]
r = r.cut(cq.Workplane("XY").workplane(offset=4).pushPoints(pts).circle(2.5).extrude(8))
result = r
