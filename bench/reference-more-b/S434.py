import cadquery as cq
r = cq.Workplane("XY").circle(25).circle(20).extrude(20)
result = r.cut(cq.Workplane("XY").cylinder(60, 2.5, direct=(1, 0, 0)).translate((0, 0, 10)))
