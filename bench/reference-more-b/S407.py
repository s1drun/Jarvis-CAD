import cadquery as cq
result = cq.Workplane("XY").circle(12).extrude(3).union(cq.Workplane("XY").workplane(offset=3).circle(9).extrude(20))
