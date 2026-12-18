import cadquery as cq
body = cq.Workplane("XY").workplane(offset=8.5).circle(8.5).extrude(26.5).union(cq.Workplane("XY").sphere(8.5).translate((0, 0, 8.5)))
result = body.cut(cq.Workplane("XY").workplane(offset=5).circle(6).extrude(30))
