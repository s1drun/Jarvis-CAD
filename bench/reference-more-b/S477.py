import cadquery as cq
r = cq.Workplane("XY").box(120, 80, 60, centered=(True, True, False))
r = r.union(cq.Workplane("XY").workplane(offset=57).rect(140, 100).extrude(3))
result = r.cut(cq.Workplane("XY").workplane(offset=3).rect(114, 74).extrude(57))
