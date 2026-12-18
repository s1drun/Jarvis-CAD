import cadquery as cq
r = cq.Workplane("XY").circle(10).extrude(15)
d = cq.Workplane("XY").circle(3).extrude(12).intersect(cq.Workplane("XY").center(-0.75, 0).rect(4.5, 6).extrude(12))
r = r.cut(d).cut(cq.Workplane("XY").box(11, 1, 1, centered=(False, True, False)).translate((0, 0, 14)))
result = r
