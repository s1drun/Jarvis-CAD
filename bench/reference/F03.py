import cadquery as cq
result = cq.Workplane("XY").circle(10).circle(4).extrude(10)
