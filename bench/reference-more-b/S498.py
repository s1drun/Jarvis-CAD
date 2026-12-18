import cadquery as cq
result = cq.Workplane("XY").box(90, 90, 5).faces(">Z").workplane().rarray(30, 30, 3, 3).hole(12)
