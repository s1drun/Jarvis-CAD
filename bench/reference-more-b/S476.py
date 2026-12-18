import cadquery as cq
result = cq.Workplane("XY").sphere(30).intersect(cq.Workplane("XY").box(70, 70, 50))
