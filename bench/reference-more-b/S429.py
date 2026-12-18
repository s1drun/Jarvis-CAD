import cadquery as cq
result = cq.Workplane("XY").ellipse(30, 15).extrude(50)
