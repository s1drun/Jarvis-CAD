import cadquery as cq
result = cq.Workplane("XY").circle(20).extrude(60).cut(cq.Workplane("XY").workplane(offset=3).circle(17).extrude(54))
