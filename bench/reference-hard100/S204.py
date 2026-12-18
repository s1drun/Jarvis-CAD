import cadquery as cq
outer = cq.Workplane("XY").sphere(40)
inner = cq.Workplane("XY").sphere(37)
cutter = cq.Workplane("XY").box(100, 100, 50, centered=(True, True, False)).translate((0, 0, -50))
result = outer.cut(inner).cut(cutter)
