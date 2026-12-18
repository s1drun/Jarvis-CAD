import cadquery as cq
r = cq.Workplane("XY").box(40, 40, 3).cut(cq.Workplane("XY").cylinder(3, 18))
r = r.union(cq.Workplane("XY").box(38, 3, 3)).union(cq.Workplane("XY").box(3, 38, 3))
r = r.faces(">Z").workplane().rect(32, 32, forConstruction=True).vertices().hole(3.4)
result = r
