import cadquery as cq
result = cq.Workplane("XY").box(60, 40, 30).edges("|Z").fillet(5).faces(">Z").edges().fillet(2)
