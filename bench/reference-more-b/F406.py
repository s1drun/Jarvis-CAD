import cadquery as cq
r = cq.Workplane("XY").box(30, 20, 15)
r = r.cut(cq.Workplane("XY").cylinder(40, 2, direct=(1, 0, 0)))
r = r.cut(cq.Workplane("XY").pushPoints([(-10, 5.5), (10, 5.5)]).circle(1.6).extrude(10, both=True))
result = r
