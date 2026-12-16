import cadquery as cq
result = cq.Workplane("XY").box(80, 50, 5).faces(">Z").workplane().rect(64, 34, forConstruction=True).vertices().hole(5)
