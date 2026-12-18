import cadquery as cq
r = cq.Workplane("XY").box(100, 50, 30, centered=(True, True, False))
result = r.cut(cq.Workplane("XY").cylinder(100, 20, direct=(1, 0, 0)).translate((0, 0, 30)))
