import cadquery as cq
r = cq.Workplane("XY").circle(13).extrude(28)
r = r.cut(cq.Workplane("XY").workplane(offset=3).circle(10.5).extrude(25))
r = r.cut(cq.Workplane("XY").circle(1).extrude(3))
r = r.cut(cq.Workplane("XY").polarArray(6, 0, 360, 6).circle(1).extrude(3))
result = r
