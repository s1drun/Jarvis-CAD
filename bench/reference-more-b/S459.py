import cadquery as cq
R = (50 ** 2 + 30 ** 2) / 60
result = cq.Workplane("XY").sphere(R).translate((0, 0, 30 - R)).intersect(cq.Workplane("XY").box(120, 120, 40, centered=(True, True, False)))
