import cadquery as cq
result = cq.Workplane("XY").box(30, 30, 30).intersect(cq.Workplane("XY").sphere(20))
