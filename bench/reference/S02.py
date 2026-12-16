import cadquery as cq
result = cq.Workplane("XY").circle(15).circle(5).extrude(50)
