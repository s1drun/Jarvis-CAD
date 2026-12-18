import cadquery as cq
result = cq.Workplane("XY").circle(20).extrude(60).cut(cq.Workplane("XY").workplane(offset=30).circle(10).extrude(30))
