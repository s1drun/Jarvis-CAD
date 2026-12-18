import cadquery as cq
r = cq.Workplane("XY").circle(100).extrude(15).cut(cq.Workplane("XY").workplane(offset=3).circle(97).extrude(12))
r = r.cut(cq.Workplane("XY").polarArray(87, 45, 360, 4).circle(2.5).extrude(3))
r = r.cut(cq.Workplane("XY").circle(5).extrude(3))
result = r
