import cadquery as cq
base = cq.Workplane("XY").box(80, 20, 10, centered=(True, True, False))
post = cq.Workplane("XY").box(20, 20, 50, centered=(True, True, False)).translate((0, 0, 10))
result = base.union(post)
