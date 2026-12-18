import cadquery as cq
result = cq.Workplane("XY").circle(60).extrude(4).faces(">Z").workplane().polarArray(45, 0, 360, 8).hole(10)
