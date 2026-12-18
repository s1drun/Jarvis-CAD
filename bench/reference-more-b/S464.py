import cadquery as cq
result = cq.Workplane("XY").circle(5).extrude(50).union(cq.Workplane("XY").sphere(10).translate((0, 0, 50)))
