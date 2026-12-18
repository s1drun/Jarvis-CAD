import cadquery as cq
result = cq.Workplane("XY").sphere(50).cut(cq.Workplane("XY").sphere(48))
