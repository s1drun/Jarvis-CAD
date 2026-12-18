import cadquery as cq
result = cq.Workplane("XY").rect(12, 12).extrude(100).edges("|Z").fillet(3)
