import cadquery as cq
r = cq.Workplane("XY").circle(75).extrude(20)
r = r.faces(">Z").workplane().hole(30)
r = r.faces(">Z").workplane().polarArray(50, 90, 360, 3).hole(30)
result = r
