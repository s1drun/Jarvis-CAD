import cadquery as cq
r = cq.Workplane("XY").circle(12.5).extrude(60).union(cq.Workplane("XY").workplane(offset=28.5).circle(16).extrude(3))
result = r.cut(cq.Workplane("XY").circle(10.5).extrude(60))
