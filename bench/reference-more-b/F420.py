import cadquery as cq
r = cq.Workplane("XY").box(80, 50, 2)
r = r.faces(">Z").workplane().rect(70, 40, forConstruction=True).vertices().hole(3.2)
r = r.faces(">Z").workplane().hole(12)
result = r
