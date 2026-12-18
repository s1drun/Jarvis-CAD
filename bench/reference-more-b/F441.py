import cadquery as cq
r = cq.Workplane("XY").box(70, 40, 4)
r = r.cut(cq.Workplane("XY").pushPoints([(-28, 0), (28, 0)]).rect(4, 20).extrude(2, both=True))
r = r.faces(">Z").workplane().rect(40, 25, forConstruction=True).vertices().hole(4)
result = r
