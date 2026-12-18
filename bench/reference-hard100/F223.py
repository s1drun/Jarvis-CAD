import cadquery as cq
plate = cq.Workplane("XY").box(120, 120, 5)
plate = plate.faces(">Z").workplane().rect(75, 75, forConstruction=True).vertices().hole(4.5)
result = plate.faces(">Z").workplane().rect(100, 100, forConstruction=True).vertices().hole(5.5)
