import cadquery as cq
result = cq.Workplane("XY").box(60, 40, 30).cut(cq.Workplane("XY").box(20, 40, 10).translate((0, 0, 10)))
