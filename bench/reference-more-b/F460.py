import cadquery as cq
r = cq.Workplane("XY").box(60, 40, 8, centered=(True, True, False)).faces(">Z").edges().chamfer(1)
r = r.cut(cq.Workplane("XY").circle(3.25).extrude(8)).cut(cq.Workplane("XY").circle(6).extrude(4))
result = r
