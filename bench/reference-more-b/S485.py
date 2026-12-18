import cadquery as cq
r = cq.Workplane("XY").box(50, 50, 10, centered=(True, True, False)).union(cq.Workplane("XY").circle(15).extrude(20))
result = r.cut(cq.Workplane("XY").circle(5).extrude(20))
