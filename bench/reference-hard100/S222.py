import cadquery as cq
result = cq.Workplane("XY").ellipse(50, 30).extrude(6)
