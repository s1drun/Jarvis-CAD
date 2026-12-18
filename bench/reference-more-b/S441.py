import cadquery as cq
result = cq.Workplane("XY").circle(16).circle(14).extrude(1000)
