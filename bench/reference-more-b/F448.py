import cadquery as cq
r = cq.Workplane("XY").box(80, 40, 3)
r = r.faces(">Z").workplane().pushPoints([(-20, 0), (20, 0)]).hole(12)
r = r.faces(">Z").workplane().rect(70, 30, forConstruction=True).vertices().hole(3.5)
result = r
