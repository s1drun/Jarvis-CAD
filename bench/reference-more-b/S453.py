import cadquery as cq
r = cq.Workplane("XY").box(60, 30, 6).faces(">Z").workplane().pushPoints([(-20, 0), (20, 0)]).hole(8.5)
result = r.faces(">Z").workplane().hole(4)
