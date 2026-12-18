import cadquery as cq
r = cq.Workplane("XY").box(100, 40, 5)
result = r.cut(cq.Workplane("XY").pushPoints([(-20, 0), (0, 0), (20, 0)]).slot2D(30, 6, 90).extrude(2.5, both=True))
