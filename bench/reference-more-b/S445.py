import cadquery as cq
result = cq.Workplane("XY").polygon(5, 60).extrude(5)
