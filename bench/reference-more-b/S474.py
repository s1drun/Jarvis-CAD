import cadquery as cq
r = cq.Workplane("XY").circle(5).extrude(40).union(cq.Workplane("XY").workplane(offset=40).circle(7).extrude(4))
result = r.cut(cq.Workplane("XY").cylinder(20, 1, direct=(1, 0, 0)).translate((0, 0, 5)))
