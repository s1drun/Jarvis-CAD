import cadquery as cq
result = cq.Workplane("XY").box(200, 20, 2).faces(">Z").workplane().rarray(20, 1, 9, 1).hole(4)
