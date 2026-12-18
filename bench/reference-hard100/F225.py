import cadquery as cq
base = cq.Workplane("XY").box(20, 20, 3, centered=(True, True, False))
hump = cq.Workplane("XY").box(12, 20, 4, centered=(True, True, False)).translate((0, 0, 3))
tunnel = cq.Workplane("XY").box(6, 30, 2, centered=(True, True, False)).translate((0, 0, 3))
result = base.union(hump).cut(tunnel)
