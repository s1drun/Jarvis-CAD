import cadquery as cq
r = cq.Workplane("XY").box(23, 13.5, 30, centered=(True, False, False))
r = r.cut(cq.Workplane("XY").box(20, 12, 30, centered=(True, False, False)).translate((0, 1.5, 0)))
r = r.cut(cq.Workplane("XY").cylinder(10, 2, direct=(0, 1, 0)).translate((0, 0, 15)))
result = r
