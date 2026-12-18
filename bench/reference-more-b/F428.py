import cadquery as cq
result = cq.Workplane("XY").box(100, 10, 8).cut(cq.Workplane("XY").box(100, 1.8, 3).translate((0, 0, 2.5)))
