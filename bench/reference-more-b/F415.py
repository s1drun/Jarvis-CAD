import cadquery as cq
r = cq.Workplane("XY").slot2D(80, 25).extrude(4)
r = r.cut(cq.Workplane("XY").pushPoints([(-32, 0), (32, 0)]).slot2D(12, 5).extrude(4))
result = r
