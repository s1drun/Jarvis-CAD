import cadquery as cq
result = cq.Workplane("XY").box(100, 100, 4).cut(cq.Workplane("XY").box(60, 60, 4).rotate((0, 0, 0), (0, 0, 1), 45))
