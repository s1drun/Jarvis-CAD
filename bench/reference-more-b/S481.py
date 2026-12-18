import cadquery as cq
result = cq.Workplane("XY").box(90, 50, 25).faces(">Z").workplane().cboreHole(12, 30, 5)
