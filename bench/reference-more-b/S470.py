import cadquery as cq
r = cq.Workplane("XY").circle(25).extrude(8)
result = r.cut(cq.Workplane("XY").polarArray(25, 15, 360, 12).circle(4).extrude(8))
