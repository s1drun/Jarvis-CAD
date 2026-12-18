import cadquery as cq
r = cq.Workplane("XY").box(60, 60, 6)
result = r.cut(cq.Workplane("XY").rect(60, 60, forConstruction=True).vertices().circle(10).extrude(3, both=True))
