import cadquery as cq
r = cq.Workplane("XY").box(85, 60, 6).edges("|Z").fillet(8)
r = r.faces(">Z").workplane().rect(54, 41, forConstruction=True).vertices().hole(5.5)
result = r
