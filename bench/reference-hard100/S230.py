import cadquery as cq
result = cq.Workplane("XY").circle(25).extrude(2).faces(">Z").workplane().center(0, 21).hole(3)
