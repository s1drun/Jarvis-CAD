import cadquery as cq
r = cq.Workplane("XY").box(50, 50, 3)
r = r.faces(">Z").workplane().hole(12)
r = r.faces(">Z").workplane().polarArray(12.5, 45, 360, 4).hole(3.2)
r = r.faces(">Z").workplane().rect(40, 40, forConstruction=True).vertices().hole(3.5)
result = r
