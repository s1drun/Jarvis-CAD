import cadquery as cq
result = cq.Workplane("XY").box(80, 40, 6).faces(">Z").workplane().slot2D(60, 8).cutThruAll()
