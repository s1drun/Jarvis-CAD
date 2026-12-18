import cadquery as cq
shell = cq.Workplane("XY").sphere(25).cut(cq.Workplane("XY").sphere(22))
result = shell.cut(cq.Workplane("XY").circle(5).extrude(30))
