import cadquery as cq
r = cq.Workplane("XY").circle(15).circle(7.5).extrude(10)
for a in (0, 120, 240):
    r = r.cut(cq.Workplane("XY").cylinder(10, 1.5, direct=(1, 0, 0)).translate((11, 0, 5)).rotate((0, 0, 0), (0, 0, 1), a))
result = r
