import cadquery as cq
result = cq.Workplane("XY").box(100, 20, 10).union(cq.Workplane("XY").box(20, 100, 10))
