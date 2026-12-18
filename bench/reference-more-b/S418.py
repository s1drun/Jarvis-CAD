import cadquery as cq
tube = cq.Workplane("XY").circle(50).circle(47).extrude(200)
result = tube.intersect(cq.Workplane("XY").box(110, 60, 200, centered=(True, False, False)))
