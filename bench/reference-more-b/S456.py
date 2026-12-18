import cadquery as cq
r = cq.Workplane("XY").circle(20).circle(17).extrude(100)
cutter = cq.Workplane("XY").box(200, 200, 200, centered=(True, True, False)).rotate((0, 0, 0), (0, 1, 0), 45).translate((-20, 0, 100))
result = r.cut(cutter)
