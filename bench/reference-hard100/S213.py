import cadquery as cq
cube = cq.Workplane("XY").box(40, 40, 40, centered=(True, True, False))
result = cube.cut(cq.Workplane("XY").sphere(15).translate((0, 0, 40)))
