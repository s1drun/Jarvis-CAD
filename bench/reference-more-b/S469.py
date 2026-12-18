import cadquery as cq
r = cq.Workplane("XY").circle(35).extrude(15)
result = r.cut(cq.Workplane("XY").rect(30, 6).extrude(15)).cut(cq.Workplane("XY").rect(6, 30).extrude(15))
