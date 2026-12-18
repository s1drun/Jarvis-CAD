import cadquery as cq
result = cq.Workplane("XY").circle(12.5).extrude(100).intersect(cq.Workplane("XY").rect(20, 20).extrude(100))
