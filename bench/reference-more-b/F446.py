import cadquery as cq
strip = cq.Workplane("XY").box(20, 8, 1.5, centered=(True, True, False))
bump = cq.Workplane("XZ").circle(3.1).extrude(4, both=True).intersect(cq.Workplane("XY").box(10, 8, 5, centered=(True, True, False)))
r = strip.union(bump).cut(cq.Workplane("XZ").circle(1.6).extrude(5, both=True))
r = r.cut(cq.Workplane("XY").pushPoints([(-6, 0), (6, 0)]).circle(1).extrude(2))
result = r
