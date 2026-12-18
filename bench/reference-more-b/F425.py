import cadquery as cq
r = cq.Workplane("XY").circle(9).circle(4).extrude(12)
r = r.cut(cq.Workplane("YZ").center(0, 6).circle(1.65).extrude(10))
result = r
