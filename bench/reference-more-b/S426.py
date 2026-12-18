import cadquery as cq
result = cq.Workplane("XY").circle(25).extrude(50).cut(cq.Workplane("XY").sphere(20).translate((0, 0, 25)))
