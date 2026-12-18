import cadquery as cq
cyl = cq.Workplane("XY").circle(15).extrude(40)
result = cyl.cut(cq.Workplane("XY").box(40, 10, 40, centered=(True, False, False)).translate((0, 12, 0)))
