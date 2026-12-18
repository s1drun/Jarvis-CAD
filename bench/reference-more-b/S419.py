import cadquery as cq
result = cq.Workplane("XY").box(520, 110, 3).edges("|Z").fillet(10)
