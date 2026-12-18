import cadquery as cq
result = cq.Workplane("XY").box(150, 100, 5).faces(">Z").workplane().rarray(25, 25, 5, 3).hole(8)
