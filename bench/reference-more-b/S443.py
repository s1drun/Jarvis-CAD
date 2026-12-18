import cadquery as cq
result = cq.Workplane("XY").circle(50).extrude(10).union(cq.Workplane("XY").circle(25).extrude(30))
