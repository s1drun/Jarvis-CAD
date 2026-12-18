import cadquery as cq
result = cq.Workplane("XY").circle(7.25).extrude(50).union(cq.Workplane("XY").workplane(offset=50).circle(2.5).extrude(1.5))
