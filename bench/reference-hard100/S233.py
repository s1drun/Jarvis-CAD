import cadquery as cq
result = cq.Workplane("XY").box(60, 40, 20).faces(">Z").workplane().rect(30, 20).cutBlind(-10)
