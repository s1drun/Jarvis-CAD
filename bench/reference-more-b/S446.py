import cadquery as cq
r = cq.Workplane("XY").circle(30).extrude(30)
r = r.cut(cq.Workplane("XY").box(70, 6, 5).translate((0, 0, 27.5))).cut(cq.Workplane("XY").box(6, 70, 5).translate((0, 0, 27.5)))
result = r
