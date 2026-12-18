import cadquery as cq
r = cq.Workplane("XY").circle(20).circle(15).extrude(3)
result = r.intersect(cq.Workplane("XY").box(50, 30, 3, centered=(True, False, False)))
