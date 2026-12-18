import cadquery as cq
r = cq.Workplane("XY").circle(15.45).extrude(80).union(cq.Workplane("XY").workplane(offset=80).circle(17).extrude(2))
r = r.cut(cq.Workplane("XY").circle(13.6).extrude(82))
r = r.cut(cq.Workplane("XY").box(10, 2, 82, centered=(False, True, False)).translate((12, 0, 0)))
result = r
