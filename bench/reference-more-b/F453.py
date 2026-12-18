import cadquery as cq
r = cq.Workplane("XY").box(155, 104, 50, centered=(True, True, False))
cells = [(-51 + 51 * i, -25.5 + 51 * j) for i in range(3) for j in range(2)]
r = r.cut(cq.Workplane("XY").workplane(offset=2).pushPoints(cells).rect(49, 49).extrude(48))
r = r.cut(cq.Workplane("XY").pushPoints(cells).circle(3).extrude(2))
result = r
