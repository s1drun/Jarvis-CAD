import cadquery as cq
result = cq.Workplane("XY").box(20, 20, 10, centered=(True, True, False)).cut(cq.Workplane("XY").workplane(offset=2).circle(2).extrude(8))
