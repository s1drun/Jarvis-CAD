import cadquery as cq
shelf = cq.Workplane("XY").box(150, 80, 4, centered=(True, False, False))
lip = cq.Workplane("XY").box(150, 3, 10, centered=(True, False, False)).translate((0, 77, 4))
back = cq.Workplane("XY").box(150, 4, 54, centered=(True, False, False))
r = shelf.union(lip).union(back)
r = r.cut(cq.Workplane("XY").pushPoints([(-50, 2, 34), (50, 2, 34)]).cylinder(10, 2.5, direct=(0, 1, 0)))
result = r
