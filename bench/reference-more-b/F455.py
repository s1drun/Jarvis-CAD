import cadquery as cq
r = cq.Workplane("XY").circle(35).extrude(3).union(cq.Workplane("XY").circle(18).extrude(18))
result = r.cut(cq.Workplane("XY").circle(15).extrude(18))
