import cadquery as cq
r = cq.Workplane("XY").box(300, 25, 12, centered=(True, True, False))
r = r.cut(cq.Workplane("XY").workplane(offset=7).pushPoints([(-122.5 + 35 * i, 0) for i in range(8)]).circle(6).extrude(5))
r = r.cut(cq.Workplane("XY").pushPoints([(-140, 0), (140, 0)]).circle(2).extrude(12))
result = r
