import cadquery as cq
result = cq.Workplane("XY").box(25.4, 50.8, 76.2).faces(">Z").workplane().hole(12.7)
