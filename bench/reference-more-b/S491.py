import cadquery as cq
r = cq.Workplane("XY").circle(25).circle(20).extrude(10)
result = r.cut(cq.Workplane("XY").box(30, 30, 10, centered=(False, False, False)))
