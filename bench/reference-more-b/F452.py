import cadquery as cq
r = cq.Workplane("XY").circle(6).extrude(2).union(cq.Workplane("XY").circle(3).extrude(42))
for z in (39, 34, 29, 24, 19):
    r = r.cut(cq.Workplane("XY").cylinder(10, 0.75, direct=(1, 0, 0)).translate((0, 0, z)))
result = r
