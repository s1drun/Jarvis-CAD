import cadquery as cq
body = cq.Workplane("XY").circle(10).extrude(40)
result = body.union(cq.Workplane("XY").sphere(10).translate((0, 0, 40)))
