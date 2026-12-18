import cadquery as cq
r = cq.Workplane("XY").box(50, 30, 3).cut(cq.Workplane("XY").box(23, 12.5, 3))
r = r.faces(">Z").workplane().pushPoints([(-14, 0), (14, 0)]).hole(2)
result = r
