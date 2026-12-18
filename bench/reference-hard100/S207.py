import cadquery as cq
rod = cq.Workplane("XY").circle(6).extrude(138).translate((0, 0, 6))
ends = cq.Workplane("XY").sphere(6).translate((0, 0, 6)).union(cq.Workplane("XY").sphere(6).translate((0, 0, 144)))
result = rod.union(ends)
