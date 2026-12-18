import cadquery as cq
a = cq.Workplane("XY").circle(8.5).extrude(10)
b = cq.Workplane("XY").center(14, 0).circle(6.5).extrude(10)
r = a.union(b)
r = r.cut(cq.Workplane("XY").circle(6).extrude(10)).cut(cq.Workplane("XY").center(14, 0).circle(4).extrude(10))
result = r
