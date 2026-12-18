import cadquery as cq
r = cq.Workplane("XY").circle(25).extrude(15).edges().fillet(5)
r = r.cut(cq.Workplane("XY").circle(15).extrude(4)).cut(cq.Workplane("XY").workplane(offset=11).circle(15).extrude(4))
r = r.cut(cq.Workplane("XY").circle(1.5).extrude(15))
result = r
