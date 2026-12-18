import cadquery as cq
r = cq.Workplane("XY").circle(15).extrude(40)
result = r.cut(cq.Workplane("XY").cylinder(40, 4, direct=(1, 0, 0)).translate((0, 0, 30)))
