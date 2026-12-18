import cadquery as cq
result = cq.Workplane("XY").circle(100).circle(90).extrude(10)
