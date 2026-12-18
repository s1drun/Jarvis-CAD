import cadquery as cq
r = cq.Workplane("XY").box(40, 20, 2)
r = r.cut(cq.Workplane("XY").box(25, 3, 2))
r = r.faces(">Z").workplane().pushPoints([(-17, 0), (17, 0)]).hole(3)
result = r
