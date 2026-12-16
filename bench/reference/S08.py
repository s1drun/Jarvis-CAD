import cadquery as cq
result = cq.Workplane("XY").box(50, 50, 50).edges().fillet(5)
