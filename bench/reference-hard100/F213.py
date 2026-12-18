import cadquery as cq
outer = cq.Workplane("XY").box(43, 43, 24, centered=False)
table = cq.Workplane("XY").box(40, 40, 18, centered=False).translate((3, 3, 3))
result = outer.cut(table)
