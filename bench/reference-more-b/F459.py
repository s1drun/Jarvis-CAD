import cadquery as cq
r = cq.Workplane("XY").box(56, 36, 20, centered=(True, True, False))
r = r.cut(cq.Workplane("XY").box(52, 32, 18, centered=(True, True, False)).translate((0, 0, 2)))
r = r.cut(cq.Workplane("XY").cylinder(10, 4, direct=(1, 0, 0)).translate((-27, 0, 8)))
r = r.cut(cq.Workplane("XY").box(10, 12, 6).translate((27, 0, 8)))
result = r
