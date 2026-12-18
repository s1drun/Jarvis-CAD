import cadquery as cq
result = cq.Workplane("XY").box(70, 70, 6).edges("|Z").fillet(10).faces(">Z").workplane().hole(50)
