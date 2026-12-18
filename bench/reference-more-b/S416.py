import cadquery as cq
result = cq.Workplane("XY").circle(12.5).circle(7.15).extrude(4)
