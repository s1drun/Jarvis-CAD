import cadquery as cq
w = cq.Workplane("XY").circle(27).extrude(32).edges().fillet(8)
w = w.cut(cq.Workplane("XY").circle(11).extrude(7)).cut(cq.Workplane("XY").workplane(offset=25).circle(11).extrude(7))
result = w.cut(cq.Workplane("XY").circle(4).extrude(32))
