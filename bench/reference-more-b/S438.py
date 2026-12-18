import cadquery as cq
r = cq.Workplane("XY").circle(8).extrude(120).edges().chamfer(2)
result = r.cut(cq.Workplane("XY").workplane(offset=59).circle(8).circle(7).extrude(2))
