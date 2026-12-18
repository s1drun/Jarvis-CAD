import cadquery as cq
result = cq.Workplane("XY").circle(7).circle(5.1).extrude(22)
