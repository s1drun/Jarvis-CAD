import cadquery as cq
r = cq.Workplane("XY").box(200, 80, 60, centered=(True, True, False))
r = r.cut(cq.Workplane("XY").box(55, 80, 22.5, centered=(True, True, False)).translate((0, 0, 37.5)))
r = r.cut(cq.Workplane("XY").cylinder(80, 27.5, direct=(0, 1, 0)).translate((0, 0, 37.5)))
result = r
