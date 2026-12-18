import cadquery as cq
result = cq.Workplane("XY").box(80, 50, 30).edges(">Z").fillet(8)
